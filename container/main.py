import json
import os
import shutil
import threading
from pathlib import Path

from library import Library, SourceError
from portable_favorites import principal
from server import AlbumServer, BASE, BuckyAuth, Handler


class MountedLibrary(Library):
    def _directory(self, value):
        path = super()._directory(value)
        if not path.is_relative_to(Path("/photos")):
            raise SourceError("请选择已挂载的照片目录（/photos）。")
        return path

    def directories(self, path="", offset=0):
        result = super().directories(path or "/photos", offset)
        if result["path"] == "/photos":
            result["parent"] = None
        return result


class ContainerHandler(Handler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(302)
            self.send_header("Location", BASE)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        super().do_GET()


def main():
    owner = os.environ["BUCKYOS_OWNER_USER_ID"]
    data = Path(os.environ["BUCKYOS_DATA_DIR"])
    gateway = os.environ["BUCKYOS_HOST_GATEWAY"]
    if gateway not in {"host.wslc.internal", "host.docker.internal"}:
        raise ValueError("Unsupported BuckyOS host gateway")
    config = json.loads(os.environ["app_instance_config"])
    spec = config["node_execution_spec"]
    zone = spec["service_spec_config"]["bash_envs"]["LUZ_ZONE_HOST"]
    hostname = config["node_execution_spec"]["app_host_name"] + "." + zone
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("BuckyOS ext-core ffmpeg is required")
    library = MountedLibrary(None, data, ffmpeg, owner=principal(owner,zone))
    auth = BuckyAuth(owner, f"http://{gateway}:4020/kapi/control-panel", host_gateway=gateway)
    port = int(os.environ["BUCKYOS_SERVICE_PORT"])
    server = AlbumServer(("0.0.0.0", port), library, auth, ["127.0.0.1", "localhost", hostname], zone)
    server.RequestHandlerClass = ContainerHandler
    release = json.loads((Path(__file__).parent / "release.json").read_text(encoding="utf-8"))
    print(f"Luz {release['version']} container listening on {port}", flush=True)
    threading.Thread(target=library.background_scan, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        library.close()
        server.server_close()


if __name__ == "__main__":
    main()
