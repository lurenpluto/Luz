from __future__ import annotations

import contextlib
import hashlib
import os
import platform
import re
import sqlite3
import subprocess
import threading
import time
import uuid
from pathlib import Path


EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tiff", ".tif", ".heic", ".heif", ".avif"}


def linked(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


class SourceError(ValueError):
    def __init__(self, message, status=400, source_id=None):
        super().__init__(message)
        self.status = status
        self.source_id = source_id


class Library:
    def __init__(self, root, data, ffmpeg, cache_bytes=2 * 1024**3):
        self.data = Path(data).resolve()
        if root:
            self._separate(Path(root).resolve())
        self.data.mkdir(parents=True, exist_ok=True)
        self.cache = self.data / "previews"
        self.cache.mkdir(exist_ok=True)
        self.ffmpeg = Path(ffmpeg).resolve(strict=True)
        self.cache_bytes = cache_bytes
        self.lock = threading.RLock()
        self.cache_lock = threading.RLock()
        self.thumb_slots = threading.BoundedSemaphore(2)
        self.scan_slots = threading.BoundedSemaphore(2)
        self.image_locks = [threading.Lock() for _ in range(64)]
        self.stop = threading.Event()
        self.tasks = {}
        self.host = platform.node() or "运行 Luz 的电脑"
        self._initialize(root)
        self.prune_cache()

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
            db.execute("INSERT OR REPLACE INTO settings VALUES ('schema_version','2')")
            db.execute("DELETE FROM settings WHERE key='root'")
            db.execute("UPDATE sources SET state='queued' WHERE state='scanning'")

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
            return [dict(row) for row in db.execute("""SELECT s.*,count(p.id) AS total
                FROM sources s LEFT JOIN photos p ON p.source_id=s.id GROUP BY s.id ORDER BY s.rowid""")]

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
        self._update(ident, state="scanning", scanned=0, errors=0, error="")
        generation = str(time.time_ns())
        stack, batch, folders = [root], [], []
        scanned, errors = 0, 0

        def save():
            with self.lock, self.db() as db:
                if cancel.is_set() or self.stop.is_set() or not db.execute("SELECT id FROM sources WHERE id=?", (ident,)).fetchone():
                    return False
                db.executemany("""INSERT INTO photos VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT(source_id,path) DO UPDATE SET size=excluded.size,mtime=excluded.mtime,generation=excluded.generation""", batch)
                db.executemany("INSERT OR REPLACE INTO folders VALUES (?,?,?,?,?)", folders)
                db.execute("UPDATE sources SET scanned=?,errors=?,revision=? WHERE id=?", (scanned, errors, time.time_ns(), ident))
            batch.clear()
            folders.clear()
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
                            batch.append((photo_id, ident, rel, rel.rpartition("/")[0], entry.name, stat.st_size, stat.st_mtime_ns, generation))
                            scanned += 1
                        if len(batch) >= 200 or len(folders) >= 200:
                            if not save():
                                return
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
                db.execute("DELETE FROM photos WHERE source_id=? AND generation!=?", (ident, generation))
                db.execute("DELETE FROM folders WHERE source_id=? AND generation!=?", (ident, generation))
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
        with self.lock:
            tasks = list(self.tasks.values())
            for _, cancel in tasks:
                cancel.set()
        for thread, _ in tasks:
            thread.join(timeout=5)

    def status(self, source_id=""):
        sources = self.sources()
        selected = [s for s in sources if not source_id or s["id"] == source_id]
        if source_id and not selected:
            raise SourceError("该照片来源已被移除。", 404)
        return {"sources": sources, "host": self.host, "total": sum(s["total"] for s in selected),
                "all_total": sum(s["total"] for s in sources), "scanning": any(s["state"] in ("queued", "scanning") for s in selected),
                "read_only": True, "revision": ":".join(f"{s['id']}:{s['revision']}" for s in selected)}

    def albums(self, parent, source_id=""):
        if source_id:
            self.source(source_id)
        if parent and not source_id:
            raise SourceError("请先选择照片来源。")
        with self.db() as db:
            return [dict(row) for row in db.execute("""SELECT f.path,f.name,f.source_id,s.name AS source_name
                FROM folders f JOIN sources s ON s.id=f.source_id
                WHERE parent=? AND (?='' OR source_id=?) ORDER BY s.rowid,f.name COLLATE NOCASE LIMIT 2000""",
                                                   (parent, source_id, source_id))]

    def photos(self, album, query, offset, order, source_id=""):
        where, args = [], []
        if source_id:
            self.source(source_id)
            where.append("p.source_id=?")
            args.append(source_id)
        if album:
            if not source_id:
                raise SourceError("请先选择照片来源。")
            where.append("(p.folder=? OR substr(p.folder,1,?)=?)")
            args.extend((album, len(album) + 1, album + "/"))
        if query:
            where.append("p.path LIKE ? ESCAPE '\\'")
            args.append("%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        clause = " WHERE " + " AND ".join(where) if where else ""
        sorting = {"name": "p.path COLLATE NOCASE,p.id", "newest": "p.mtime DESC,p.path,p.id",
                   "oldest": "p.mtime,p.path,p.id"}.get(order, "p.path COLLATE NOCASE,p.id")
        with self.db() as db:
            total = db.execute("SELECT count(*) FROM photos p" + clause, args).fetchone()[0]
            rows = db.execute("""SELECT p.id,p.name,p.folder,p.size,p.mtime,p.source_id,s.name AS source_name,s.state AS source_state
                FROM photos p JOIN sources s ON s.id=p.source_id""" + clause + " ORDER BY " + sorting + " LIMIT 60 OFFSET ?",
                              [*args, offset]).fetchall()
        return {"items": [dict(row) for row in rows], "total": total, "offset": offset,
                "next": offset + len(rows) if offset + len(rows) < total else None}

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
        return hashlib.sha256(f"{row['id']}:{stat.st_size if stat else row['size']}:{stat.st_mtime_ns if stat else row['mtime']}:{size}:v1".encode()).hexdigest()

    def preview(self, ident, large):
        row = self.photo_row(ident)
        size = 1920 if large else 480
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
                command = [str(self.ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(source),
                           "-vf", f"scale={size}:{size}:force_original_aspect_ratio=decrease", "-frames:v", "1", "-q:v", "4",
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
