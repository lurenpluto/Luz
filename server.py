from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import mimetypes
import os
import re
import subprocess
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit


from library import Library, SourceError
from portable_favorites import principal
from photo_maps import PhotoMaps, MapsError


BASE = "/photo-album/"
WEB = Path(__file__).parent / "web"


class BuckyAuth:
    def __init__(self, owner: str, endpoint: str, host_gateway: str | None = None):
        self.owner = owner
        self.endpoint = urlsplit(endpoint)
        allowed_hosts = {"127.0.0.1", "localhost"}
        if host_gateway in {"host.wslc.internal", "host.docker.internal"}:
            allowed_hosts.add(host_gateway)
        if self.endpoint.scheme != "http" or self.endpoint.hostname not in allowed_hosts:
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
        self.maps = PhotoMaps(library)
        self.auth = auth
        self.hosts = set(hosts)
        self.zone_host = zone_host
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "Luz/0.8.0"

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

    def login_required(self, host):
        error = {"error": "请先使用相册所有者的 BuckyOS 账号登录"}
        if self.server.zone_host:
            zone = self.server.zone_host
            destination = "https://" + (host if host not in ("127.0.0.1", "localhost") else zone)
            destination += "/" if host == "photo-album." + zone else BASE
            error["login_url"] = "https://sys." + zone + "/login?" + urlencode({"redirect_url": destination})
        return self.response(401, error)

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
            static = {"": "index.html", "index.html": "index.html", "app.js": "app.js", "timeline.js": "timeline.js", "albums.js": "albums.js", "album-editor.js": "album-editor.js", "favorites.js": "favorites.js", "photo-editor.js": "photo-editor.js", "maps.js": "maps.js", "style.css": "style.css", "icon.svg": "icon.svg"}
            if path in static:
                file = WEB / static[path]
                content_type = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}[file.suffix]
                return self.response(200, file.read_bytes(), content_type)
            if not self.authorized():
                return self.login_required(host)
            params = parse_qs(target.query, keep_blank_values=True)
            value = lambda name, default="": params.get(name, [default])[0]
            library = self.server.library
            if path == 'api/map-settings':
                return self.response(200, self.server.maps.settings())
            place = re.fullmatch(r'api/photo-place/([0-9a-f]{32})', path)
            map_image = re.fullmatch(r'api/photo-map/([0-9a-f]{32})', path)
            if place or map_image:
                if self.command == 'HEAD':
                    return self.response(405, {'error': '位置查询需要 GET 请求'})
                if place:
                    return self.response(200, self.server.maps.details(place[1]))
                body, kind = self.server.maps.image(map_image[1], value('ticket'))
                return self.response(200, body, kind)
            if path == "api/status":
                return self.response(200, library.status(value("source")))
            if path == "api/directories":
                return self.response(200, library.directories(value("path"), max(0, int(value("offset", "0")))))
            if path == "api/albums":
                return self.response(200, library.album_view(value("source"), value("parent")[:2048] if "parent" in params else None,
                    value("mode", "events"), value("q")[:200], max(0, min(int(value("offset", "0")), 10_000_000)), value("revision")))
            if path == "api/timeline":
                return self.response(200, library.timeline(value("album")[:2048], value("q")[:200], value("source"), value("year"), value("direct") == "1", value("favorites") == "1"))
            if path == 'api/album-metadata':
                return self.response(200, library.album_metadata(value('source'), value('path')))
            if path == "api/photos":
                offset = max(0, min(int(value("offset", "0")), 10_000_000))
                return self.response(200, library.photos(value("album")[:2048], value("q")[:200], offset, value("sort", "name"), value("source"), value("year"), value("month"), value("revision"), value("anchor"), value("direct") == "1", value("favorites") == "1"))
            photo_location = re.fullmatch(r"api/photo-location/([0-9a-f]{32})", path)
            if photo_location:
                return self.response(200, library.photo_location(photo_location[1], value('retry') == '1'))
            photo_metadata = re.fullmatch(r"api/photo-metadata/([0-9a-f]{32})", path)
            if photo_metadata:
                return self.response(200, library.photo_metadata(photo_metadata[1]))
            favorite = re.fullmatch(r"api/favorites/([0-9a-f]{32})", path)
            if favorite:
                return self.response(200, library.favorite(favorite[1]))
            match = re.fullmatch(r"(thumb|preview|original|view-original)/([0-9a-f]{32})", path)
            if match:
                kind, ident = match.groups()
                disposition = None
                if kind in ('original', 'view-original'):
                    row, file = library.photo(ident)
                    content_type = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                    if kind == 'view-original':
                        if file.suffix.lower() not in ('.jpg', '.jpeg', '.png', '.webp', '.gif'):
                            file = library.preview(ident, True, original=True)
                            content_type = 'image/jpeg'
                        disposition = 'inline'
                    elif value('download') == '1':
                        disposition = "attachment; filename*=UTF-8''" + quote(row['name'], safe='')
                else:
                    file = library.preview(ident, kind == "preview")
                    content_type = "image/jpeg"
                return self.file_response(file, content_type, disposition)
            self.response(404, {"error": "Not found"})
        except MapsError as error:
            self.response(error.status, {"error": str(error)})
        except SourceError as error:
            self.response(error.status, {"error": str(error), "source_id": error.source_id})
        except (FileNotFoundError, PermissionError):
            self.response(404, {"error": "照片已移动、不可读，或位于来源目录之外"})
        except (ValueError, OSError, subprocess.SubprocessError, TimeoutError) as error:
            if isinstance(error, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                return
            self.response(422, {"error": "暂时无法读取或转换这张照片"})

    def file_response(self, path, content_type, disposition=None):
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
            if disposition:
                self.send_header("Content-Disposition", disposition)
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
        try:
            host = urlsplit("//" + self.headers.get("Host", ""))
            if host.hostname not in self.server.hosts:
                return self.response(403, {"error": "Unknown host"})
            path = urlsplit(self.path).path
            favorite = re.fullmatch(re.escape(BASE) + r"api/favorites/([0-9a-f]{32})", path)
            photo_metadata = re.fullmatch(re.escape(BASE) + r"api/photo-metadata/([0-9a-f]{32})", path)
            album_metadata = path == BASE + "api/album-metadata"
            migration = path == BASE + "api/favorites/migrate"
            maps_settings = path == BASE + "api/map-settings"
            if not maps_settings and not favorite and not migration and not album_metadata and not photo_metadata and path != BASE + "api/sources" and not re.fullmatch(re.escape(BASE) + r"api/sources/[0-9a-f]{32}/(rename|scan|remove)", path):
                return self.read_only()
            if not self.authorized():
                return self.login_required(host.hostname)
            origin = self.headers.get("Origin")
            if origin:
                parsed = urlsplit(origin)
                if parsed.scheme != ("http" if host.hostname in ("127.0.0.1", "localhost") else "https") or parsed.netloc != host.netloc:
                    return self.response(403, {"error": "请从 Luz 页面执行此操作。"})
            elif not self.headers.get("Authorization", "").startswith("Bearer "):
                return self.response(403, {"error": "缺少请求来源。"})
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return self.response(403, {"error": "请从 Luz 页面执行此操作。"})
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                return self.response(415, {"error": "请求需要使用 JSON。"})
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= (131072 if photo_metadata else 32768 if album_metadata else 8192):
                return self.response(413, {"error": "请求内容为空或过大。"})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise SourceError("请求内容格式无效。")
            library = self.server.library
            if maps_settings:
                return self.response(200, self.server.maps.settings(payload))
            if photo_metadata:
                if set(payload) != {'revision', 'changes'} or not isinstance(payload['changes'], dict):
                    raise SourceError('请提供照片信息版本和修改字段。')
                return self.response(200, library.photo_metadata(photo_metadata[1], payload['revision'], payload['changes']))
            if album_metadata:
                if set(payload) != {'source', 'path', 'revision', 'changes'}:
                    raise SourceError('请提供相册位置、版本和修改字段。')
                return self.response(200, library.save_album_metadata(payload['source'], payload['path'], payload['revision'], payload['changes']))
            if migration:
                if payload:
                    raise SourceError('迁移请求不需要参数。')
                return self.response(202,library.retry_favorite_migration())
            if favorite:
                if set(payload) != {"favorite", "revision"} or type(payload["favorite"]) is not bool or not isinstance(payload["revision"],str) or not payload["revision"]:
                    raise SourceError("请提供有效的收藏状态。")
                return self.response(200, library.favorite(favorite[1], payload["favorite"], payload["revision"]))
            if path == BASE + "api/sources":
                if set(payload) - {"path", "name", "recursive"}:
                    raise SourceError("来源配置包含未知字段。")
                return self.response(201, library.add_source(payload.get("path"), payload.get("name"), payload.get("recursive", True)))
            ident, action = path.split("/")[-2:]
            if set(payload) - ({"name"} if action == "rename" else set()):
                raise SourceError("请求包含未知字段。")
            if action == "rename":
                return self.response(200, library.rename_source(ident, payload.get("name")))
            if action == "scan":
                return self.response(202, library.request_scan(ident))
            return self.response(200, library.remove_source(ident))
        except MapsError as error:
            self.response(error.status, {"error": str(error)})
        except SourceError as error:
            self.response(error.status, {"error": str(error), "source_id": error.source_id})
        except (ValueError, UnicodeError):
            self.response(400, {"error": "请求内容格式无效。"})
        except OSError:
            self.response(422, {"error": "暂时无法读取目录，请检查磁盘和访问权限。"})

    def read_only(self):
        self.response(405, {"error": "原照片只读，不提供上传、修改或删除接口。"})

    do_PUT = read_only
    do_PATCH = read_only
    do_DELETE = read_only


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--data-dir", type=Path, default=Path(__file__).parent / ".local")
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--exiftool", type=Path)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--zone-host", required=True)
    parser.add_argument("--port", type=int, default=47831)
    parser.add_argument("--identity-endpoint", default="http://127.0.0.1:4020/kapi/control-panel")
    args = parser.parse_args()
    library = Library(args.root, args.data_dir, args.ffmpeg, owner=principal(args.owner,args.zone_host), exiftool=args.exiftool)
    auth = BuckyAuth(args.owner, args.identity_endpoint)
    server = AlbumServer(("127.0.0.1", args.port), library, auth, ["127.0.0.1", "localhost", args.zone_host, "sys." + args.zone_host, "photo-album." + args.zone_host], args.zone_host)
    threading.Thread(target=library.background_scan, daemon=True).start()
    print(f"Photo album: http://127.0.0.1:{args.port}{BASE} (BuckyOS owner login required)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        library.close()
        server.server_close()


if __name__ == "__main__":
    main()
