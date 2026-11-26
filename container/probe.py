import errno
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from library import SourceError
from main import MountedLibrary
from server import BuckyAuth


def hashes():
    return {str(p.relative_to("/photos")): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path("/photos").rglob("*.bmp")}


def main():
    expected = {f"{folder}/sample-{i}.bmp" for folder in ("family", "travel") for i in range(1, 4)}
    before = hashes()
    assert set(before) == expected, "This probe requires exactly the six synthetic fixture images"
    with tempfile.TemporaryDirectory(prefix="luz-dv-") as data:
        library = MountedLibrary(None, data, shutil.which("ffmpeg"))
        try:
            first = library.add_source("/photos/family", "Family")
            library.add_source("/photos/travel", "Travel")
            library.scan()
            assert library.status()["total"] == 6
            photo = library.photos("", "", 0, "name", first["id"])["items"][0]
            preview = library.preview(photo["id"], False)
            assert preview.read_bytes().startswith(b"\xff\xd8")
            for denied in ("/tmp", "/etc", "/opt"):
                try:
                    library.add_source(denied, "Not photos")
                except SourceError:
                    pass
                else:
                    raise AssertionError("Unmapped directory accepted")
            try:
                Path("/photos/.luz-readonly-probe").write_text("must fail")
            except OSError as error:
                assert error.errno in (errno.EROFS, errno.EACCES, errno.EPERM)
                readonly_errno = error.errno
            else:
                raise AssertionError("Photo mount is writable")
            library.close()
            library = MountedLibrary(None, data, shutil.which("ffmpeg"))
            assert library.status()["total"] == 6
            library.remove_source(first["id"])
            assert library.status()["total"] == 3
            assert hashes() == before
            assert not BuckyAuth("probe-owner", "http://host.wslc.internal:4020/kapi/control-panel",
                                 host_gateway="host.wslc.internal").allowed("invalid-test-token")
            print(json.dumps({"photos": 6, "sources": 2, "jpeg_preview": True,
                              "readonly_errno": readonly_errno, "originals_unchanged": True,
                              "index_reopen": True, "outside_mount_rejected": True,
                              "invalid_identity_rejected": True}))
        finally:
            library.close()


if __name__ == "__main__":
    main()
