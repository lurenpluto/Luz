from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import re
import sqlite3
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path, PurePosixPath

from xmp_store import XmpStore
from album_catalog import AlbumCatalog
from album_store import AlbumStore, AlbumDataError, resolve_cover
from portable_favorites import PortableFavorites, initialize as initialize_favorites, migration_status, principal
from metadata import HEIF_EXTENSIONS, MetadataCancelled, MetadataError, fallback_metadata, read_metadata, read_location


EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tiff", ".tif", ".heic", ".heif", ".avif"}


def linked(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


class SourceError(ValueError):
    def __init__(self, message, status=400, source_id=None):
        super().__init__(message)
        self.status = status
        self.source_id = source_id


class Library:
    def __init__(self, root, data, ffmpeg, cache_bytes=2 * 1024**3, owner=None, exiftool=None):
        self.data = Path(data).resolve()
        if root:
            self._separate(Path(root).resolve())
        self.data.mkdir(parents=True, exist_ok=True)
        self.cache = self.data / "previews"
        self.cache.mkdir(exist_ok=True)
        self.ffmpeg = Path(ffmpeg).resolve(strict=True)
        probe = self.ffmpeg.with_name('ffprobe' + self.ffmpeg.suffix)
        self.ffprobe = probe if probe.is_file() else None
        exiftool = exiftool or os.environ.get('LUZ_EXIFTOOL') or shutil.which('exiftool')
        self.exiftool = Path(exiftool).resolve() if exiftool else None
        self.cache_bytes = cache_bytes
        self.lock = threading.RLock()
        self.cache_lock = threading.RLock()
        self.album_lock = threading.Lock()
        self.album_snapshot = None
        self.thumb_slots = threading.BoundedSemaphore(2)
        self.scan_slots = threading.BoundedSemaphore(2)
        self.image_locks = [threading.Lock() for _ in range(64)]
        self.stop = threading.Event()
        self.tasks = {}
        self.metadata_wake = threading.Event()
        self.host = platform.node() or "运行 Luz 的电脑"
        self._initialize(root)
        self.portable = PortableFavorites(self, owner or principal())
        self.prune_cache()
        self.metadata_thread = threading.Thread(target=self._metadata_worker, name='luz-metadata', daemon=True)
        self.metadata_thread.start()

    @contextlib.contextmanager
    def db(self):
        db = sqlite3.connect(self.data / "library.sqlite", timeout=20)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _initialize(self, root):
        with self.db() as db:
            legacy = bool(db.execute("PRAGMA table_info(photos)").fetchall()) and not any(
                row["name"] == "source_id" for row in db.execute("PRAGMA table_info(photos)"))
            if legacy:
                backup = self.data / "library-v1-backup.sqlite"
                if not backup.exists():
                    with contextlib.closing(sqlite3.connect(backup)) as destination:
                        db.backup(destination)
            if not legacy and db.execute("PRAGMA table_info(photos)").fetchall() and not any(
                    row["name"] == "timeline_at" for row in db.execute("PRAGMA table_info(photos)")):
                backup = self.data / "library-v2-backup.sqlite"
                if not backup.exists():
                    with contextlib.closing(sqlite3.connect(backup)) as destination:
                        db.backup(destination)
            if not legacy and any(row["name"] == "timeline_at" for row in db.execute("PRAGMA table_info(photos)")) and not db.execute("PRAGMA table_info(favorites)").fetchall():
                backup = self.data / "library-v3-backup.sqlite"
                if not backup.exists():
                    with contextlib.closing(sqlite3.connect(backup)) as destination:
                        db.backup(destination)
            if db.execute("PRAGMA table_info(favorites)").fetchall() and not db.execute("PRAGMA table_info(photo_edits)").fetchall():
                backup = self.data / "library-v4-backup.sqlite"
                if not backup.exists():
                    with contextlib.closing(sqlite3.connect(backup)) as destination:
                        db.backup(destination)
            if db.execute("PRAGMA table_info(photo_edits)").fetchall() and not db.execute("PRAGMA table_info(album_manifests)").fetchall():
                backup = self.data / 'library-v5-backup.sqlite'
                if not backup.exists():
                    with contextlib.closing(sqlite3.connect(backup)) as destination:
                        db.backup(destination)
            if db.execute("PRAGMA table_info(album_manifests)").fetchall() and not db.execute("PRAGMA table_info(favorite_migration)").fetchall():
                backup = self.data / 'library-v6-backup.sqlite'
                if not backup.exists():
                    with contextlib.closing(sqlite3.connect(backup)) as destination:
                        db.backup(destination)
            if db.execute("PRAGMA table_info(album_manifests)").fetchall() and not db.execute("PRAGMA table_info(photo_locations)").fetchall():
                backup = self.data / 'library-v7-backup.sqlite'
                if not backup.exists():
                    with contextlib.closing(sqlite3.connect(backup)) as destination:
                        db.backup(destination)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS sources (
                id TEXT PRIMARY KEY,name TEXT NOT NULL,root TEXT NOT NULL UNIQUE,
                recursive INTEGER NOT NULL,state TEXT NOT NULL DEFAULT 'queued',
                scanned INTEGER NOT NULL DEFAULT 0,errors INTEGER NOT NULL DEFAULT 0,
                last_scan INTEGER,error TEXT NOT NULL DEFAULT '',revision INTEGER NOT NULL)""")
            if legacy:
                saved = db.execute("SELECT value FROM settings WHERE key='root'").fetchone()
                if not saved:
                    raise ValueError("The existing index has no photo root")
                legacy_root = Path(saved[0]).resolve()
                self._separate(legacy_root)
                source_id = uuid.uuid4().hex
                db.execute("INSERT INTO sources(id,name,root,recursive,revision) VALUES (?,?,?,?,?)",
                           (source_id, "我的照片", str(legacy_root), 1, time.time_ns()))
                db.execute("ALTER TABLE photos RENAME TO photos_v1")
                db.execute("ALTER TABLE folders RENAME TO folders_v1")
                db.execute("INSERT OR REPLACE INTO settings VALUES ('legacy_source',?)", (source_id,))
            db.execute("""CREATE TABLE IF NOT EXISTS photos (
                id TEXT PRIMARY KEY,source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                path TEXT NOT NULL,folder TEXT NOT NULL,name TEXT NOT NULL,
                size INTEGER NOT NULL,mtime INTEGER NOT NULL,generation TEXT NOT NULL,
                UNIQUE(source_id,path))""")
            db.execute("""CREATE TABLE IF NOT EXISTS folders (
                source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                path TEXT NOT NULL,parent TEXT NOT NULL,name TEXT NOT NULL,generation TEXT NOT NULL,
                PRIMARY KEY(source_id,path))""")
            if legacy:
                db.execute("INSERT INTO photos SELECT id,?,path,folder,name,size,mtime,generation FROM photos_v1", (source_id,))
                db.execute("INSERT INTO folders SELECT ?,path,parent,name,'' FROM folders_v1", (source_id,))
                db.execute("DROP TABLE photos_v1")
                db.execute("DROP TABLE folders_v1")
            db.execute("CREATE INDEX IF NOT EXISTS photos_folder ON photos(source_id,folder,path)")
            db.execute("CREATE INDEX IF NOT EXISTS photos_mtime ON photos(mtime,path,id)")
            db.execute("CREATE INDEX IF NOT EXISTS photos_name ON photos(path COLLATE NOCASE,id)")
            db.execute("CREATE INDEX IF NOT EXISTS photos_source_name ON photos(source_id,path COLLATE NOCASE,id)")
            db.execute("CREATE INDEX IF NOT EXISTS photos_source_mtime ON photos(source_id,mtime,path,id)")
            db.execute("CREATE INDEX IF NOT EXISTS folders_parent ON folders(source_id,parent)")
            initialized = db.execute("SELECT value FROM settings WHERE key='sources_initialized'").fetchone()
            if not initialized and not legacy and root:
                photo_root = self._directory(str(root))
                self._separate(photo_root)
                db.execute("INSERT INTO sources(id,name,root,recursive,revision) VALUES (?,?,?,?,?)",
                           (uuid.uuid4().hex, "我的照片", str(photo_root), 1, time.time_ns()))
            db.execute("INSERT OR REPLACE INTO settings VALUES ('sources_initialized','1')")
            self._initialize_metadata(db)
            self._repair_heif_metadata(db)
            db.execute("CREATE TABLE IF NOT EXISTS favorites (photo_id TEXT PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,created_at INTEGER NOT NULL)")
            db.execute("INSERT OR IGNORE INTO settings VALUES ('favorites_revision','0')")
            self._initialize_edits(db)
            db.execute("""CREATE TABLE IF NOT EXISTS album_manifests (
                source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,folder TEXT NOT NULL,
                revision TEXT NOT NULL,payload TEXT,error TEXT NOT NULL DEFAULT '',PRIMARY KEY(source_id,folder))""")
            db.execute("""CREATE TABLE IF NOT EXISTS album_assets (
                source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,folder TEXT NOT NULL,
                asset_id TEXT NOT NULL,revision TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(source_id,folder,asset_id))""")
            db.execute('CREATE INDEX IF NOT EXISTS album_assets_identity ON album_assets(source_id,asset_id)')
            initialize_favorites(db)
            db.execute("""CREATE TABLE IF NOT EXISTS photo_locations (
                photo_id TEXT PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
                size INTEGER NOT NULL,mtime INTEGER NOT NULL,state TEXT NOT NULL,
                latitude REAL,longitude REAL,error TEXT NOT NULL DEFAULT '')""")
            db.execute("CREATE INDEX IF NOT EXISTS locations_pending ON photo_locations(state) WHERE state='pending'")
            db.execute("INSERT OR REPLACE INTO settings VALUES ('schema_version','8')")
            db.execute("DELETE FROM settings WHERE key='root'")
            db.execute("UPDATE sources SET state='queued' WHERE state='scanning'")

    def _initialize_edits(self, db):
        initialized = bool(db.execute("PRAGMA table_info(photo_edits)").fetchall())
        db.execute("""CREATE TABLE IF NOT EXISTS photo_edits (
            original_id TEXT PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
            edited_id TEXT NOT NULL UNIQUE REFERENCES photos(id) ON DELETE CASCADE)""")
        db.execute("""CREATE TABLE IF NOT EXISTS photo_sidecars (
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            folder TEXT NOT NULL,stem TEXT NOT NULL,generation TEXT NOT NULL,
            PRIMARY KEY(source_id,folder,stem))""")
        db.execute("""CREATE VIEW IF NOT EXISTS visible_photos AS SELECT p.* FROM photos p
            WHERE NOT EXISTS(SELECT 1 FROM photo_edits e WHERE e.original_id=p.id)""")
        if not initialized:
            for row in db.execute("SELECT id FROM sources").fetchall():
                self._reconcile_edits(db, row['id'])

    def _reconcile_edits(self, db, source_id, folder=None):
        clause, args = "source_id=?", [source_id]
        if folder is not None:
            clause += " AND folder=?"
            args.append(folder)
        groups = {}
        for row in db.execute("SELECT id,folder,name FROM photos WHERE " + clause, args):
            match = re.fullmatch(r'IMG_(E?)([0-9]{4})', PurePosixPath(row['name']).stem, re.I)
            if match:
                pair = groups.setdefault((row['folder'], match[2]), [[], []])
                pair[bool(match[1])].append(row['id'])
        desired = {(a[0], b[0]) for a, b in groups.values() if len(a) == len(b) == 1}
        existing = {tuple(row) for row in db.execute("SELECT original_id,edited_id FROM photo_edits WHERE original_id IN (SELECT id FROM photos WHERE " + clause + ")", args)}
        if desired == existing:
            return
        db.executemany("DELETE FROM photo_edits WHERE original_id=? AND edited_id=?", existing - desired)
        db.executemany("INSERT INTO photo_edits VALUES (?,?)", desired - existing)
        mirrored = 0
        for original, edited in desired - existing:
            saved = db.execute("SELECT min(created_at) FROM favorites WHERE photo_id IN (?,?)", (original, edited)).fetchone()[0]
            if saved is not None:
                mirrored += db.executemany("INSERT OR IGNORE INTO favorites VALUES (?,?)", [(original, saved), (edited, saved)]).rowcount
        if mirrored:
            db.execute("UPDATE settings SET value=CAST(value AS INTEGER)+1 WHERE key='favorites_revision'")
        db.execute("UPDATE sources SET revision=? WHERE id=?", (time.time_ns(), source_id))

    def _initialize_metadata(self, db):
        columns = {row["name"] for row in db.execute("PRAGMA table_info(photos)")}
        definitions = {
            "timeline_at": "TEXT NOT NULL DEFAULT ''", "photo_date": "TEXT NOT NULL DEFAULT ''",
            "date_source": "TEXT NOT NULL DEFAULT 'mtime'", "date_precision": "TEXT NOT NULL DEFAULT 'second'",
            "captured_at": "TEXT", "width": "INTEGER", "height": "INTEGER", "rotation": "INTEGER",
            "metadata_state": "TEXT NOT NULL DEFAULT 'pending'", "metadata_error": "TEXT NOT NULL DEFAULT ''",
        }
        for name, definition in definitions.items():
            if name not in columns:
                db.execute(f"ALTER TABLE photos ADD COLUMN {name} {definition}")
        db.execute("""UPDATE photos SET
            timeline_at=strftime('%Y-%m-%dT%H:%M:%f',mtime/1000000000.0,'unixepoch','localtime'),
            photo_date=strftime('%Y-%m-%d',mtime/1000000000.0,'unixepoch','localtime')
            WHERE timeline_at=''""")
        db.execute("CREATE INDEX IF NOT EXISTS photos_timeline ON photos(timeline_at DESC,id DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS photos_source_timeline ON photos(source_id,timeline_at DESC,id DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS photos_folder_timeline ON photos(source_id,folder,timeline_at DESC,id DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS photos_metadata ON photos(source_id,metadata_state)")
        db.execute("""CREATE INDEX IF NOT EXISTS photos_pending ON photos(source_id,timeline_at DESC,id)
            WHERE metadata_state='pending'""")

    def _repair_heif_metadata(self, db):
        if db.execute("SELECT 1 FROM settings WHERE key='heif_metadata_version'").fetchone():
            return
        suffixes = tuple(HEIF_EXTENSIONS)
        condition = "lower(substr(name,-5)) IN (?,?,?)"
        db.execute("UPDATE sources SET revision=? WHERE id IN (SELECT source_id FROM photos WHERE " + condition + ")", (time.time_ns(), *suffixes))
        db.execute("UPDATE photos SET width=NULL,height=NULL,rotation=NULL,metadata_state='pending',metadata_error='' WHERE " + condition, suffixes)
        db.execute("INSERT INTO settings VALUES ('heif_metadata_version','1')")

    def _metadata_worker(self):
        while not self.stop.is_set():
            self.metadata_wake.clear()
            try:
                if self._location_batch():
                    continue
                with self.db() as db:
                    sources = db.execute("""SELECT s.id FROM sources s WHERE s.state!='offline'
                        AND EXISTS(SELECT 1 FROM visible_photos p WHERE p.source_id=s.id AND p.metadata_state='pending')
                        ORDER BY s.rowid""").fetchall()
                if not sources:
                    self.metadata_wake.wait(30)
                    continue
                for source in sources:
                    if self.stop.is_set():
                        return
                    self._metadata_batch(source["id"])
                    with self.db() as db:
                        if db.execute("SELECT 1 FROM photo_locations WHERE state='pending' LIMIT 1").fetchone():
                            break
            except Exception as error:
                print(f"Metadata indexing paused: {type(error).__name__}", flush=True)
                self.stop.wait(1)

    def _metadata_batch(self, source_id):
        try:
            source = self.source(source_id)
        except SourceError:
            return
        with self.db() as db:
            rows = db.execute("""SELECT * FROM visible_photos WHERE source_id=? AND metadata_state='pending'
                ORDER BY timeline_at DESC,id LIMIT 16""", (source_id,)).fetchall()
        results, last_save = [], time.monotonic()
        for row in rows:
            if self.stop.is_set():
                return
            values = fallback_metadata(row["path"], Path(source["root"]).name, row["mtime"])
            values.update(width=None, height=None, rotation=None, metadata_state="ready", metadata_error="")
            try:
                path = self.safe_path(row["path"], source_id)
                before = path.stat()
                if (before.st_size, before.st_mtime_ns) != (row["size"], row["mtime"]):
                    raise MetadataError("file_changed")
                values.update(read_metadata(path, self.ffprobe, self.stop))
                after = path.stat()
                if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
                    raise MetadataError("file_changed")
            except MetadataCancelled:
                return
            except SourceError:
                return
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                if not Path(source["root"]).is_dir():
                    self._update(source_id, state="offline", error="磁盘或目录暂不可用。", revision=time.time_ns())
                    break
                values = fallback_metadata(row["path"], Path(source["root"]).name, row["mtime"])
                values.update(width=None, height=None, rotation=None, metadata_state="error",
                              metadata_error=str(error) if isinstance(error, MetadataError) else "unreadable")
            results.append((row, values))
            if len(results) >= 4 or time.monotonic() - last_save >= .5:
                self._save_metadata(source_id, results)
                results.clear()
                last_save = time.monotonic()
            with self.db() as db:
                if db.execute("SELECT 1 FROM photo_locations WHERE state='pending' LIMIT 1").fetchone():
                    break
        self._save_metadata(source_id, results)

    def _save_metadata(self, source_id, results):
        if not results or self.stop.is_set():
            return
        with self.lock, self.db() as db:
            changed = 0
            for row, values in results:
                changed += db.execute("UPDATE photos SET " + ",".join(name + "=?" for name in values) +
                    " WHERE id=? AND size=? AND mtime=? AND metadata_state='pending'",
                    [*values.values(), row["id"], row["size"], row["mtime"]]).rowcount
            if changed:
                db.execute("UPDATE sources SET revision=? WHERE id=?", (time.time_ns(), source_id))

    def _separate(self, root):
        if root.is_relative_to(self.data) or self.data.is_relative_to(root):
            raise SourceError("照片目录不能包含 Luz 的索引或缓存目录，也不能位于其中。")

    def _directory(self, value):
        if not isinstance(value, str) or not value.strip() or len(value) > 4096 or "\0" in value:
            raise SourceError("请输入有效的照片目录。")
        path = Path(value.strip())
        if not path.is_absolute():
            raise SourceError("请选择或输入这台电脑上的完整目录路径。")
        for item in [path, *path.parents]:
            if linked(item):
                raise SourceError("暂不支持链接目录，请选择原始目录。")
        try:
            path = path.resolve(strict=True)
            if not path.is_dir():
                raise SourceError("所选位置不是目录。")
            with os.scandir(path) as entries:
                next(entries, None)
        except OSError as error:
            raise SourceError("目录不存在、磁盘离线或没有读取权限。") from error
        return path

    def _name(self, name):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80 or any(ord(c) < 32 for c in name):
            raise SourceError("显示名称需要 1–80 个字符。")
        return name.strip()

    def source(self, ident):
        with self.db() as db:
            row = db.execute("SELECT * FROM sources WHERE id=?", (ident,)).fetchone()
        if not row:
            raise SourceError("该照片来源已被移除。", 404)
        return dict(row)

    def sources(self):
        with self.db() as db:
            return [dict(row) for row in db.execute("""SELECT s.*,count(p.source_id) AS total,
                coalesce(sum(p.metadata_state='pending'),0) AS metadata_pending,
                coalesce(sum(p.metadata_state='ready'),0) AS metadata_ready,
                coalesce(sum(p.metadata_state='error'),0) AS metadata_failed,
                count(f.photo_id) AS favorite_total
                FROM sources s LEFT JOIN visible_photos p ON p.source_id=s.id LEFT JOIN favorites f ON f.photo_id=p.id GROUP BY s.id ORDER BY s.rowid""")]

    def add_source(self, path, name, recursive=True):
        root = self._directory(path)
        self._separate(root)
        name = self._name(name)
        if type(recursive) is not bool:
            raise SourceError("包含子文件夹必须为开启或关闭。")
        with self.lock, self.db() as db:
            for row in db.execute("SELECT id,name,root FROM sources"):
                existing = Path(row["root"])
                if root == existing or root.is_relative_to(existing) or existing.is_relative_to(root):
                    raise SourceError(f"该目录与“{row['name']}”重叠，请使用已有来源或选择其他目录。", 409, row["id"])
            ident = uuid.uuid4().hex
            db.execute("INSERT INTO sources(id,name,root,recursive,revision) VALUES (?,?,?,?,?)",
                       (ident, name, str(root), int(recursive), time.time_ns()))
        self.request_scan(ident)
        return self.source(ident)

    def rename_source(self, ident, name):
        name = self._name(name)
        with self.lock, self.db() as db:
            if not db.execute("UPDATE sources SET name=?,revision=? WHERE id=?", (name, time.time_ns(), ident)).rowcount:
                raise SourceError("该照片来源已被移除。", 404)
        return self.source(ident)

    def remove_source(self, ident):
        with self.lock, self.db() as db:
            if not db.execute("SELECT id FROM sources WHERE id=?", (ident,)).fetchone():
                raise SourceError("该照片来源已被移除。", 404)
            if db.execute("SELECT 1 FROM favorite_migration WHERE source_id=? AND state!='done' LIMIT 1",(ident,)).fetchone():
                raise SourceError('此来源还有未迁移的收藏，请先完成迁移；旧收藏备份已保留。',409)
            if ident in self.tasks:
                self.tasks[ident][1].set()
            db.execute("DELETE FROM sources WHERE id=?", (ident,))
            legacy = db.execute("SELECT value FROM settings WHERE key='legacy_source'").fetchone()
            if legacy and legacy[0] == ident:
                db.execute("DELETE FROM settings WHERE key='legacy_source'")
        self.prune_cache()
        return {"removed": ident}

    def request_scan(self, ident):
        with self.lock:
            self.source(ident)
            previous = self.tasks.get(ident)
            if previous and previous[0].is_alive():
                return self.source(ident)
            cancel = threading.Event()
            thread = threading.Thread(target=self._scan_worker, args=(ident, cancel), daemon=True)
            self._update(ident, state="queued", error="")
            self.tasks[ident] = (thread, cancel)
            thread.start()
        return self.source(ident)

    def _update(self, ident, **values):
        with self.db() as db:
            db.execute("UPDATE sources SET " + ",".join(f"{key}=?" for key in values) + " WHERE id=?",
                       [*values.values(), ident])

    def _scan_worker(self, ident, cancel):
        while not self.stop.is_set() and not cancel.is_set():
            if self.scan_slots.acquire(timeout=0.2):
                break
        else:
            return
        try:
            self._scan_source(ident, cancel)
        except SourceError:
            pass
        except Exception as error:
            self._update(ident, state="error", error="扫描未完成，请检查目录后重试。", errors=1, revision=time.time_ns())
            print(f"Index failed: {type(error).__name__}", flush=True)
        finally:
            self.scan_slots.release()

    def _scan_source(self, ident, cancel):
        source = self.source(ident)
        try:
            root = self._directory(source["root"])
        except SourceError:
            self._update(ident, state="offline", error="目录不可用，请检查磁盘连接和读取权限。", revision=time.time_ns())
            return
        self.portable.migrate_source(ident)
        self._update(ident, state="scanning", scanned=0, errors=0, error="")
        generation = str(time.time_ns())
        stack, batch, folders, sidecars = [root], [], [], []
        scanned, errors = 0, 0
        last_save = time.monotonic()

        def save():
            nonlocal last_save
            with self.lock, self.db() as db:
                if cancel.is_set() or self.stop.is_set() or not db.execute("SELECT id FROM sources WHERE id=?", (ident,)).fetchone():
                    return False
                reset = "photos.size!=excluded.size OR photos.mtime!=excluded.mtime"
                updates = ["size=excluded.size", "mtime=excluded.mtime", "generation=excluded.generation"]
                for name in ("timeline_at", "photo_date", "date_source", "date_precision"):
                    updates.append(f"{name}=CASE WHEN {reset} THEN excluded.{name} ELSE photos.{name} END")
                for name in ("captured_at", "width", "height", "rotation"):
                    updates.append(f"{name}=CASE WHEN {reset} THEN NULL ELSE photos.{name} END")
                updates.append(f"metadata_state=CASE WHEN {reset} OR photos.metadata_state='error' THEN 'pending' ELSE photos.metadata_state END")
                updates.append(f"metadata_error=CASE WHEN {reset} OR photos.metadata_state='error' THEN '' ELSE photos.metadata_error END")
                db.executemany("""INSERT INTO photos(id,source_id,path,folder,name,size,mtime,generation,
                    timeline_at,photo_date,date_source,date_precision) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(source_id,path) DO UPDATE SET """ + ",".join(updates), batch)
                db.executemany("INSERT OR REPLACE INTO folders VALUES (?,?,?,?,?)", folders)
                db.executemany("INSERT OR REPLACE INTO photo_sidecars VALUES (?,?,?,?)", sidecars)
                db.execute("UPDATE sources SET scanned=?,errors=?,revision=? WHERE id=?", (scanned, errors, time.time_ns(), ident))
            batch.clear()
            folders.clear()
            sidecars.clear()
            last_save = time.monotonic()
            self.metadata_wake.set()
            return True

        while stack and not cancel.is_set() and not self.stop.is_set():
            folder = stack.pop()
            try:
                if linked(folder):
                    errors += 1
                    continue
                with os.scandir(folder) as entries:
                    for entry in entries:
                        if cancel.is_set() or self.stop.is_set():
                            return
                        path = Path(entry.path)
                        if entry.name == '.album':
                            continue
                        if entry.is_symlink() or linked(path):
                            continue
                        if entry.is_dir(follow_symlinks=False) and source["recursive"]:
                            rel = path.relative_to(root).as_posix()
                            folders.append((ident, rel, rel.rpartition("/")[0], entry.name, generation))
                            stack.append(path)
                        elif entry.is_file(follow_symlinks=False) and path.suffix.lower() in EXTENSIONS:
                            stat = entry.stat(follow_symlinks=False)
                            rel = path.relative_to(root).as_posix()
                            photo_id = hashlib.sha256(f"{ident}:{rel}".encode()).hexdigest()[:32]
                            dates = fallback_metadata(rel, root.name, stat.st_mtime_ns)
                            batch.append((photo_id, ident, rel, rel.rpartition("/")[0], entry.name, stat.st_size, stat.st_mtime_ns, generation,
                                          dates["timeline_at"], dates["photo_date"], dates["date_source"], dates["date_precision"]))
                            scanned += 1
                        elif entry.is_file(follow_symlinks=False) and path.suffix.lower() == '.aae':
                            rel = path.relative_to(root).as_posix()
                            sidecars.append((ident, rel.rpartition('/')[0], path.stem.casefold(), generation))
                        if len(batch) >= 200 or len(folders) >= 200 or len(sidecars) >= 200 or (batch and scanned == 1) or ((batch or folders or sidecars) and time.monotonic() - last_save >= .25):
                            if not save():
                                return
                if not save():
                    return
                relative_folder = folder.relative_to(root).as_posix() if folder != root else ''
                self._sync_album_folder(ident, relative_folder)
                with self.lock, self.db() as db:
                    self._reconcile_edits(db, ident, relative_folder)
                self.portable.sync_folder(ident, relative_folder, maintain=True)
            except OSError:
                errors += 1
        if not save() or cancel.is_set() or self.stop.is_set():
            return
        try:
            self._directory(str(root))
        except SourceError:
            self._update(ident, state="offline", error="扫描期间目录断开，已保留原有索引。", revision=time.time_ns())
            return
        with self.lock, self.db() as db:
            if cancel.is_set() or self.stop.is_set():
                return
            if not errors:
                db.execute("DELETE FROM photos WHERE source_id=? AND generation!=? AND id NOT IN (SELECT photo_id FROM favorite_migration WHERE state!='done')", (ident, generation))
                db.execute("DELETE FROM folders WHERE source_id=? AND generation!=?", (ident, generation))
                db.execute("DELETE FROM photo_sidecars WHERE source_id=? AND generation!=?", (ident, generation))
                for table in ('album_manifests', 'album_assets', 'asset_files', 'portable_favorites', 'favorite_sync'):
                    db.execute(f"DELETE FROM {table} WHERE source_id=? AND folder!='' AND NOT EXISTS(SELECT 1 FROM folders f WHERE f.source_id={table}.source_id AND f.path={table}.folder)", (ident,))
            self._reconcile_edits(db, ident)
            db.execute("""UPDATE sources SET state=?,last_scan=?,errors=?,error=?,revision=? WHERE id=?""",
                       ("error" if errors else "ready", int(time.time()), errors,
                        "部分目录无法读取，已保留未确认的照片记录。" if errors else "", time.time_ns(), ident))

    def scan(self, source_id=None):
        ids = [source_id] if source_id else [source["id"] for source in self.sources()]
        for ident in ids:
            self.request_scan(ident)
        for ident in ids:
            task = self.tasks.get(ident)
            if task:
                task[0].join()

    def background_scan(self):
        while not self.stop.is_set():
            for source in self.sources():
                try:
                    self.request_scan(source["id"])
                except SourceError:
                    pass
            self.prune_cache()
            self.stop.wait(1800)

    def close(self):
        self.stop.set()
        self.metadata_wake.set()
        with self.lock:
            tasks = list(self.tasks.values())
            for _, cancel in tasks:
                cancel.set()
        for thread, _ in tasks:
            thread.join(timeout=5)
        self.metadata_thread.join(timeout=10)

    def status(self, source_id=""):
        sources = self.sources()
        selected = [s for s in sources if not source_id or s["id"] == source_id]
        if source_id and not selected:
            raise SourceError("该照片来源已被移除。", 404)
        with self.db() as db:
            favorites_revision = self._favorites_revision(db)
            migration = migration_status(db)
            migration['error'] = getattr(getattr(self, 'portable', None), 'export_error', '')
        return {"favorite_migration": migration, "favorites_revision": favorites_revision, "favorite_total": sum(s["favorite_total"] for s in selected),
                "sources": sources, "host": self.host, "total": sum(s["total"] for s in selected),
                "all_total": sum(s["total"] for s in sources), "scanning": any(s["state"] in ("queued", "scanning") for s in selected),
                "metadata": {"pending": sum(s["metadata_pending"] for s in selected),
                             "ready": sum(s["metadata_ready"] for s in selected),
                             "failed": sum(s["metadata_failed"] for s in selected)},
                "indexing": any(s["metadata_pending"] and s["state"] != "offline" for s in selected),
                "read_only": True, "revision": ":".join(f"{s['id']}:{s['revision']}" for s in selected)}

    def _sync_album_folder(self, source_id, folder, bump_revision=True):
        source = self.source(source_id)
        store = AlbumStore(source['root'])
        error, assets = '', None
        with self.db() as db:
            old = db.execute('SELECT * FROM album_manifests WHERE source_id=? AND folder=?', (source_id, folder)).fetchone()
        payload, revision = (old['payload'], old['revision']) if old else (None, 'missing')
        try:
            data, revision = store.album(folder)
            payload = json.dumps(data, ensure_ascii=False) if data else None
            assets = {data['asset_id']: (etag, json.dumps(data, ensure_ascii=False)) for data, etag in store.assets(folder)}
        except (AlbumDataError, OSError) as failure:
            error = str(failure) if isinstance(failure, AlbumDataError) else '元数据暂不可读，请检查目录和权限。'
        with self.lock, self.db() as db:
            if not db.execute('SELECT 1 FROM sources WHERE id=?', (source_id,)).fetchone():
                return
            changed = False
            current = db.execute('SELECT revision,payload,error FROM album_manifests WHERE source_id=? AND folder=?', (source_id, folder)).fetchone()
            desired = (revision, payload, error)
            if payload is None and not error:
                changed = bool(db.execute('DELETE FROM album_manifests WHERE source_id=? AND folder=?', (source_id, folder)).rowcount)
            elif not current or tuple(current) != desired:
                db.execute('INSERT OR REPLACE INTO album_manifests VALUES (?,?,?,?,?)', (source_id, folder, *desired))
                changed = True
            if assets is not None:
                current_assets = {row['asset_id']: (row['revision'], row['payload']) for row in db.execute('SELECT * FROM album_assets WHERE source_id=? AND folder=?', (source_id, folder))}
                if assets != current_assets:
                    db.execute('DELETE FROM album_assets WHERE source_id=? AND folder=?', (source_id, folder))
                    db.executemany('INSERT INTO album_assets VALUES (?,?,?,?,?)', [(source_id, folder, ident, *values) for ident, values in assets.items()])
                    changed = True
            if changed and bump_revision:
                db.execute('UPDATE sources SET revision=? WHERE id=?', (time.time_ns(), source_id))

    def _album_store(self, source_id, folder):
        if not isinstance(source_id, str) or not re.fullmatch(r'[0-9a-f]{32}', source_id):
            raise SourceError('照片来源无效。')
        source = self.source(source_id)
        store = AlbumStore(source['root'])
        store.directory(folder)
        if folder:
            with self.db() as db:
                if not db.execute('SELECT 1 FROM folders WHERE source_id=? AND path=?', (source_id, folder)).fetchone():
                    raise SourceError('这个相册尚未收录，请先刷新来源。', 404)
        return store

    def album_metadata(self, source_id, folder):
        try:
            self._album_store(source_id, folder)
            self._sync_album_folder(source_id, folder)
            with self.db() as db:
                row = db.execute('SELECT * FROM album_manifests WHERE source_id=? AND folder=?', (source_id, folder)).fetchone()
                data = json.loads(row['payload']) if row and row['payload'] else {}
            self.portable.sync_folder(source_id,folder)
            hint = (data.get('cover') or {}).get('path_hint')
            if hint:
                target = '/'.join(part for part in [folder, hint.rpartition('/')[0]] if part)
                if target != folder:
                    self._sync_album_folder(source_id, target)
                    self.portable.sync_folder(source_id, target)
            with self.db() as db:
                assets = {}
                for asset in db.execute('SELECT * FROM album_assets WHERE source_id=? AND asset_id=?', (source_id, (data.get('cover') or {}).get('asset_id', ''))):
                    assets.setdefault((source_id, asset['asset_id']), []).append((asset['folder'], json.loads(asset['payload'])))
                resolved = resolve_cover(db, source_id, folder, data.get('cover'), assets)
            return {'source_id': source_id, 'path': folder, 'revision': row['revision'] if row else 'missing',
                'album_id': data.get('album_id'), 'title': data.get('title', ''), 'description': data.get('description', ''),
                'cover': data.get('cover'), 'cover_photo_id': resolved['id'] if resolved else None,
                'cover_missing': bool(data.get('cover') and not resolved), 'metadata_error': row['error'] if row else ''}
        except AlbumDataError as error:
            raise SourceError(str(error), error.status) from error

    def save_album_metadata(self, source_id, folder, revision, changes):
        try:
            with self.lock:
                return self._save_album_metadata(source_id, folder, revision, changes)
        except AlbumDataError as error:
            raise SourceError(str(error), error.status) from error

    def _save_album_metadata(self, source_id, folder, revision, changes):
        if not isinstance(revision, str) or not revision or not isinstance(changes, dict) or set(changes) - {'title', 'description', 'cover_photo_id'}:
            raise SourceError('请提供有效的相册修改和版本。')
        for key, limit in [('title', 120), ('description', 4000)]:
            if key in changes and (not isinstance(changes[key], str) or len(changes[key]) > limit or any(ord(c) < 32 and c not in '\n\t\r' for c in changes[key])):
                raise SourceError('相册名称最多120字，说明最多4000字。')
        store = self._album_store(source_id, folder)
        selection = changes.get('cover_photo_id')
        selected, image_folder = None, folder
        if selection is not None:
            if not isinstance(selection, str) or not re.fullmatch(r'[0-9a-f]{32}', selection):
                raise SourceError('封面照片无效。')
            selected = self.photo_row(selection)
            if selected['source_id'] != source_id or (folder and selected['folder'] != folder and not selected['folder'].startswith(folder + '/')):
                raise SourceError('封面必须来自当前相册或其子相册。', 403)
            image_folder = selected['folder']
        with store.locks([folder, image_folder]):
            data, current = store.album(folder)
            if current != revision:
                raise SourceError('相册数据已被修改，请重新加载后再保存。', 409)
            data = data or {'schema_version': 1, 'album_id': str(uuid.uuid4())}
            for key in ('title', 'description'):
                if key in changes:
                    value = changes[key].strip()
                    if value:
                        data[key] = value
                    else:
                        data.pop(key, None)
            if 'cover_photo_id' in changes:
                if selected is None:
                    data.pop('cover', None)
                else:
                    asset, _ = self.portable.ensure_asset(store,image_folder,selection)
                    hint = PurePosixPath(selected['path']).relative_to(PurePosixPath(folder or '.')).as_posix()
                    data['cover'] = {'asset_id': asset['asset_id'], 'path_hint': hint, 'variant': 'preferred'}
            store.write(folder, 'album.json', data, revision)
        try:
            self._sync_album_folder(source_id, image_folder)
            return self.album_metadata(source_id, folder)
        except Exception as error:
            raise SourceError('相册信息已保存到目录，但索引刷新失败。请重新加载相册，不必重复保存。', 503) from error

    def album_view(self, source_id="", parent=None, mode="events", query="", offset=0, revision=""):
        if mode not in ("events", "years"):
            raise SourceError("相册展示方式无效。")
        if parent is not None and not source_id:
            raise SourceError("请先选择照片来源。")
        with self.album_lock:
            with self.db() as db:
                db.execute("BEGIN")
                current = self._revision(db, "")
                if not self.album_snapshot or self.album_snapshot.revision != current:
                    self.album_snapshot = AlbumCatalog(db, current)
            catalog = self.album_snapshot
        if source_id and source_id not in catalog.sources:
            raise SourceError("该照片来源已被移除。", 404)
        if parent is not None and (source_id, parent) not in catalog.nodes:
            raise SourceError("这个相册已移除或尚未被发现。", 404)
        if revision and revision != catalog.revision:
            raise SourceError("相册索引已更新，请刷新相册列表。", 409)
        return catalog.listing(source_id, parent, mode, query, offset)

    def _photo_filter(self, album, query, source_id, year="", month="", direct=False, favorites=False):
        where, args = [], []
        if source_id:
            self.source(source_id)
            where.append("p.source_id=?")
            args.append(source_id)
        if album or direct:
            if not source_id:
                raise SourceError("请先选择照片来源。")
            if direct:
                where.append("p.folder=?")
                args.append(album)
            else:
                where.append("(p.folder=? OR substr(p.folder,1,?)=?)")
                args.extend((album, len(album) + 1, album + "/"))
        if favorites:
            where.append("p.id IN (SELECT photo_id FROM favorites)")
        if query:
            where.append("(p.path LIKE ? ESCAPE '\\' OR EXISTS(SELECT 1 FROM photo_edits e JOIN photos original ON original.id=e.original_id WHERE e.edited_id=p.id AND original.path LIKE ? ESCAPE '\\'))")
            term = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            args.extend((term, term))
        if year or month:
            if not re.fullmatch(r"\d{4}", str(year)) or not 1 <= int(year) <= 9999:
                raise SourceError("年份需要是有效的四位数年份。")
            if month and (not re.fullmatch(r"\d{1,2}", str(month)) or not 1 <= int(month) <= 12):
                raise SourceError("月份需要介于 1 和 12 之间。")
            first = int(month) if month else 1
            last = first + 1 if month else 13
            where.append("p.timeline_at>=? AND p.timeline_at<?")
            args.extend((f"{int(year):04d}-{first:02d}-01", f"{int(year):04d}-{last:02d}-01"))
        return " WHERE " + " AND ".join(where) if where else "", args

    def _revision(self, db, source_id, favorites=False):
        rows = db.execute("SELECT id,revision FROM sources WHERE (?='' OR id=?) ORDER BY rowid", (source_id, source_id))
        return ":".join(f"{row['id']}:{row['revision']}" for row in rows) + (":favorites:" + self._favorites_revision(db) if favorites else "")

    def photos(self, album, query, offset, order, source_id="", year="", month="", revision="", anchor="", direct=False, favorites=False):
        clause, args = self._photo_filter(album, query, source_id, year, month, direct, favorites)
        sorting = {"name": "p.path COLLATE NOCASE,p.id", "newest": "p.mtime DESC,p.path,p.id",
                   "oldest": "p.mtime,p.path,p.id", "timeline": "p.timeline_at DESC,p.id DESC",
                   "timeline_oldest": "p.timeline_at,p.id"}.get(order, "p.path COLLATE NOCASE,p.id")
        with self.db() as db:
            db.execute("BEGIN")
            current_revision = self._revision(db, source_id, favorites)
            if revision and revision != current_revision:
                raise SourceError("照片索引已更新，请重新加载当前月份。", 409)
            anchor_offset = None
            if anchor:
                if order != "timeline" or not re.fullmatch(r"[0-9a-f]{32}", anchor):
                    raise SourceError("照片定位参数无效。")
                conjunction = " AND " if clause else " WHERE "
                pair = db.execute("SELECT edited_id FROM photo_edits WHERE original_id=?", (anchor,)).fetchone()
                if pair:
                    anchor = pair[0]
                target = db.execute("SELECT p.timeline_at,p.id FROM visible_photos p" + clause + conjunction + "p.id=?", [*args, anchor]).fetchone()
                if target:
                    anchor_offset = db.execute("SELECT count(*) FROM visible_photos p" + clause + conjunction +
                        "(p.timeline_at,p.id)>(?,?)", [*args, target["timeline_at"], target["id"]]).fetchone()[0]
                    offset = anchor_offset // 60 * 60
            total = db.execute("SELECT count(*) FROM visible_photos p" + clause, args).fetchone()[0]
            previous_date = None
            if offset:
                previous = db.execute("SELECT p.photo_date FROM visible_photos p" + clause + " ORDER BY " + sorting +
                    " LIMIT 1 OFFSET ?", [*args, offset - 1]).fetchone()
                previous_date = previous[0] if previous else None
            rows = db.execute("""SELECT p.id,p.name,p.folder,p.size,p.mtime,p.source_id,s.name AS source_name,s.state AS source_state,
                p.timeline_at,p.photo_date,p.date_source,p.date_precision,p.captured_at,p.width,p.height,p.rotation,
                e.original_id,o.name AS original_name,p.metadata_state,p.metadata_error,EXISTS(SELECT 1 FROM favorites f WHERE f.photo_id=p.id) AS favorite
                FROM visible_photos p JOIN sources s ON s.id=p.source_id LEFT JOIN photo_edits e ON e.edited_id=p.id LEFT JOIN photos o ON o.id=e.original_id""" + clause + " ORDER BY " + sorting + " LIMIT 60 OFFSET ?",
                              [*args, offset]).fetchall()
            sidecars = set()
            for source, folder in {(row['source_id'], row['folder']) for row in rows}:
                sidecars.update((source, folder, row[0]) for row in db.execute("SELECT stem FROM photo_sidecars WHERE source_id=? AND folder=?", (source, folder)))
        items = []
        for row in rows:
            item = dict(row)
            item["has_aae"] = any((row['source_id'], row['folder'], PurePosixPath(name).stem.casefold()) in sidecars for name in (row['name'], row['original_name']) if name)
            item["favorite"] = bool(row["favorite"])
            item["aspect_ratio"] = row["width"] / row["height"] if row["width"] and row["height"] else None
            items.append(item)
        return {"items": items, "total": total, "offset": offset, "revision": current_revision,
                "previous_date": previous_date, "anchor_offset": anchor_offset,
                "next": offset + len(rows) if offset + len(rows) < total else None}

    def timeline(self, album="", query="", source_id="", year="", direct=False, favorites=False):
        clause, args = self._photo_filter(album, query, source_id, year, direct=direct, favorites=favorites)
        with self.db() as db:
            db.execute("BEGIN")
            revision = self._revision(db, source_id, favorites)
            rows = db.execute("""SELECT substr(p.photo_date,1,7) AS month,count(*) AS count,
                min(p.photo_date) AS first_date,max(p.photo_date) AS last_date,
                sum(p.metadata_state='pending') AS pending,sum(p.metadata_state='error') AS failed
                FROM visible_photos p""" + clause + " GROUP BY month ORDER BY month DESC", args).fetchall()
            scanning = bool(db.execute("""SELECT 1 FROM sources WHERE state IN ('queued','scanning')
                AND (?='' OR id=?) LIMIT 1""", (source_id, source_id)).fetchone())
        items = [dict(row) for row in rows]
        pending = sum(row["pending"] for row in items)
        return {"items": items, "total": sum(row["count"] for row in items), "pending": pending,
                "failed": sum(row["failed"] for row in items), "partial": scanning or pending > 0, "revision": revision}

    def _favorites_revision(self, db):
        return db.execute("SELECT value FROM settings WHERE key='favorites_revision'").fetchone()[0]

    def favorite(self, ident, value=None, revision=None):
        if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
            raise SourceError("照片不存在。", 404)
        if value is not None and type(value) is not bool:
            raise SourceError("收藏状态必须是布尔值。")
        try:
            if value is not None:
                self.portable.set(ident,value,revision)
            photo, asset_id, record, warning = self.portable.details(ident)
        except AlbumDataError as error:
            raise SourceError(str(error),error.status) from error
        except FileNotFoundError as error:
            raise SourceError('照片记录或文件暂不可用。',404) from error
        with self.db() as db:
            saved = bool(db.execute("SELECT 1 FROM favorites WHERE photo_id=?", (ident,)).fetchone())
            total = db.execute("SELECT count(*) FROM favorites f JOIN visible_photos p ON p.id=f.photo_id").fetchone()[0]
            source_total = db.execute("SELECT count(*) FROM favorites f JOIN visible_photos p ON p.id=f.photo_id WHERE p.source_id=?", (photo['source_id'],)).fetchone()[0]
            return {"id": ident, "favorite": saved, "source_id": photo['source_id'], "source_favorite_total": source_total,
                    "favorite_total": total, "favorites_revision": self._favorites_revision(db),
                    "asset_id":asset_id,"revision":record['revision'] if record else 'missing',"warning":warning}

    def photo_metadata(self, ident, revision=None, changes=None):
        try:
            with self.lock:
                row, path = self.photo(ident)
                source = self.source(row['source_id'])
                store = XmpStore(source['root'], row['folder'], path.name)
                if changes is not None:
                    result = store.write(revision, changes, lambda: self.portable.ensure_asset(store.store, row['folder'], ident))
                else:
                    result = store.read()
                return {'photo_id': ident, **result}
        except AlbumDataError as error:
            raise SourceError(str(error), error.status) from error

    def retry_favorite_migration(self):
        self.portable.export_legacy()
        for source in self.sources():
            self.request_scan(source['id'])
        with self.db() as db:
            return migration_status(db)

    def safe_path(self, relative, source_id):
        source = self.source(source_id)
        parts = relative.split("/")
        if not relative or any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts):
            raise ValueError("Invalid photo path")
        root = Path(source["root"])
        for item in [root, *root.parents]:
            if linked(item):
                raise PermissionError("Linked root")
        current = root
        for part in parts:
            current /= part
            if linked(current):
                raise PermissionError("Linked file")
        real = current.resolve(strict=True)
        if not real.is_relative_to(root) or not real.is_file():
            raise PermissionError("Outside photo source")
        return real

    def photo_location(self, ident, retry=False):
        row, path = self.photo(ident)
        stat = path.stat()
        with self.lock, self.db() as db:
            cached = db.execute('SELECT * FROM photo_locations WHERE photo_id=?', (ident,)).fetchone()
            if not cached or (cached['size'], cached['mtime']) != (stat.st_size, stat.st_mtime_ns) or retry and cached['state'] == 'error':
                db.execute("INSERT OR REPLACE INTO photo_locations VALUES (?,?,?,'pending',NULL,NULL,'')", (ident, stat.st_size, stat.st_mtime_ns))
                cached = db.execute('SELECT * FROM photo_locations WHERE photo_id=?', (ident,)).fetchone()
        if cached['state'] == 'pending':
            self.metadata_wake.set()
        return {key: cached[key] for key in ('state', 'latitude', 'longitude', 'error')}

    def _location_batch(self):
        with self.db() as db:
            row = db.execute("SELECT * FROM photo_locations WHERE state='pending' ORDER BY rowid LIMIT 1").fetchone()
        if not row:
            return False
        state, latitude, longitude, error = 'empty', None, None, ''
        try:
            _, path = self.photo(row['photo_id'])
            before = path.stat()
            if (before.st_size, before.st_mtime_ns) != (row['size'], row['mtime']):
                raise MetadataError('file_changed')
            location = read_location(path, self.exiftool, self.stop)
            after = path.stat()
            if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
                raise MetadataError('file_changed')
            if location:
                state, latitude, longitude = 'ready', location['latitude'], location['longitude']
        except MetadataCancelled:
            return True
        except (OSError, ValueError, subprocess.SubprocessError) as failure:
            state, error = 'error', str(failure) if isinstance(failure, MetadataError) else 'unreadable'
        with self.lock, self.db() as db:
            db.execute("""UPDATE photo_locations SET state=?,latitude=?,longitude=?,error=?
                WHERE photo_id=? AND size=? AND mtime=? AND state='pending'""",
                (state, latitude, longitude, error, row['photo_id'], row['size'], row['mtime']))
        return True

    def photo_row(self, ident):
        if not re.fullmatch(r"[0-9a-f]{32}", ident):
            raise FileNotFoundError()
        with self.db() as db:
            row = db.execute("SELECT * FROM photos WHERE id=?", (ident,)).fetchone()
        if not row:
            raise FileNotFoundError()
        return row

    def photo(self, ident):
        row = self.photo_row(ident)
        try:
            return row, self.safe_path(row["path"], row["source_id"])
        except OSError as error:
            source = self.source(row["source_id"])
            if source["state"] != "offline" and not Path(source["root"]).is_dir():
                self._update(row["source_id"], state="offline", error="磁盘或目录暂不可用。", revision=time.time_ns())
            raise SourceError("原图暂不可用，请检查来源目录或磁盘连接。", 503) from error

    def _cache_key(self, row, size, stat=None):
        version = "heif-v2" if Path(row["name"]).suffix.lower() in HEIF_EXTENSIONS else "v1"
        return hashlib.sha256(f"{row['id']}:{stat.st_size if stat else row['size']}:{stat.st_mtime_ns if stat else row['mtime']}:{size}:{version}".encode()).hexdigest()

    def preview(self, ident, large, original=False):
        row = self.photo_row(ident)
        size = "full" if original else 1920 if large else 480
        indexed_key = self._cache_key(row, size)
        try:
            _, source = self.photo(ident)
            source_stat = source.stat()
            key = self._cache_key(row, size, source_stat)
        except (SourceError, OSError):
            key, source, source_stat = indexed_key, None, None
        target = self.cache / row["source_id"] / (key + ".jpg")
        with self.image_locks[int(key[:4], 16) % len(self.image_locks)]:
            with self.lock:
                self.source(row["source_id"])
                legacy = self.cache / (key + ".jpg")
                hit = target if target.is_file() else legacy if legacy.is_file() else None
                if hit:
                    stamp = hit.stat()
                    os.utime(hit, ns=(time.time_ns(), stamp.st_mtime_ns))
                    return hit
            if source is None:
                raise SourceError("来源目录暂不可用，且没有这张照片的缓存预览。", 503)
            if not self.thumb_slots.acquire(timeout=25):
                raise TimeoutError("Preview service busy")
            target.parent.mkdir(exist_ok=True)
            temporary = target.with_suffix(".tmp.jpg")
            try:
                scaling = [] if original else ["-vf", f"scale={size}:{size}:force_original_aspect_ratio=decrease"]
                if not original and source.suffix.lower() in HEIF_EXTENSIONS:
                    dimensions = read_metadata(source, self.ffprobe, self.stop)
                    width, height = dimensions["width"], dimensions["height"]
                    ratio = min(1, size / max(width, height))
                    scaling = ["-s", f"{max(1, round(width * ratio))}x{max(1, round(height * ratio))}"]
                command = [str(self.ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1",
                           "-filter_complex_threads", "1", "-i", str(source), *scaling, "-frames:v", "1", "-q:v", "2" if original else "4",
                           "-threads", "1", "-update", "1", "-y", str(temporary)]
                result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=45,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if result.returncode or not temporary.is_file():
                    raise ValueError("Unsupported preview")
                if source.stat().st_mtime_ns != source_stat.st_mtime_ns:
                    raise ValueError("Photo changed during preview")
                with self.lock:
                    self.source(row["source_id"])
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
        with self.lock, self.cache_lock:
            with self.db() as db:
                ids = {row[0] for row in db.execute("SELECT id FROM sources")}
                legacy = db.execute("SELECT value FROM settings WHERE key='legacy_source'").fetchone()
            files = []
            for path in self.cache.glob("**/*.jpg"):
                if linked(path) or not re.fullmatch(r"[0-9a-f]{64}(?:\.tmp)?\.jpg", path.name):
                    continue
                try:
                    stale = (path.parent == self.cache and not legacy) or (path.parent != self.cache and path.parent.name not in ids)
                    if stale:
                        path.unlink()
                    elif not path.name.endswith(".tmp.jpg"):
                        stamp = path.stat()
                        files.append((stamp.st_atime_ns, stamp.st_size, path))
                except OSError:
                    pass
            used = sum(item[1] for item in files)
            limit = int(self.cache_bytes * .9) if used > self.cache_bytes else self.cache_bytes
            for _, size, path in sorted(files):
                if used <= limit:
                    break
                try:
                    path.unlink()
                    used -= size
                except OSError:
                    pass
            self.cached_bytes = used
            for directory in self.cache.iterdir():
                if directory.is_dir() and re.fullmatch(r"[0-9a-f]{32}", directory.name):
                    try:
                        directory.rmdir()
                    except OSError:
                        pass

    def directories(self, path="", offset=0):
        if not path:
            drives = os.listdrives() if os.name == "nt" else ["/"]
            return {"host": self.host, "path": "", "parent": None, "items": [{"name": p, "path": p} for p in drives], "next": None}
        root = self._directory(path)
        items = []
        inaccessible = 0
        with os.scandir(root) as entries:
            for entry in entries:
                try:
                    candidate = Path(entry.path)
                    if entry.is_dir(follow_symlinks=False) and not linked(candidate) and not candidate.is_relative_to(self.data):
                        items.append({"name": entry.name, "path": str(candidate)})
                except OSError:
                    inaccessible += 1
        items.sort(key=lambda item: item["name"].casefold())
        return {"host": self.host, "path": str(root), "parent": str(root.parent) if root.parent != root else "",
                "items": items[offset:offset + 100], "next": offset + 100 if offset + 100 < len(items) else None,
                "inaccessible": inaccessible}
