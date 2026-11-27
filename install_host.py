import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--buckyos-root", type=Path, required=True)
    parser.add_argument("--photo-root", type=Path)
    parser.add_argument("--exiftool", type=Path)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--zone-host", required=True)
    parser.add_argument("--autostart", action="store_true")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("This installer is for Windows")
    source = Path(__file__).resolve().parent
    buckyos = args.buckyos_root.resolve(strict=True)
    photos = args.photo_root.resolve(strict=True) if args.photo_root else None
    target = buckyos / "local" / "photo-album"
    ffmpeg = buckyos / "tools" / "store" / "ext-core" / "conda" / "Library" / "bin" / "ffmpeg.exe"
    if not ffmpeg.is_file() or (photos is not None and not photos.is_dir()):
        parser.error("The photo directory and installed FFmpeg are required")
    if photos is not None and (target.resolve().is_relative_to(photos) or photos.is_relative_to(target.resolve())):
        parser.error("Runtime/cache must be separate from the photo directory")
    target.mkdir(parents=True, exist_ok=True)
    previous_config = json.loads((target / 'service.json').read_text(encoding='utf-8')) if (target / 'service.json').exists() else {}
    exiftool = args.exiftool or previous_config.get('exiftool') or shutil.which('exiftool')
    if exiftool and not Path(exiftool).is_file():
        parser.error('Configured ExifTool does not exist')
    data = target / "data"
    data.mkdir(exist_ok=True)
    for name in ("server.py", "library.py", "metadata.py", "album_catalog.py", "album_store.py", "portable_favorites.py", "xmp_store.py", "photo_maps.py", "run_service.py"):
        shutil.copy2(source / name, target / name)
    (target / "web").mkdir(exist_ok=True)
    for name in ("index.html", "app.js", "timeline.js", "albums.js", "album-editor.js", "photo-editor.js", "favorites.js", "maps.js", "style.css", "icon.svg"):
        shutil.copy2(source / "web" / name, target / "web" / name)
    source_db = source / ".local" / "library.sqlite"
    if source_db.exists() and not (data / "library.sqlite").exists():
        with sqlite3.connect(source_db) as original, sqlite3.connect(data / "library.sqlite") as installed:
            original.backup(installed)
    (target / "service.json").write_text(json.dumps({"photo_root": str(photos) if photos else None, "owner": args.owner, "zone_host": args.zone_host, "ffmpeg": str(ffmpeg), "exiftool": str(Path(exiftool).resolve()) if exiftool else None}, ensure_ascii=False, indent=2), encoding="utf-8")
    python = Path(sys.executable).with_name("pythonw.exe")
    if not python.is_file():
        parser.error("pythonw.exe is required for the background service")
    command = [str(python), str(target / "run_service.py")]
    if args.autostart:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            winreg.SetValueEx(key, "BuckyOS Photo Album", 0, winreg.REG_SZ, subprocess.list2cmdline(command))
    process = subprocess.Popen(command, cwd=target, creationflags=subprocess.CREATE_NO_WINDOW)
    (target / "process.json").write_text(json.dumps({"pid": process.pid}), encoding="utf-8")
    print(json.dumps({"runtime": str(target), "pid": process.pid, "autostart": args.autostart}))


if __name__ == "__main__":
    main()
