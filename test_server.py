import hashlib
import http.client
import json
import os
import shutil
import struct
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from server import AlbumServer, BASE, BuckyAuth, Library


def bmp(path):
    pixels = b"\x20\x80\xe0\x40\xa0\xf0\x00\x00" * 2
    path.write_bytes(b"BM" + struct.pack("<IHHI", 54 + len(pixels), 0, 0, 54) + struct.pack("<IIIHHIIIIII", 40, 2, 2, 1, 24, 0, len(pixels), 0, 0, 0, 0) + pixels)


class IdentityHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        token = body["sys"][1]
        identity = {"kind": "account", "user_id": "owner" if token in ("owner", "restricted") else "other", "restricted": token == "restricted"}
        data = json.dumps({"result": identity} if token != "invalid" else {"error": "Invalid token"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class AlbumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        executable = os.environ.get("PHOTO_TEST_FFMPEG") or shutil.which("ffmpeg")
        if not executable or not Path(executable).is_file():
            raise unittest.SkipTest("Set PHOTO_TEST_FFMPEG to an existing ffmpeg executable")
        cls.ffmpeg = Path(executable)
        cls.identity = ThreadingHTTPServer(("127.0.0.1", 0), IdentityHandler)
        threading.Thread(target=cls.identity.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.identity.shutdown()
        cls.identity.server_close()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "照片"
        self.root.mkdir()
        (self.root / "旅行").mkdir()
        (self.root / "旅行" / "北京").mkdir()
        bmp(self.root / "旅行" / "北京" / "001.bmp")
        bmp(self.root / "根目录.bmp")
        (self.root / "私密.txt").write_text("not a photo")
        self.before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob("*") if p.is_file()}
        self.library = Library(self.root, self.base / "index", self.ffmpeg)
        self.library.scan()
        self.source_id = self.library.sources()[0]["id"]
        auth = BuckyAuth("owner", f"http://127.0.0.1:{self.identity.server_port}/kapi/control-panel")
        self.server = AlbumServer(("127.0.0.1", 0), self.library, auth, ["127.0.0.1"])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.library.close()
        self.temp.cleanup()

    def request(self, path, token="owner", method="GET", extra=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        headers = {"Authorization": "Bearer " + token} if token else {}
        headers.update(extra or {})
        conn.request(method, BASE + path, headers=headers)
        response = conn.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        conn.close()
        return result

    def test_authentication_is_required_for_all_photo_routes(self):
        ident = self.library.photos("", "", 0, "name")["items"][0]["id"]
        for token in ("", "invalid", "other", "restricted"):
            for route in ("api/photos", "api/albums", "api/status", "thumb/" + ident, "preview/" + ident, "original/" + ident, "view-original/" + ident, "original/" + ident + "?download=1"):
                self.assertEqual(self.request(route, token)[0], 401, (token, route))
        self.assertEqual(self.request("api/photos")[0], 200)
        self.assertEqual(self.request("api/photos", "", extra={"Cookie": "buckyos_session_token=owner"})[0], 200)
        self.assertEqual(self.request("api/photos", extra={"Host": "attacker.invalid"})[0], 403)

    def test_index_pagination_search_and_unicode(self):
        self.assertEqual(self.library.status()["total"], 2)
        self.assertIn("旅行", [card["name"] for card in self.library.album_view()["items"]])
        self.assertEqual(self.library.photos("旅行", "", 0, "name", self.source_id)["total"], 1)
        self.assertEqual(self.library.photos("", "%", 0, "name")["total"], 0)
        self.assertEqual(self.library.photos("", "北京", 0, "name")["total"], 1)
        for i in range(65):
            bmp(self.root / f"page-{i:03}.bmp")
        self.library.scan()
        page = self.library.photos("", "", 0, "name")
        self.assertEqual(len(page["items"]), 60)
        next_page = self.library.photos("", "", page["next"], "name")
        self.assertEqual(len(next_page["items"]), 7)
        self.assertFalse({p["id"] for p in page["items"]} & {p["id"] for p in next_page["items"]})
        (self.root / "根目录.bmp").unlink()
        self.library.scan()
        self.assertEqual(self.library.status()["total"], 66)

    def test_preview_range_and_originals_remain_unchanged(self):
        ident = self.library.photos("", "", 0, "name")["items"][0]["id"]
        status, headers, body = self.request("thumb/" + ident)
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b"\xff\xd8"))
        self.assertEqual(headers["Cache-Control"], "private, no-cache")
        self.assertEqual(self.request("thumb/" + ident, extra={"If-None-Match": headers["ETag"]})[0], 304)
        status, headers, body = self.request("original/" + ident, extra={"Range": "bytes=0-1"})
        self.assertEqual((status, body), (206, b"BM"))
        self.assertEqual(self.request("original/" + ident, extra={"Range": "bytes=999999-"})[0], 416)
        self.assertEqual(self.request("original/" + ident, method="HEAD")[2], b"")
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            self.assertEqual(self.request("original/" + ident, method=method)[0], 405)
        after = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(self.before, after)

    def test_original_display_and_explicit_download_are_separate(self):
        item = self.library.photos("", "", 0, "name")["items"][0]
        ident = item['id']
        status, headers, body = self.request('view-original/' + ident)
        self.assertEqual(status, 200); self.assertEqual(headers['Content-Disposition'], 'inline')
        self.assertEqual(headers['Content-Type'], 'image/jpeg'); self.assertTrue(body.startswith(b'\xff\xd8'))
        status, headers, body = self.request('original/' + ident + '?download=1')
        self.assertEqual(status, 200); self.assertTrue(headers['Content-Disposition'].startswith("attachment; filename*=UTF-8''"))
        self.assertEqual(body, self.library.photo(ident)[1].read_bytes())
        status, headers, body = self.request('original/' + ident + '?download=1', extra={'Range':'bytes=0-1'})
        self.assertEqual((status, body),(206,b'BM')); self.assertIn('attachment',headers['Content-Disposition'])

    def test_paths_and_cache_are_separate(self):
        for path in ("../secret.jpg", "C:/secret.jpg", "旅行/../../secret.jpg", "旅行\\secret.jpg"):
            with self.assertRaises((ValueError, PermissionError, FileNotFoundError)):
                self.library.safe_path(path, self.source_id)
        with self.assertRaises(ValueError):
            Library(self.root, self.root / "cache", self.ffmpeg)
        outside = self.base / "outside.bmp"
        bmp(outside)
        try:
            (self.root / "link.bmp").symlink_to(outside)
        except OSError:
            return
        self.library.scan()
        self.assertEqual(self.library.status()["total"], 2)
        with self.assertRaises(PermissionError):
            self.library.safe_path("link.bmp", self.source_id)


if __name__ == "__main__":
    unittest.main()
