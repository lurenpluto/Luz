import contextlib
import hashlib
import http.client
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from library import Library, SourceError
from server import AlbumServer, BASE, BuckyAuth
from test_server import IdentityHandler, bmp


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        executable = os.environ.get("PHOTO_TEST_FFMPEG") or shutil.which("ffmpeg")
        if not executable or not Path(executable).is_file():
            raise unittest.SkipTest("Set PHOTO_TEST_FFMPEG")
        cls.ffmpeg = Path(executable)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.photos = self.base / "照片"
        self.photos.mkdir()
        bmp(self.photos / "相同.bmp")
        self.other = self.base / "另一来源"
        self.other.mkdir()
        bmp(self.other / "相同.bmp")
        self.data = self.base / "index"
        self.library = Library(None, self.data, self.ffmpeg)

    def tearDown(self):
        self.library.close()
        self.temp.cleanup()

    def add(self, path=None, name="照片", recursive=True):
        source = self.library.add_source(str(path or self.photos), name, recursive)
        self.library.scan(source["id"])
        return source["id"]

    def hashes(self, directory):
        return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in directory.rglob("*") if p.is_file()}

    def test_same_relative_path_has_independent_ids_and_scoped_search(self):
        first = self.add()
        second = self.add(self.other, "其他照片")
        result = self.library.photos("", "相同", 0, "name")
        self.assertEqual(result["total"], 2)
        self.assertEqual(len({item["id"] for item in result["items"]}), 2)
        for source_id in (first, second):
            scoped = self.library.photos("", "", 0, "name", source_id)
            self.assertEqual(scoped["total"], 1)
            self.assertEqual(scoped["items"][0]["source_id"], source_id)
        self.library.rename_source(first, "新名称")
        self.assertEqual(self.library.photos("", "", 0, "name", first)["items"][0]["source_name"], "新名称")
        self.library.close()
        self.library = Library(self.photos, self.data, self.ffmpeg)
        self.assertEqual(len(self.library.sources()), 2)
        self.assertEqual(self.library.source(first)["name"], "新名称")

    def test_duplicate_nested_and_runtime_directories_are_rejected(self):
        source_id = self.add()
        child = self.photos / "子目录"
        child.mkdir()
        for root in (self.photos, child):
            with self.assertRaises(SourceError) as caught:
                self.add(root)
            self.assertEqual(caught.exception.status, 409)
            self.assertEqual(caught.exception.source_id, source_id)
        with self.assertRaises(SourceError):
            self.add(self.data)
        with self.assertRaises(SourceError):
            self.add(self.base)
        with self.assertRaises(SourceError):
            self.library.add_source("relative", "照片")
        with self.assertRaises(SourceError):
            self.library.add_source(str(self.other), "其他", "true")
        self.assertEqual(len(self.library.sources()), 1)

    def test_parent_overlap_is_rejected_even_for_nonrecursive_source(self):
        child = self.photos / "子目录"
        child.mkdir()
        self.add(child, recursive=False)
        with self.assertRaises(SourceError) as caught:
            self.add(self.photos)
        self.assertEqual(caught.exception.status, 409)

    def test_nonrecursive_scan_and_source_grouped_folders(self):
        child = self.photos / "旅行"
        child.mkdir()
        bmp(child / "旅行.bmp")
        source_id = self.add(recursive=False)
        self.assertEqual(self.library.photos("", "", 0, "name", source_id)["total"], 1)
        self.assertEqual(self.library.album_view(source_id, "")["items"], [])
        second_child = self.other / "旅行"
        second_child.mkdir()
        bmp(second_child / "旅行.bmp")
        second = self.add(self.other, "其他")
        folders = [card for card in self.library.album_view()["items"] if card["path"] == "旅行"]
        self.assertEqual(folders[0]["source_id"], second)
        self.assertEqual(folders[0]["source_name"], "其他")
        with self.assertRaises(SourceError):
            self.library.photos("旅行", "", 0, "name")

    def test_offline_scan_preserves_index_and_cached_preview(self):
        source_id = self.add()
        ident = self.library.photos("", "", 0, "name")["items"][0]["id"]
        cached = self.library.preview(ident, False).read_bytes()
        hidden = self.base / "离线"
        self.photos.rename(hidden)
        self.library.scan(source_id)
        self.assertEqual(self.library.source(source_id)["state"], "offline")
        self.assertEqual(self.library.status()["total"], 1)
        self.assertEqual(self.library.preview(ident, False).read_bytes(), cached)
        with self.assertRaises(SourceError) as caught:
            self.library.photo(ident)
        self.assertEqual(caught.exception.status, 503)
        with self.assertRaises(SourceError):
            self.library.preview(ident, True)
        self.library.close()
        self.library = Library(self.photos, self.data, self.ffmpeg)
        self.assertEqual(self.library.status()["total"], 1)
        self.assertEqual(self.library.preview(ident, False).read_bytes(), cached)
        hidden.rename(self.photos)
        self.library.scan(source_id)
        self.assertEqual(self.library.source(source_id)["state"], "ready")

    def test_partial_scan_error_retains_unconfirmed_records(self):
        child = self.photos / "旅行"
        child.mkdir()
        bmp(child / "旅行.bmp")
        source_id = self.add()
        original_scandir = os.scandir

        def failing_scandir(path):
            if Path(path) == child:
                raise PermissionError("test")
            return original_scandir(path)

        with patch("library.os.scandir", side_effect=failing_scandir):
            self.library.scan(source_id)
        self.assertEqual(self.library.status()["total"], 2)
        self.assertEqual(self.library.source(source_id)["state"], "error")
        (child / "旅行.bmp").unlink()
        self.library.scan(source_id)
        self.assertEqual(self.library.status()["total"], 1)

    def test_remove_cleans_only_its_cache_and_does_not_rebootstrap(self):
        before = self.hashes(self.photos)
        first, second = self.add(), self.add(self.other, "其他")
        first_photo = self.library.photos("", "", 0, "name", first)["items"][0]["id"]
        second_photo = self.library.photos("", "", 0, "name", second)["items"][0]["id"]
        first_cache = self.library.preview(first_photo, False)
        second_cache = self.library.preview(second_photo, False)
        self.library.remove_source(first)
        self.assertFalse(first_cache.exists())
        self.assertTrue(second_cache.exists())
        self.assertEqual(self.hashes(self.photos), before)
        with self.assertRaises(FileNotFoundError):
            self.library.photo(first_photo)
        self.library.remove_source(second)
        self.library.close()
        self.library = Library(self.photos, self.data, self.ffmpeg)
        self.assertEqual(self.library.sources(), [])
        self.assertEqual(self.library.status()["total"], 0)

    def test_remove_during_scan_cannot_recreate_index_rows(self):
        self.library.scan_slots.acquire()
        self.library.scan_slots.acquire()
        try:
            source = self.library.add_source(str(self.photos), "正在排队")
            source_id = source["id"]
            thread = self.library.tasks[source_id][0]
            self.library.remove_source(source_id)
        finally:
            self.library.scan_slots.release()
            self.library.scan_slots.release()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.library.status()["total"], 0)
        self.assertEqual(self.library.sources(), [])

    def test_remove_during_active_scan_cancels_pending_writes(self):
        source_id = self.add()
        entered, release = threading.Event(), threading.Event()
        original_scandir = os.scandir
        calls = 0

        def blocked_scandir(path):
            nonlocal calls
            if Path(path) == self.photos:
                calls += 1
                if calls == 2:
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError("test worker timeout")
            return original_scandir(path)

        with patch("library.os.scandir", side_effect=blocked_scandir):
            self.library.request_scan(source_id)
            thread = self.library.tasks[source_id][0]
            try:
                self.assertTrue(entered.wait(5))
                self.library.remove_source(source_id)
            finally:
                release.set()
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.library.status()["total"], 0)
        self.assertEqual(self.library.sources(), [])
        self.assertTrue((self.photos / "相同.bmp").is_file())

    def test_global_pagination_is_stable_across_sources(self):
        for directory in (self.photos, self.other):
            for index in range(35):
                bmp(directory / f"{index:03}.bmp")
        first, second = self.add(), self.add(self.other, "其他")
        page = self.library.photos("", "", 0, "name")
        next_page = self.library.photos("", "", page["next"], "name")
        self.assertEqual(page["total"], 72)
        self.assertEqual(len(page["items"]), 60)
        self.assertEqual(len(next_page["items"]), 12)
        self.assertEqual(len({p["id"] for p in page["items"] + next_page["items"]}), 72)
        self.assertEqual(self.library.photos("", "", 0, "name", first)["total"], 36)
        self.assertEqual(self.library.photos("", "", 0, "name", second)["total"], 36)

    def test_directory_picker_lists_host_paths_and_not_photo_files(self):
        child = self.photos / "中文子目录"
        child.mkdir()
        result = self.library.directories(str(self.photos))
        self.assertEqual(result["path"], str(self.photos))
        self.assertEqual(result["items"], [{"name": child.name, "path": str(child)}])
        self.assertTrue(result["host"])
        self.assertTrue(self.library.directories()["items"])
        for value in ("missing-relative", str(self.photos / "相同.bmp")):
            with self.assertRaises(SourceError):
                self.library.directories(value)

    def test_old_index_migration_keeps_ids_cache_and_makes_backup(self):
        self.library.close()
        data = self.base / "legacy-index"
        data.mkdir()
        cache = data / "previews"
        cache.mkdir()
        photo = self.photos / "相同.bmp"
        stat = photo.stat()
        ident = hashlib.sha256("相同.bmp".encode()).hexdigest()[:32]
        with contextlib.closing(sqlite3.connect(data / "library.sqlite")) as db, db:
            db.executescript("""CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE photos(id TEXT PRIMARY KEY,path TEXT UNIQUE NOT NULL,folder TEXT NOT NULL,
                name TEXT NOT NULL,size INTEGER NOT NULL,mtime INTEGER NOT NULL,generation TEXT NOT NULL);
                CREATE INDEX photos_folder ON photos(folder,path);
                CREATE TABLE folders(path TEXT PRIMARY KEY,parent TEXT NOT NULL,name TEXT NOT NULL);""")
            db.execute("INSERT INTO settings VALUES('root',?)", (str(self.photos),))
            db.execute("INSERT INTO photos VALUES(?,?,?,?,?,?,?)", (ident, "相同.bmp", "", "相同.bmp", stat.st_size, stat.st_mtime_ns, "old"))
        key = hashlib.sha256(f"{ident}:{stat.st_size}:{stat.st_mtime_ns}:480:v1".encode()).hexdigest()
        legacy_cache = cache / (key + ".jpg")
        legacy_cache.write_bytes(b"previous-cache")
        self.library = Library(self.photos, data, self.ffmpeg)
        self.assertTrue((data / "library-v1-backup.sqlite").is_file())
        source_id = self.library.sources()[0]["id"]
        self.assertEqual(self.library.sources()[0]["name"], "我的照片")
        self.library.scan(source_id)
        self.assertEqual(self.library.photos("", "", 0, "name")["items"][0]["id"], ident)
        self.assertEqual(self.library.preview(ident, False).read_bytes(), b"previous-cache")
        with self.library.db() as db:
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        self.library.remove_source(source_id)
        self.assertFalse(legacy_cache.exists())


class SourceApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        executable = os.environ.get("PHOTO_TEST_FFMPEG") or shutil.which("ffmpeg")
        if not executable:
            raise unittest.SkipTest("Set PHOTO_TEST_FFMPEG")
        cls.ffmpeg = Path(executable)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.photos = self.base / "照片"
        self.photos.mkdir()
        bmp(self.photos / "测试.bmp")
        self.identity = ThreadingHTTPServer(("127.0.0.1", 0), IdentityHandler)
        threading.Thread(target=self.identity.serve_forever, daemon=True).start()
        self.library = Library(None, self.base / "data", self.ffmpeg)
        auth = BuckyAuth("owner", f"http://127.0.0.1:{self.identity.server_port}/kapi/control-panel")
        self.server = AlbumServer(("127.0.0.1", 0), self.library, auth, ["127.0.0.1"])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.library.close()
        self.identity.shutdown()
        self.identity.server_close()
        self.temp.cleanup()

    def request(self, route, body=None, token="owner", headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        request_headers = {"Authorization": "Bearer " + token} if token else {}
        payload = None
        if body is not None:
            request_headers["Content-Type"] = "application/json"
            payload = json.dumps(body)
        request_headers.update(headers or {})
        connection.request("POST" if body is not None else "GET", BASE + "api/" + route, payload, request_headers)
        response = connection.getresponse()
        result = response.status, json.loads(response.read())
        connection.close()
        return result

    def test_management_requires_owner_and_rejects_cross_origin(self):
        body = {"path": str(self.photos), "name": "照片"}
        for token in ("", "other", "restricted", "invalid"):
            self.assertEqual(self.request("sources", body, token)[0], 401)
            self.assertEqual(self.request("directories", token=token)[0], 401)
        self.assertEqual(self.request("sources", body, headers={"Origin": "https://other.invalid"})[0], 403)
        self.assertEqual(self.request("sources", body, token="", headers={"Cookie": "buckyos_session_token=owner"})[0], 403)
        self.assertEqual(self.request("sources", body, headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.library.sources(), [])

    def test_create_rename_scan_remove_and_original_unchanged(self):
        before = (self.photos / "测试.bmp").read_bytes()
        body = {"path": str(self.photos), "name": "照片", "recursive": True}
        status, source = self.request("sources", body, token="", headers={"Cookie": "buckyos_session_token=owner", "Origin": f"http://127.0.0.1:{self.server.server_port}"})
        self.assertEqual(status, 201)
        source_id = source["id"]
        self.library.scan(source_id)
        duplicate_status, conflict = self.request("sources", body)
        self.assertEqual(duplicate_status, 409)
        self.assertEqual(conflict["source_id"], source_id)
        self.assertEqual(self.request(f"sources/{source_id}/rename", {"name": "新照片"})[0], 200)
        self.assertEqual(self.request(f"sources/{source_id}/scan", {})[0], 202)
        self.assertEqual(self.request("status")[1]["sources"][0]["name"], "新照片")
        self.assertEqual(self.request(f"sources/{source_id}/remove", {})[0], 200)
        self.assertEqual(self.request("status")[1]["total"], 0)
        self.assertEqual(self.request(f"sources/{source_id}/scan", {})[0], 404)
        self.assertEqual((self.photos / "测试.bmp").read_bytes(), before)

    def test_invalid_requests_do_not_create_sources(self):
        for body in ([], {"path": "relative", "name": "照片"}, {"path": str(self.photos), "name": " "},
                     {"path": str(self.photos), "name": "照片", "root": "unexpected"}):
            self.assertEqual(self.request("sources", body)[0], 400)
        self.assertEqual(self.library.sources(), [])


if __name__ == "__main__":
    unittest.main()
