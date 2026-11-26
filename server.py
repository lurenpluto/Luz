from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import json
import mimetypes
import os
import re
import sqlite3
import subprocess
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit


BASE = "/photo-album/"
WEB = Path(__file__).parent / "web"
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif"}


def linked(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


class Library:
    def __init__(self, root: Path, data: Path, ffmpeg: Path, cache_bytes: int = 2 * 1024**3):
        self.root = root.resolve(strict=True)
        self.data = data.resolve()
        if self.data.is_relative_to(self.root) or self.root.is_relative_to(self.data):
            raise ValueError("The index/cache directory must be separate from the photo directory")
        if not self.root.is_dir():
            raise ValueError("Photo root is not a directory")
        self.data.mkdir(parents=True, exist_ok=True)
        self.cache = self.data / "previews"
        self.cache.mkdir(exist_ok=True)
        self.ffmpeg = ffmpeg.resolve(strict=True)
        self.cache_bytes = cache_bytes
        self.scan_lock = threading.Lock()
        self.cache_lock = threading.Lock()
        self.cached_bytes = 0
        self.thumb_slots = threading.BoundedSemaphore(2)
        self.image_locks = [threading.Lock() for _ in range(64)]
        self.stop = threading.Event()
        self.progress = {"scanning": False, "scanned": 0, "errors": 0, "last_scan": None}
        with self.db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS photos (
                    id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, folder TEXT NOT NULL,
                    name TEXT NOT NULL, size INTEGER NOT NULL, mtime INTEGER NOT NULL, generation TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS photos_folder ON photos(folder, path);
                CREATE INDEX IF NOT EXISTS photos_mtime ON photos(mtime DESC, path);
                CREATE TABLE IF NOT EXISTS folders (path TEXT PRIMARY KEY, parent TEXT NOT NULL, name TEXT NOT NULL);
            """)
            previous = db.execute("SELECT value FROM settings WHERE key='root'").fetchone()
            if previous and previous[0] != str(self.root):
                raise ValueError("This index belongs to a different photo root; choose a separate data directory")
            db.execute("INSERT OR REPLACE INTO settings VALUES ('root', ?)", (str(self.root),))
        self.prune_cache()

    @contextlib.contextmanager
    def db(self):
        db = sqlite3.connect(self.data / "library.sqlite", timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def safe_path(self, relative: str) -> Path:
        parts = relative.split("/")
        if not relative or any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts):
            raise ValueError("Invalid photo path")
        current = self.root
        for part in parts:
            current = current / part
            if linked(current):
                raise PermissionError("Linked directories and files are not served")
        real = current.resolve(strict=True)
        if not real.is_relative_to(self.root) or not real.is_file():
            raise PermissionError("Photo is outside the configured root")
        return real

    def scan(self):
        if not self.scan_lock.acquire(blocking=False):
            return
        self.progress.update(scanning=True, scanned=0, errors=0)
        generation = str(time.time_ns())
        stack = [self.root]
        batch = []
        folders = []
        try:
            while stack and not self.stop.is_set():
                folder = stack.pop()
                try:
                    if folder != self.root and linked(folder):
                        continue
                    with os.scandir(folder) as entries:
                        for entry in entries:
                            path = Path(entry.path)
                            if entry.is_symlink() or linked(path):
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                rel = path.relative_to(self.root).as_posix()
                                folders.append((rel, rel.rpartition("/")[0], entry.name))
                                stack.append(path)
                            elif entry.is_file(follow_symlinks=False) and path.suffix.lower() in EXTENSIONS:
                                stat = entry.stat(follow_symlinks=False)
                                rel = path.relative_to(self.root).as_posix()
                                ident = hashlib.sha256(rel.encode("utf-8")).hexdigest()[:32]
                                batch.append((ident, rel, rel.rpartition("/")[0], entry.name, stat.st_size, stat.st_mtime_ns, generation))
                                self.progress["scanned"] += 1
                            if len(batch) >= 200 or len(folders) >= 200:
                                self.save_batch(batch, folders)
                except OSError:
                    self.progress["errors"] += 1
            self.save_batch(batch, folders)
            if not self.stop.is_set() and self.progress["errors"] == 0:
                with self.db() as db:
                    db.execute("DELETE FROM photos WHERE generation != ?", (generation,))
                    db.execute("DELETE FROM folders WHERE path NOT IN (SELECT folder FROM photos) AND NOT EXISTS (SELECT 1 FROM photos WHERE substr(photos.folder,1,length(folders.path)+1)=folders.path||'/')")
            self.progress["last_scan"] = int(time.time())
        finally:
            self.progress["scanning"] = False
            self.scan_lock.release()

    def save_batch(self, batch, folders):
        with self.db() as db:
            db.executemany("INSERT INTO photos VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET size=excluded.size,mtime=excluded.mtime,generation=excluded.generation", batch)
            db.executemany("INSERT OR REPLACE INTO folders VALUES (?,?,?)", folders)
        batch.clear()
        folders.clear()

    def background_scan(self):
        while not self.stop.is_set():
            try:
                self.scan()
            except Exception as error:
                self.progress.update(scanning=False, errors=self.progress["errors"] + 1)
                print(f"Index failed: {type(error).__name__}", flush=True)
            self.stop.wait(1800)

    def status(self):
        with self.db() as db:
            count = db.execute("SELECT count(*) FROM photos").fetchone()[0]
            albums = db.execute("SELECT count(*) FROM folders WHERE parent='' ").fetchone()[0]
        return {**self.progress, "total": count, "albums": albums, "root": str(self.root), "read_only": True}

    def albums(self, parent: str):
        with self.db() as db:
            return [dict(row) for row in db.execute("SELECT path,name FROM folders WHERE parent=? ORDER BY name COLLATE NOCASE LIMIT 2000", (parent,))]

    def photos(self, album: str, query: str, offset: int, order: str):
        where = []
        args = []
        if album:
            where.append("(folder=? OR substr(folder,1,?)=?)")
            args.extend((album, len(album) + 1, album + "/"))
        if query:
            where.append("path LIKE ? ESCAPE '\\'")
            args.append("%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        clause = " WHERE " + " AND ".join(where) if where else ""
        sorting = {"name": "path COLLATE NOCASE", "newest": "mtime DESC,path", "oldest": "mtime,path"}.get(order, "path COLLATE NOCASE")
        with self.db() as db:
            total = db.execute("SELECT count(*) FROM photos" + clause, args).fetchone()[0]
            rows = db.execute("SELECT id,name,folder,size,mtime FROM photos" + clause + " ORDER BY " + sorting + " LIMIT 60 OFFSET ?", [*args, offset]).fetchall()
        return {"items": [dict(row) for row in rows], "total": total, "offset": offset, "next": offset + len(rows) if offset + len(rows) < total else None}

    def photo(self, ident: str):
        if not re.fullmatch(r"[0-9a-f]{32}", ident):
            raise FileNotFoundError()
        with self.db() as db:
            row = db.execute("SELECT * FROM photos WHERE id=?", (ident,)).fetchone()
        if not row:
            raise FileNotFoundError()
        return row, self.safe_path(row["path"])

    def preview(self, ident: str, large: bool):
        row, source = self.photo(ident)
        stat = source.stat()
        size = 1920 if large else 480
        key = hashlib.sha256(f"{ident}:{stat.st_size}:{stat.st_mtime_ns}:{size}:v1".encode()).hexdigest()
        target = self.cache / (key + ".jpg")
        with self.image_locks[int(key[:4], 16) % len(self.image_locks)]:
            if target.exists():
                stat = target.stat()
                os.utime(target, ns=(time.time_ns(), stat.st_mtime_ns))
                return target
            if not self.thumb_slots.acquire(timeout=25):
                raise TimeoutError("Preview service busy; retry shortly")
            temporary = self.cache / (key + ".tmp.jpg")
            try:
                command = [str(self.ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(source), "-vf", f"scale={size}:{size}:force_original_aspect_ratio=decrease", "-frames:v", "1", "-q:v", "4", "-threads", "1", "-update", "1", "-y", str(temporary)]
                result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=45, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if result.returncode or not temporary.is_file():
                    raise ValueError("This image cannot be previewed by the installed converter")
                if source.stat().st_mtime_ns != stat.st_mtime_ns:
                    raise ValueError("Photo changed while previewing; refresh and retry")
                temporary.replace(target)
                with self.cache_lock:
                    self.cached_bytes += target.stat().st_size
                    over_budget = self.cached_bytes > self.cache_bytes
                if over_budget:
                    self.prune_cache()
                return target
            finally:
                temporary.unlink(missing_ok=True)
                self.thumb_slots.release()

    def prune_cache(self):
        with self.cache_lock:
            files = []
            for path in self.cache.glob("*.jpg"):
                if re.fullmatch(r"[0-9a-f]{64}\.jpg", path.name):
                    try:
                        stat = path.stat()
                        files.append((stat.st_atime_ns, stat.st_size, path))
                    except OSError:
                        pass
            used = sum(entry[1] for entry in files)
            target_bytes = int(self.cache_bytes * 0.9) if used > self.cache_bytes else self.cache_bytes
            for _, size, path in sorted(files):
                if used <= target_bytes:
                    break
                try:
                    path.unlink()
                    used -= size
                except OSError:
                    pass
            self.cached_bytes = used


class BuckyAuth:
    def __init__(self, owner: str, endpoint: str):
        self.owner = owner
        self.endpoint = urlsplit(endpoint)
        if self.endpoint.scheme != "http" or self.endpoint.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError("Identity verification must use the local Control Panel")
        self.cache = {}
        self.lock = threading.Lock()

    def allowed(self, token: str) -> bool:
        if not token or len(token) > 16384:
            return False
        key = hashlib.sha256(token.encode()).hexdigest()
        now = time.monotonic()
        with self.lock:
            if self.cache.get(key, 0) > now:
                return True
        conn = http.client.HTTPConnection(self.endpoint.hostname, self.endpoint.port or 80, timeout=5)
        try:
            payload = json.dumps({"method": "auth.current_identity", "params": {}, "sys": [1, token]})
            conn.request("POST", self.endpoint.path or "/kapi/control-panel", payload, {"Content-Type": "application/json"})
            response = conn.getresponse()
            data = json.loads(response.read(1024 * 1024))
            identity = data.get("result", {})
            allowed = response.status == 200 and isinstance(identity, dict) and identity.get("user_id") == self.owner and identity.get("restricted") is False
            if allowed:
                with self.lock:
                    self.cache = {k: exp for k, exp in self.cache.items() if exp > now}
                    if len(self.cache) >= 256:
                        self.cache.clear()
                    self.cache[key] = now + 10
            return allowed
        except (OSError, ValueError, http.client.HTTPException):
            return False
        finally:
            conn.close()


class AlbumServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, library, auth, hosts, zone_host=None):
        self.library = library
        self.auth = auth
        self.hosts = set(hosts)
        self.zone_host = zone_host
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "PhotoAlbum/0.1"

    def log_message(self, format, *args):
        pass

    def response(self, status, data, content_type="application/json; charset=utf-8"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.headers_safe()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def headers_safe(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'self'")

    def authorized(self):
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if not token:
            try:
                cookies = SimpleCookie(self.headers.get("Cookie", ""))
                token = cookies["buckyos_session_token"].value if "buckyos_session_token" in cookies else ""
            except Exception:
                token = ""
        return self.server.auth.allowed(token)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            host = urlsplit("//" + self.headers.get("Host", "")).hostname
            if host not in self.server.hosts:
                return self.response(403, {"error": "Unknown host"})
            target = urlsplit(self.path)
            if not target.path.startswith(BASE):
                return self.response(404, {"error": "Not found"})
            path = target.path[len(BASE):]
            static = {"": "index.html", "index.html": "index.html", "app.js": "app.js", "style.css": "style.css", "icon.svg": "icon.svg"}
            if path in static:
                file = WEB / static[path]
                content_type = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}[file.suffix]
                return self.response(200, file.read_bytes(), content_type)
            if not self.authorized():
                error = {"error": "请先使用相册所有者的 BuckyOS 账号登录"}
                if self.server.zone_host:
                    zone = self.server.zone_host
                    destination = "https://" + (host if host not in ("127.0.0.1", "localhost") else zone)
                    destination += "/" if host == "photo-album." + zone else BASE
                    error["login_url"] = "https://sys." + zone + "/login?" + urlencode({"redirect_url": destination})
                return self.response(401, error)
            params = parse_qs(target.query)
            value = lambda name, default="": params.get(name, [default])[0]
            library = self.server.library
            if path == "api/status":
                return self.response(200, library.status())
            if path == "api/albums":
                return self.response(200, {"items": library.albums(value("parent")[:2048])})
            if path == "api/photos":
                offset = max(0, min(int(value("offset", "0")), 10_000_000))
                return self.response(200, library.photos(value("album")[:2048], value("q")[:200], offset, value("sort", "name")))
            match = re.fullmatch(r"(thumb|preview|original)/([0-9a-f]{32})", path)
            if match:
                kind, ident = match.groups()
                if kind == "original":
                    _, file = library.photo(ident)
                    content_type = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                else:
                    file = library.preview(ident, kind == "preview")
                    content_type = "image/jpeg"
                return self.file_response(file, content_type)
            self.response(404, {"error": "Not found"})
        except (FileNotFoundError, PermissionError):
            self.response(404, {"error": "照片已移动、不可读，或位于授权目录之外"})
        except (ValueError, OSError, subprocess.SubprocessError, TimeoutError) as error:
            if isinstance(error, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                return
            self.response(422, {"error": "暂时无法读取或转换这张照片"})

    def file_response(self, path, content_type):
        with path.open("rb") as stream:
            stat = os.fstat(stream.fileno())
            etag = f'"{stat.st_size:x}-{stat.st_mtime_ns:x}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("Cache-Control", "private, no-cache")
                self.send_header("ETag", etag)
                self.end_headers()
                return
            start, end = 0, stat.st_size - 1
            partial = self.headers.get("Range")
            if partial:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", partial)
                if not match or int(match[1]) >= stat.st_size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{stat.st_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start = int(match[1])
                end = min(int(match[2]) if match[2] else end, end)
                if end < start:
                    return self.response(416, {"error": "Invalid range"})
            length = max(0, end - start + 1)
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "private, no-cache")
            self.send_header("ETag", etag)
            self.send_header("Accept-Ranges", "bytes")
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{stat.st_size}")
            self.headers_safe()
            self.end_headers()
            if self.command == "HEAD":
                return
            stream.seek(start)
            while length:
                data = stream.read(min(length, 256 * 1024))
                if not data:
                    break
                self.wfile.write(data)
                length -= len(data)

    def do_POST(self):
        self.response(405, {"error": "相册只读，不提供上传、修改或删除接口"})

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=Path(__file__).parent / ".local")
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--zone-host", required=True)
    parser.add_argument("--port", type=int, default=47831)
    parser.add_argument("--identity-endpoint", default="http://127.0.0.1:4020/kapi/control-panel")
    args = parser.parse_args()
    library = Library(args.root, args.data_dir, args.ffmpeg)
    auth = BuckyAuth(args.owner, args.identity_endpoint)
    server = AlbumServer(("127.0.0.1", args.port), library, auth, ["127.0.0.1", "localhost", args.zone_host, "sys." + args.zone_host, "photo-album." + args.zone_host], args.zone_host)
    threading.Thread(target=library.background_scan, daemon=True).start()
    print(f"Photo album: http://127.0.0.1:{args.port}{BASE} (BuckyOS owner login required)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        library.stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
