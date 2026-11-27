import argparse
import json
import re
import shutil
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="luz-container-dv")
    parser.add_argument("--owner", required=True)
    parser.add_argument("--version", default="0.2.0")
    args = parser.parse_args()
    if not all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", item) for item in (args.name, args.owner)):
        parser.error("name and owner must be single DNS labels")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", args.version):
        parser.error("version must be major.minor.patch")
    source = Path(__file__).resolve().parent.parent
    project = source / ".local" / "container-project"
    payload, meta = project / "payload", project / "dapp_meta"
    payload.mkdir(parents=True, exist_ok=True)
    meta.mkdir(exist_ok=True)
    for name in ("server.py", "library.py", "metadata.py", "album_catalog.py", "album_store.py", "portable_favorites.py", "xmp_store.py", "photo_maps.py", "LICENSE", "NOTICE"):
        shutil.copy2(source / name, payload / name)
    shutil.copy2(source / "container" / "main.py", payload / "main.py")
    (payload / "web").mkdir(exist_ok=True)
    for name in ("index.html", "app.js", "timeline.js", "albums.js", "album-editor.js", "photo-editor.js", "favorites.js", "maps.js", "style.css", "icon.svg"):
        shutil.copy2(source / "web" / name, payload / "web" / name)
    (payload / "buckyos_script.json").write_text(json.dumps({"entry": "main.py"}), encoding="utf-8")
    (payload / "release.json").write_text(json.dumps({"version": args.version}), encoding="utf-8")
    app = {
        "schema_version": 1, "did": f"did:bns:{args.name}.{args.owner}", "name": args.name,
        "owner": f"did:bns:{args.owner}", "author": f"did:bns:{args.owner}",
        "version": args.version, "show_name": "Luz Container Test", "categories": ["dapp"],
        "permissions": [], "selector_type": "single",
        "service_config_tips": {
            "service_endpoints": {"www": {"protocol": "http", "inner_port": 3000, "required": True,
                "expose": {"route": {"type": "web"}, "scope": "", "allow_guest": False}}},
            "external_mount_points": {"/photos": {"mount_point_name": "照片目录", "access": "read_only",
                "reason": {"zh-CN": "保留原图原位，只读索引与展示"}}},
            "bash_envs": {"LUZ_ZONE_HOST": {"required": True, "description": {"zh-CN": "Zone 的访问域名"}}}
        }
    }
    pikg = {"schema_version": 1, "output_dir": "../dapp_dist", "pikg_file": f"{args.name}-{args.version}.pikg",
        "sub_pkgs": {"script": {"required": True, "source": {"type": "path", "path": "../payload"}}}}
    for name, value in (("app.json", app), ("pikg.json", pikg)):
        (meta / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    print(meta)


if __name__ == "__main__":
    main()
