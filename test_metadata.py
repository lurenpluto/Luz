import contextlib
import datetime as dt
import hashlib
import http.client
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from library import Library, SourceError
from metadata import MetadataCancelled, MetadataError, capture_date, fallback_metadata, named_date, parse_probe, read_metadata
from server import AlbumServer, BASE, BuckyAuth
from test_server import IdentityHandler, bmp
from http.server import ThreadingHTTPServer


def wait_until(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.01)
    raise AssertionError("Background indexing did not reach the expected state")


class DateTests(unittest.TestCase):
    def test_complete_dates_and_explicit_times(self):
        for text, expected in [
            ("IMG_20250108_234512", "2025-01-08T23:45:12"),
            ("20250108234512", "2025-01-08T23:45:12"),
            ("2025.01.08.周三.公园", "2025-01-08"),
            ("2024-2-29", "2024-02-29"),
            ("2025年1月8日", "2025-01-08"),
            ("2025-01-08 23-45-12", "2025-01-08T23:45:12"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(named_date(text).isoformat(), expected)

    def test_invalid_incomplete_and_embedded_serial_numbers_are_not_dates(self):
        for text in ("我的照片2025", "2025-01", "2025.02.29", "20250199", "0000.01.01", "12320250108123456789"):
            with self.subTest(text=text):
                self.assertIsNone(named_date(text))
        self.assertEqual(named_date("2025-01-08 27-00-00").isoformat(), "2025-01-08")

    def test_fallback_priority_and_nearest_directory(self):
        result = fallback_metadata("2024.01.01/2025.01.08/IMG_20260615.jpg", "2020.01.01", 0)
        self.assertEqual((result["photo_date"], result["date_source"], result["date_precision"]),
                         ("2026-06-15", "filename", "day"))
        result = fallback_metadata("2024.01.01/2025.01.08/DSC.jpg", "2020.01.01", 0)
        self.assertEqual((result["photo_date"], result["date_source"]), ("2025-01-08", "folder"))
        result = fallback_metadata("DSC.jpg", "2025.01.08.公园", 0)
        self.assertEqual(result["photo_date"], "2025-01-08")
        result = fallback_metadata("2025/DSC.jpg", "照片2026", 0)
        self.assertEqual(result["date_source"], "mtime")
        self.assertEqual(result["photo_date"], dt.datetime.fromtimestamp(0).date().isoformat())

    def test_capture_timezone_preserves_camera_calendar_date_and_precision(self):
        result = capture_date({"datetimeoriginal": "2025:01:08 00:15:00", "0x9011": "+08:00",
                               "subsectimeoriginal": "1234"})
        self.assertEqual(result["captured_at"], "2025-01-08T00:15:00.123400+08:00")
        self.assertEqual(result["timeline_at"], "2025-01-08T00:15:00.123400")
        self.assertEqual(result["photo_date"], "2025-01-08")
        self.assertEqual(result["date_source"], "exif")
        self.assertEqual(capture_date({"datetimeoriginal": "2025:01:08 23:59:00"})["captured_at"],
                         "2025-01-08T23:59:00")

    def test_invalid_capture_ignores_digitized_and_modified_tags(self):
        self.assertIsNone(capture_date({"datetime": "2025:01:08 00:00:00"}))
        self.assertIsNone(capture_date({"datetimeoriginal": "2025:02:30 12:00:00"}))
        result = capture_date({"datetimeoriginal": "invalid", "datetimedigitized": "2024:02:29 12:00:00"})
        self.assertIsNone(result)

    def test_rotated_dimensions_and_namespaced_exif(self):
        result = parse_probe({"frames": [{"width": 1200, "height": 800,
            "tags": {"ExifIFD/DateTimeOriginal": "2025:01:08 23:45:12"},
            "side_data_list": [{"rotation": -90}]}], "streams": [{"width": 1200, "height": 800}]})
        self.assertEqual((result["width"], result["height"], result["rotation"]), (800, 1200, 270))
        self.assertEqual(result["date_source"], "exif")
        with self.assertRaises(MetadataError):
            parse_probe({"streams": [{"width": 0, "height": 800}]})


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "照片"
        self.root.mkdir()
        self.gates = []
        self.patcher = patch("library.read_metadata", return_value={"width": 800, "height": 600, "rotation": 0})
        self.reader = self.patcher.start()
        self.library = Library(None, self.base / "index", sys.executable)

    def tearDown(self):
        for gate in self.gates:
            gate.set()
        self.library.close()
        self.patcher.stop()
        self.temp.cleanup()

    def gate(self):
        gate = threading.Event()
        self.gates.append(gate)
        return gate

    def block_metadata(self):
        entered, release = threading.Event(), self.gate()
        def read(path, probe, stop):
            entered.set()
            while not release.wait(.02):
                if stop.is_set():
                    raise MetadataCancelled()
            return {"width": 800, "height": 600, "rotation": 0}
        self.reader.side_effect = read
        return entered, release

    def add(self, root=None):
        source = self.library.add_source(str(root or self.root), "照片")
        self.library.scan(source["id"])
        return source["id"]

    def settled(self):
        wait_until(lambda: self.library.status()["metadata"]["pending"] == 0)

    def test_metadata_work_never_blocks_listing_or_month_queries(self):
        entered, release = self.block_metadata()
        bmp(self.root / "2025.01.08.bmp")
        bmp(self.root / "2024.02.29.bmp")
        source = self.add()
        self.assertTrue(entered.wait(2))
        status = self.library.status()
        self.assertEqual(status["total"], 2)
        self.assertFalse(status["scanning"])
        self.assertTrue(status["indexing"])
        self.assertEqual(status["metadata"]["pending"], 2)
        result = self.library.photos("", "", 0, "timeline", source, "2025", "1")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["date_source"], "filename")
        self.assertIsNone(result["items"][0]["aspect_ratio"])
        self.assertEqual(self.library.timeline()["items"][0]["month"], "2025-01")
        self.assertTrue(self.library.timeline()["partial"])
        self.assertEqual(self.reader.call_count, 1)
        release.set()
        self.settled()
        self.assertFalse(self.library.timeline()["partial"])
        self.assertEqual(self.library.photos("", "", 0, "timeline")["items"][0]["aspect_ratio"], 4 / 3)

    def test_first_photo_is_visible_before_directory_walk_finishes(self):
        bmp(self.root / "2025.01.01.bmp")
        bmp(self.root / "2025.01.02.bmp")
        blocked, release = threading.Event(), self.gate()
        original = os.scandir
        @contextlib.contextmanager
        def slow_scandir(path):
            with original(path) as entries:
                def stream():
                    for index, entry in enumerate(entries):
                        if Path(path) == self.root and index == 1:
                            blocked.set()
                            release.wait(5)
                        yield entry
                yield stream()
        with patch("library.os.scandir", side_effect=slow_scandir):
            source = self.library.add_source(str(self.root), "渐进发现")
            self.assertTrue(blocked.wait(2))
            self.assertEqual(self.library.status()["total"], 1)
            self.assertTrue(self.library.status()["scanning"])
            self.assertEqual(self.library.photos("", "", 0, "timeline")["total"], 1)
            release.set()
            self.library.scan(source["id"])
        self.settled()
        self.assertEqual(self.library.status()["total"], 2)

    def test_pending_work_resumes_after_restart_without_rescanning(self):
        entered, _ = self.block_metadata()
        bmp(self.root / "2025.01.08.bmp")
        self.add()
        self.assertTrue(entered.wait(2))
        before = self.library.photos("", "", 0, "timeline")["items"][0]["id"]
        self.library.close()
        self.reader.side_effect = None
        self.library = Library(None, self.base / "index", sys.executable)
        self.settled()
        row = self.library.photos("", "", 0, "timeline")["items"][0]
        self.assertEqual(row["id"], before)
        self.assertEqual(row["metadata_state"], "ready")
        self.assertEqual(row["width"], 800)

    def test_failure_retains_fallback_and_only_failed_or_changed_files_retry(self):
        bmp(self.root / "2025.01.08-good.bmp")
        bad = self.root / "2025.01.09-bad.bmp"
        bmp(bad)
        def read(path, probe, stop):
            if path == bad:
                raise MetadataError("probe_failed")
            return {"width": 800, "height": 600, "rotation": 0}
        self.reader.side_effect = read
        source = self.add()
        self.settled()
        self.assertEqual(self.library.status()["metadata"], {"ready": 1, "failed": 1, "pending": 0})
        row = self.library.photos("", "bad", 0, "timeline")["items"][0]
        self.assertEqual(row["photo_date"], "2025-01-09")
        self.assertEqual(row["metadata_error"], "probe_failed")
        self.reader.side_effect = None
        self.library.scan(source)
        self.settled()
        self.assertEqual(self.reader.call_count, 3)
        self.library.scan(source)
        self.settled()
        self.assertEqual(self.reader.call_count, 3)
        bad.write_bytes(bad.read_bytes() + b"changed")
        self.library.scan(source)
        self.settled()
        self.assertEqual(self.reader.call_count, 4)

    def test_removing_source_cannot_resurrect_inflight_metadata(self):
        entered, release = self.block_metadata()
        bmp(self.root / "2025.01.08.bmp")
        source = self.add()
        self.assertTrue(entered.wait(2))
        self.library.remove_source(source)
        release.set()
        self.library.close()
        self.assertEqual(self.library.status()["total"], 0)
        with self.library.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM photos").fetchone()[0], 0)

    def test_disconnect_keeps_pending_work_and_reconnect_resumes_it(self):
        entered, release = self.block_metadata()
        bmp(self.root / "2025.01.08.bmp")
        source = self.add()
        self.assertTrue(entered.wait(2))
        offline = self.base / "离线"
        self.root.rename(offline)
        release.set()
        wait_until(lambda: self.library.source(source)["state"] == "offline")
        self.assertEqual(self.library.status()["metadata"]["pending"], 1)
        self.assertFalse(self.library.status()["indexing"])
        offline.rename(self.root)
        self.reader.side_effect = None
        self.library.scan(source)
        self.settled()
        self.assertEqual(self.library.status()["metadata"]["ready"], 1)

    def test_file_change_during_probe_does_not_commit_stale_dimensions(self):
        entered, release = threading.Event(), self.gate()
        photo = self.root / "2025.01.08.bmp"
        bmp(photo)
        calls = []
        def read(path, probe, stop):
            calls.append(path)
            if len(calls) == 1:
                entered.set()
                release.wait(5)
                return {"width": 800, "height": 600, "rotation": 0}
            return {"width": 400, "height": 800, "rotation": 0}
        self.reader.side_effect = read
        source = self.add()
        self.assertTrue(entered.wait(2))
        photo.write_bytes(photo.read_bytes() + b"changed")
        self.library.scan(source)
        release.set()
        self.settled()
        row = self.library.photos("", "", 0, "timeline")["items"][0]
        self.assertEqual((row["width"], row["height"]), (400, 800))
        self.assertEqual(len(calls), 2)

    def test_file_change_without_rescan_discards_unverified_metadata(self):
        entered, release = self.block_metadata()
        photo = self.root / "2025.01.08.bmp"
        bmp(photo)
        self.add()
        self.assertTrue(entered.wait(2))
        photo.write_bytes(photo.read_bytes() + b"changed")
        release.set()
        self.settled()
        row = self.library.photos("", "", 0, "timeline")["items"][0]
        self.assertEqual(row["metadata_error"], "file_changed")
        self.assertEqual(row["date_source"], "filename")
        self.assertIsNone(row["width"])
        self.assertIsNone(row["captured_at"])

    def test_capture_moves_month_and_tied_pagination_is_stable(self):
        self.reader.return_value = {"width": 600, "height": 800, "rotation": 0,
                                   "timeline_at": "2026-06-15T12:00:00", "photo_date": "2026-06-15",
                                   "captured_at": "2026-06-15T12:00:00", "date_source": "exif", "date_precision": "second"}
        for i in range(65):
            bmp(self.root / f"2025.01.08-{i:03}.bmp")
        source = self.add()
        self.settled()
        self.assertEqual(self.library.timeline()["items"][0]["month"], "2026-06")
        self.assertEqual(self.library.photos("", "", 0, "timeline", year="2025")["total"], 0)
        first = self.library.photos("", "", 0, "timeline", source, "2026", "6")
        second = self.library.photos("", "", first["next"], "timeline", source, "2026", "6", first["revision"])
        self.assertEqual((len(first["items"]), len(second["items"])), (60, 5))
        self.assertFalse({row["id"] for row in first["items"]} & {row["id"] for row in second["items"]})
        self.library.rename_source(source, "新名称")
        with self.assertRaises(SourceError) as caught:
            self.library.photos("", "", 60, "timeline", source, "2026", "6", first["revision"])
        self.assertEqual(caught.exception.status, 409)
        with self.library.db() as db:
            plan = db.execute("""EXPLAIN QUERY PLAN SELECT id FROM photos
                WHERE source_id=? AND timeline_at>=? AND timeline_at<? ORDER BY timeline_at DESC,id DESC LIMIT 60""",
                (source, "2026-06-01", "2026-07-01")).fetchall()
        self.assertTrue(any("photos_source_timeline" in row["detail"] for row in plan))

    def test_year_month_and_scope_filters(self):
        folder = self.root / "2025.01.08"
        folder.mkdir()
        bmp(folder / "DSC.bmp")
        bmp(self.root / "2024.12.31.bmp")
        source = self.add()
        other = self.base / "另一个来源"
        other.mkdir()
        bmp(other / "2025.01.09.bmp")
        second = self.add(other)
        self.settled()
        self.assertEqual(self.library.photos("", "", 0, "timeline", year="2025", month="01")["total"], 2)
        self.assertEqual(self.library.timeline(source_id=source, year="2025")["total"], 1)
        self.assertEqual(self.library.timeline("2025.01.08", "DSC", source)["items"][0]["month"], "2025-01")
        self.assertEqual(self.library.timeline(source_id=second)["total"], 1)
        for year, month in (("", "1"), ("25", ""), ("2025", "13"), ("2025", "0"), ("0000", ""), ("bad", "")):
            with self.assertRaises(SourceError):
                self.library.photos("", "", 0, "timeline", year=year, month=month)

    def test_v2_migration_preserves_photo_ids_and_creates_backup(self):
        self.library.close()
        old = self.base / "v2"
        old.mkdir()
        photo = self.root / "2025.01.08.bmp"
        bmp(photo)
        ident, source = "a" * 32, "b" * 32
        with contextlib.closing(sqlite3.connect(old / "library.sqlite")) as db, db:
            db.executescript("""CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                INSERT INTO settings VALUES('sources_initialized','1'),('schema_version','2');
                CREATE TABLE sources(id TEXT PRIMARY KEY,name TEXT NOT NULL,root TEXT NOT NULL UNIQUE,
                recursive INTEGER NOT NULL,state TEXT NOT NULL DEFAULT 'ready',scanned INTEGER NOT NULL DEFAULT 0,
                errors INTEGER NOT NULL DEFAULT 0,last_scan INTEGER,error TEXT NOT NULL DEFAULT '',revision INTEGER NOT NULL);
                CREATE TABLE photos(id TEXT PRIMARY KEY,source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                path TEXT NOT NULL,folder TEXT NOT NULL,name TEXT NOT NULL,size INTEGER NOT NULL,mtime INTEGER NOT NULL,
                generation TEXT NOT NULL,UNIQUE(source_id,path));
                CREATE TABLE folders(source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,path TEXT NOT NULL,
                parent TEXT NOT NULL,name TEXT NOT NULL,generation TEXT NOT NULL,PRIMARY KEY(source_id,path));""")
            db.execute("INSERT INTO sources(id,name,root,recursive,revision) VALUES(?,?,?,?,?)",
                       (source, "旧来源", str(self.root), 1, 1))
            db.execute("INSERT INTO photos VALUES(?,?,?,?,?,?,?,?)",
                       (ident, source, photo.name, "", photo.name, photo.stat().st_size, photo.stat().st_mtime_ns, "old"))
        self.library = Library(None, old, sys.executable)
        self.settled()
        row = self.library.photos("", "", 0, "timeline")["items"][0]
        self.assertEqual((row["id"], row["photo_date"], row["date_source"]), (ident, "2025-01-08", "filename"))
        with contextlib.closing(sqlite3.connect(old / "library-v2-backup.sqlite")) as db:
            self.assertEqual(db.execute("SELECT id FROM photos").fetchone()[0], ident)
            self.assertNotIn("timeline_at", [r[1] for r in db.execute("PRAGMA table_info(photos)")])

    def test_timeline_http_auth_filters_and_progress(self):
        entered, release = self.block_metadata()
        bmp(self.root / "2025.01.08.bmp")
        self.add()
        self.assertTrue(entered.wait(2))
        identity = ThreadingHTTPServer(("127.0.0.1", 0), IdentityHandler)
        threading.Thread(target=identity.serve_forever, daemon=True).start()
        auth = BuckyAuth("owner", f"http://127.0.0.1:{identity.server_port}/kapi/control-panel")
        server = AlbumServer(("127.0.0.1", 0), self.library, auth, ["127.0.0.1"])
        threading.Thread(target=server.serve_forever, daemon=True).start()
        def request(route, token="owner"):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=2)
            conn.request("GET", BASE + "api/" + route, headers={"Authorization": "Bearer " + token})
            result = conn.getresponse()
            status, body = result.status, json.loads(result.read())
            conn.close()
            return status, body
        try:
            for token in ("", "other", "restricted", "invalid"):
                self.assertEqual(request("timeline", token)[0], 401)
            status, body = request("timeline?year=2025")
            self.assertEqual(status, 200)
            self.assertEqual((body["items"][0]["month"], body["pending"], body["partial"]), ("2025-01", 1, True))
            status, body = request("photos?year=2025&month=1&sort=timeline")
            self.assertEqual((status, body["total"], body["items"][0]["metadata_state"]), (200, 1, "pending"))
            self.assertEqual(request("photos?month=1")[0], 400)
            self.assertEqual(request("photos?year=2025&month=13")[0], 400)
            self.assertEqual(request("photos?revision=outdated")[0], 409)
            release.set()
            self.settled()
            self.assertFalse(request("timeline")[1]["partial"])
        finally:
            server.shutdown()
            server.server_close()
            identity.shutdown()
            identity.server_close()


class RealMetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        executable = os.environ.get("PHOTO_TEST_FFMPEG") or shutil.which("ffmpeg")
        if not executable:
            raise unittest.SkipTest("Set PHOTO_TEST_FFMPEG")
        cls.ffmpeg = Path(executable)
        cls.ffprobe = cls.ffmpeg.with_name("ffprobe" + cls.ffmpeg.suffix)
        if not cls.ffprobe.is_file():
            raise unittest.SkipTest("FFprobe must accompany FFmpeg")

    def test_real_jpeg_capture_rotation_and_read_only(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            original = root / "original.bmp"
            pixels = b"\x20\x80\xe0" * 8 * 4
            original.write_bytes(b"BM" + struct.pack("<IHHI", 54 + len(pixels), 0, 0, 54) +
                struct.pack("<IIIHHIIIIII", 40, 8, 4, 1, 24, 0, len(pixels), 0, 0, 0, 0) + pixels)
            jpeg = root / "2024.01.01.jpg"
            subprocess.run([str(self.ffmpeg), "-v", "error", "-nostdin", "-i", str(original), "-frames:v", "1", str(jpeg)],
                           check=True, capture_output=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            tiff = (b"II" + struct.pack("<HI", 42, 8) + struct.pack("<H", 2) +
                struct.pack("<HHII", 0x112, 3, 1, 6) + struct.pack("<HHII", 0x8769, 4, 1, 38) + struct.pack("<I", 0) +
                struct.pack("<H", 2) + struct.pack("<HHII", 0x9003, 2, 20, 68) +
                struct.pack("<HHII", 0x9011, 2, 7, 88) + struct.pack("<I", 0) +
                b"2025:01:08 23:45:12\0" + b"+08:00\0")
            exif = b"Exif\0\0" + tiff
            data = jpeg.read_bytes()
            jpeg.write_bytes(data[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + data[2:])
            before = hashlib.sha256(jpeg.read_bytes()).hexdigest()
            result = read_metadata(jpeg, self.ffprobe, threading.Event())
            self.assertEqual((result["width"], result["height"]), (4, 8))
            self.assertEqual(result["captured_at"], "2025-01-08T23:45:12+08:00")
            self.assertEqual(result["date_source"], "exif")
            self.assertEqual(before, hashlib.sha256(jpeg.read_bytes()).hexdigest())

    def test_real_png_webp_gif_and_tiff_dimensions(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            original = root / "sample.bmp"
            bmp(original)
            for suffix in ("png", "webp", "gif", "tiff"):
                with self.subTest(suffix=suffix):
                    target = root / ("sample." + suffix)
                    subprocess.run([str(self.ffmpeg), "-v", "error", "-nostdin", "-i", str(original),
                                    "-frames:v", "1", str(target)],
                                   check=True, capture_output=True, timeout=10,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    before = target.read_bytes()
                    result = read_metadata(target, self.ffprobe, threading.Event())
                    self.assertEqual((result["width"], result["height"]), (2, 2))
                    self.assertEqual(before, target.read_bytes())

    def test_real_bmp_without_exif_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as name:
            photo = Path(name) / "sample.bmp"
            bmp(photo)
            result = read_metadata(photo, self.ffprobe, threading.Event())
            self.assertEqual((result["width"], result["height"]), (2, 2))
            self.assertNotIn("date_source", result)
            photo.write_bytes(b"not an image")
            with self.assertRaises(MetadataError):
                read_metadata(photo, self.ffprobe, threading.Event())


class PayloadTests(unittest.TestCase):
    def test_container_payload_contains_importable_metadata_backend(self):
        source = Path(__file__).parent
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "container").mkdir()
            for filename in ("server.py", "library.py", "metadata.py", "album_catalog.py", "album_store.py", "portable_favorites.py", "xmp_store.py", "photo_maps.py", "LICENSE", "NOTICE"):
                shutil.copy2(source / filename, root / filename)
            shutil.copytree(source / "web", root / "web")
            for filename in ("main.py", "prepare.py"):
                shutil.copy2(source / "container" / filename, root / "container" / filename)
            subprocess.run([sys.executable, str(root / "container" / "prepare.py"), "--owner", "test"],
                           check=True, capture_output=True, timeout=10)
            payload = root / ".local" / "container-project" / "payload"
            self.assertTrue((payload / "web" / "albums.js").is_file())
            self.assertTrue((payload / "web" / "album-editor.js").is_file())
            self.assertTrue((payload / "web" / "favorites.js").is_file())
            subprocess.run([sys.executable, "-c", "import metadata, album_catalog, album_store, library, server"],
                           cwd=payload, check=True, capture_output=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
