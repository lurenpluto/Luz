import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class GatewayTests(unittest.TestCase):
    def test_only_album_paths_on_zone_hosts_are_forwarded(self):
        binary = os.environ.get("PHOTO_TEST_GATEWAY") or shutil.which("cyfs_gateway")
        if not binary or not Path(binary).is_file():
            self.skipTest("Set PHOTO_TEST_GATEWAY to an existing gateway executable")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "node.json").write_text(json.dumps({"this_zone_host": "test.buckyos.io"}))
            config = json.loads(Path(__file__).with_name("gateway.json").read_text())
            config["collections"] = {"NODE_INFO": {"type": "json_map", "file_path": str(root / "node.json"), "only_read_file": True}}
            server = config["servers"]["node_gateway"]
            server["type"] = "http"
            server["hook_point"]["main"]["blocks"]["fallback"] = {"priority": 5, "block": 'return "unchanged";'}
            config_path = root / "config.json"
            config_path.write_text(json.dumps(config))
            cases = [("test.buckyos.io", "/photo-album/api/photos", True), ("sys.test.buckyos.io", "/photo-album/", True), ("photo-album.test.buckyos.io", "/photo-album/api/photos", True), ("other.test.buckyos.io", "/photo-album/", False), ("test.buckyos.io", "/nfs/v1/hello", False), ("test.buckyos.io", "/", False)]
            for host, path, expected in cases:
                req = root / "request.json"
                req.write_text(json.dumps({"id": "server:node_gateway:main", "input": {"REQ": {"host": host, "path": path, "url": "https://" + host + path}}, "output": ["REQ"]}))
                result = subprocess.run([str(binary), "debug", "--config_file", str(config_path), "--req_file", str(req)], capture_output=True, text=True, encoding="utf-8", timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual("tcp:///127.0.0.1:47831" in result.stdout, expected, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
