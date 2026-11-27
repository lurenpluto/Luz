import json
import sys
from pathlib import Path

import server


root = Path(__file__).resolve().parent
config = json.loads((root / "service.json").read_text(encoding="utf-8"))
sys.stdout = open(root / "server.log", "a", encoding="utf-8", buffering=1)
sys.stderr = sys.stdout
sys.argv = [str(root / "server.py"), "--data-dir", str(root / "data"), "--ffmpeg", config["ffmpeg"], "--owner", config["owner"], "--zone-host", config["zone_host"]]
if config.get("photo_root"):
    sys.argv.extend(["--root", config["photo_root"]])
if config.get("exiftool"):
    sys.argv.extend(["--exiftool", config["exiftool"]])
server.main()
