from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import time
import uuid

from album_store import AlbumDataError, AlbumStore, linked, uuid_text


def principal(owner='owner', zone=''):
    return {'kind': 'buckyos' if zone else 'local', 'user_id': owner, 'zone': zone.lower().rstrip('.')}


def owner_key(owner):
    return hashlib.sha256(json.dumps(owner, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def timestamp(nanoseconds=None):
    return dt.datetime.fromtimestamp((nanoseconds if nanoseconds is not None else time.time_ns()) / 1e9, dt.timezone.utc).isoformat().replace('+00:00', 'Z')


def validate_favorite(data):
    if not isinstance(data, dict) or type(data.get('schema_version')) is not int or data['schema_version'] != 1:
        raise AlbumDataError('收藏文件版本尚不支持，未覆盖。', 409)
    if not uuid_text(data.get('asset_id')) or type(data.get('favorite')) is not bool:
        raise AlbumDataError('收藏记录无效，未覆盖。', 409)
    owner = data.get('owner')
    if not isinstance(owner, dict) or set(owner) != {'kind', 'user_id', 'zone'} or owner['kind'] not in ('local', 'buckyos') or not all(isinstance(owner[key], str) for key in owner):
        raise AlbumDataError('收藏用户身份无效。', 409)
    if not owner['user_id'] or len(owner['user_id']) > 256 or len(owner['zone']) > 256:
        raise AlbumDataError('收藏用户身份无效。', 409)
    for key in ('created_at', 'updated_at'):
        try:
            value = dt.datetime.fromisoformat(data[key].replace('Z', '+00:00'))
            if value.tzinfo is None or abs(value.timestamp()*1e9) > 2**63-1:
                raise ValueError()
        except (KeyError, TypeError, ValueError, AttributeError):
            raise AlbumDataError('收藏时间无效。', 409)
    return data


def initialize(db):
    new = not db.execute('PRAGMA table_info(favorite_migration)').fetchall()
    db.execute('''CREATE TABLE IF NOT EXISTS favorite_migration (
        photo_id TEXT PRIMARY KEY,source_id TEXT NOT NULL,root TEXT NOT NULL,path TEXT NOT NULL,
        folder TEXT NOT NULL,size INTEGER NOT NULL,mtime INTEGER NOT NULL,created_at INTEGER NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending',asset_id TEXT,error TEXT NOT NULL DEFAULT '')''')
    db.execute('CREATE INDEX IF NOT EXISTS favorite_migration_scope ON favorite_migration(source_id,folder,state)')
    db.execute('''CREATE TABLE IF NOT EXISTS asset_files (
        source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,folder TEXT NOT NULL,asset_id TEXT NOT NULL,
        file_path TEXT NOT NULL,photo_id TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
        size INTEGER NOT NULL,mtime INTEGER NOT NULL,sha256 TEXT NOT NULL,PRIMARY KEY(source_id,folder,asset_id,file_path))''')
    db.execute('CREATE INDEX IF NOT EXISTS asset_files_photo ON asset_files(photo_id)')
    db.execute('''CREATE TABLE IF NOT EXISTS portable_favorites (
        source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,folder TEXT NOT NULL,
        asset_id TEXT NOT NULL,revision TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(source_id,folder,asset_id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS favorite_sync (
        source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,folder TEXT NOT NULL,error TEXT NOT NULL,
        PRIMARY KEY(source_id,folder))''')
    if new:
        db.execute('''INSERT INTO favorite_migration(photo_id,source_id,root,path,folder,size,mtime,created_at)
            SELECT f.photo_id,p.source_id,s.root,p.path,p.folder,p.size,p.mtime,f.created_at
            FROM favorites f JOIN photos p ON p.id=f.photo_id JOIN sources s ON s.id=p.source_id''')


class PortableFavorites:
    def __init__(self, library, owner):
        self.library = library
        self.owner = owner
        self.key = owner_key(owner)
        self.export_error = ''
        encoded = json.dumps(owner, sort_keys=True, ensure_ascii=False)
        with library.db() as db:
            saved = db.execute("SELECT value FROM settings WHERE key='favorite_owner'").fetchone()
            if saved and saved[0] != encoded:
                raise ValueError('收藏用户身份与现有索引不一致，请使用独立索引；不要把其他用户的收藏自动归给新用户。')
            db.execute("INSERT OR IGNORE INTO settings VALUES ('favorite_owner',?)", (encoded,))
        self.export_legacy()

    def export_legacy(self):
        try:
            with self.library.db() as db:
                rows = [dict(row) for row in db.execute('SELECT photo_id,source_id,root,path,folder,size,mtime,created_at FROM favorite_migration ORDER BY photo_id')]
            if not rows:
                self.export_error = ''
                return
            payload = {'schema_version': 1, 'owner': self.owner, 'favorites': rows}
            path = self.library.data / 'favorites-v6-export.json'
            if path.exists():
                if json.loads(path.read_text(encoding='utf-8')) != payload:
                    raise ValueError('旧收藏导出与迁移清单不一致。')
            else:
                temporary = path.with_name('.favorites-export-' + uuid.uuid4().hex + '.tmp')
                try:
                    with temporary.open('x', encoding='utf-8') as stream:
                        json.dump(payload, stream, ensure_ascii=False, indent=2)
                        stream.flush(); os.fsync(stream.fileno())
                    os.replace(temporary, path)
                finally:
                    temporary.unlink(missing_ok=True)
            if json.loads(path.read_text(encoding='utf-8')) != payload:
                raise ValueError('旧收藏导出回读校验失败。')
            self.export_error = ''
        except (OSError, ValueError) as error:
            self.export_error = '旧收藏备份尚未完成，保留数据库记录。请检查 Luz 数据目录。'

    def directory(self, store, folder, create=False):
        current = store.metadata_dir(folder, create=create)
        for part in ('users', self.key, 'favorites'):
            current /= part
            if linked(current):
                raise AlbumDataError('收藏元数据路径包含链接，未访问。', 403)
            if create:
                current.mkdir(exist_ok=True)
            if current.exists() and not current.is_dir():
                raise AlbumDataError('收藏元数据目录被文件占用。', 409)
        return current

    def read(self, store, folder, asset_id):
        data, revision = store.read(self.directory(store, folder) / (asset_id + '.json'), validator=validate_favorite)
        if data and (data['asset_id'] != asset_id or data['owner'] != self.owner):
            raise AlbumDataError('收藏身份与文件位置不一致，未覆盖。', 409)
        return data, revision

    def records(self, store, folder):
        directory = self.directory(store, folder)
        if not directory.exists():
            return {}
        result = {}
        for path in directory.iterdir():
            if path.suffix == '.json' and uuid_text(path.stem):
                data, revision = self.read(store, folder, path.stem)
                if data:
                    result[path.stem] = (data, revision)
        return result

    def write(self, store, folder, asset_id, data, revision):
        directory = self.directory(store, folder, create=True)
        return store.write(folder, asset_id + '.json', data, revision, validator=validate_favorite,
                           subdirectory=directory.relative_to(store.metadata_dir(folder)).parts)

    def digest(self, row, cache):
        path = self.library.safe_path(row['path'], row['source_id'])
        before = path.stat()
        key = (row['id'], before.st_size, before.st_mtime_ns)
        if key in cache:
            return cache[key], before
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise AlbumDataError('照片在读取时发生变化，请重试。', 409)
        cache[key] = digest.hexdigest()
        return digest.hexdigest(), after

    def bindings(self, source, folder, assets):
        with self.library.db() as db:
            photos = [dict(row) for row in db.execute('SELECT * FROM photos WHERE source_id=? AND folder=?', (source, folder))]
            cache = {(row['photo_id'],row['size'],row['mtime']): row['sha256'] for row in db.execute('SELECT * FROM asset_files WHERE source_id=? AND folder=?', (source, folder))}
        by_name = {row['name']: row for row in photos}
        result = []
        for asset, _ in assets:
            for file in asset['files']:
                exact = by_name.get(file['path'])
                matches = []
                if exact:
                    try:
                        digest, stat = self.digest(exact, cache)
                        if stat.st_size == file['size'] and digest == file['sha256']:
                            matches = [(exact, stat)]
                    except FileNotFoundError:
                        pass
                if not matches:
                    for row in photos:
                        if row['size'] != file['size'] or (exact and row['id'] == exact['id']):
                            continue
                        try:
                            digest, stat = self.digest(row, cache)
                            if stat.st_size == file['size'] and digest == file['sha256']:
                                matches.append((row, stat))
                        except FileNotFoundError:
                            continue
                if len(matches) == 1:
                    row, stat = matches[0]
                    result.append((source,folder,asset['asset_id'],file['path'],row['id'],stat.st_size,stat.st_mtime_ns,file['sha256']))
        owners = {}
        for item in result:
            owners.setdefault(item[4], set()).add(item[2])
        if any(len(values) > 1 for values in owners.values()):
            raise AlbumDataError('同一照片匹配多个持久身份，请先处理重复身份记录。', 409)
        return result

    def sync_folder(self, source, folder, strict=False, maintain=False):
        with self.library.lock:
            try:
                store = AlbumStore(self.library.source(source)['root'])
                assets = store.assets(folder)
                if maintain and assets:
                    verified = self.bindings(source,folder,assets)
                    with self.library.db() as db:
                        pairs = [tuple(row) for row in db.execute('SELECT original_id,edited_id FROM photo_edits WHERE original_id IN (SELECT id FROM photos WHERE source_id=? AND folder=?)',(source,folder))]
                    for asset, _ in assets:
                        bound = {item[4] for item in verified if item[2]==asset['asset_id']}
                        for pair in pairs:
                            if bound.intersection(pair) and not set(pair)<=bound:
                                with store.locks([folder]):
                                    self.ensure_asset(store,folder,pair[1])
                    assets = store.assets(folder)
                records = self.records(store, folder)
                bindings = self.bindings(source, folder, assets) if assets else []
                with self.library.db() as db:
                    if not db.execute('SELECT 1 FROM sources WHERE id=?',(source,)).fetchone():
                        return
                    db.execute('DELETE FROM asset_files WHERE source_id=? AND folder=?',(source,folder))
                    db.executemany('INSERT INTO asset_files VALUES (?,?,?,?,?,?,?,?)',bindings)
                    db.execute('DELETE FROM portable_favorites WHERE source_id=? AND folder=?',(source,folder))
                    db.executemany('INSERT INTO portable_favorites VALUES (?,?,?,?,?)',[(source,folder,asset,revision,json.dumps(data,ensure_ascii=False)) for asset,(data,revision) in records.items()])
                    self.refresh_cache(db, source, folder, records)
                    unresolved = any(data['favorite'] and not any(item[2] == asset for item in bindings) for asset,(data,_) in records.items())
                    error = '部分收藏暂时找不到唯一匹配的照片，原收藏文件已保留。' if unresolved else ''
                    db.execute('INSERT OR REPLACE INTO favorite_sync VALUES (?,?,?)',(source,folder,error)) if error else db.execute('DELETE FROM favorite_sync WHERE source_id=? AND folder=?',(source,folder))
            except (AlbumDataError, OSError) as error:
                message = str(error) if isinstance(error, AlbumDataError) else '收藏元数据暂不可读，请检查磁盘和权限；保留上次记录。'
                with self.library.db() as db:
                    if db.execute('SELECT 1 FROM sources WHERE id=?',(source,)).fetchone():
                        db.execute('INSERT OR REPLACE INTO favorite_sync VALUES (?,?,?)',(source,folder,message))
                if strict:
                    raise AlbumDataError(message, getattr(error,'status',503)) from error

    def refresh_cache(self, db, source, folder, records):
        old = {row[0]:row[1] for row in db.execute('SELECT f.photo_id,f.created_at FROM favorites f JOIN photos p ON p.id=f.photo_id WHERE p.source_id=? AND p.folder=?',(source,folder))}
        desired = {row[0]:row[1] for row in db.execute("SELECT m.photo_id,m.created_at FROM favorite_migration m JOIN photos p ON p.id=m.photo_id WHERE p.source_id=? AND p.folder=? AND m.state!='done'",(source,folder))}
        for asset,(data,_) in records.items():
            if not data['favorite']:
                continue
            created = int(dt.datetime.fromisoformat(data['created_at'].replace('Z','+00:00')).timestamp()*1e9)
            for row in db.execute('SELECT photo_id FROM asset_files WHERE source_id=? AND folder=? AND asset_id=?',(source,folder,asset)):
                pair = db.execute('SELECT original_id,edited_id FROM photo_edits WHERE original_id=? OR edited_id=?',(row[0],row[0])).fetchone()
                for ident in tuple(pair) if pair else (row[0],):
                    desired[ident] = created
        if old != desired:
            db.executemany('DELETE FROM favorites WHERE photo_id=?',[(ident,) for ident in old])
            db.executemany('INSERT OR REPLACE INTO favorites VALUES (?,?)',desired.items())
            db.execute("UPDATE settings SET value=CAST(value AS INTEGER)+1 WHERE key='favorites_revision'")

    def ensure_asset(self, store, folder, ident):
        with self.library.db() as db:
            pair = db.execute('SELECT original_id,edited_id FROM photo_edits WHERE original_id=? OR edited_id=?',(ident,ident)).fetchone()
            ids = tuple(pair) if pair else (ident,)
        files = []
        for item in ids:
            row = self.library.photo_row(item)
            try:
                digest, stat = self.digest(row,{})
            except FileNotFoundError:
                if item == ident:
                    raise
                continue
            files.append({'path':row['name'],'size':stat.st_size,'sha256':digest})
        assets = store.assets(folder)
        matches = [asset for asset, _ in assets if any(old['sha256'] == file['sha256'] and (old['path'] == file['path'] or not (store.directory(folder)/old['path']).exists()) for old in asset['files'] for file in files)]
        if len(matches) > 1:
            raise AlbumDataError('这些照片存在多个持久身份，未合并或覆盖收藏。',409)
        asset = matches[0] if matches else {'schema_version':1,'asset_id':str(uuid.uuid4()),'files':[],'preferred_file':files[-1]['path']}
        old_data = json.dumps(asset, sort_keys=True)
        for file in files:
            matching = [old for old in asset['files'] if old['path']==file['path'] or (old['sha256']==file['sha256'] and not (store.directory(folder)/old['path']).exists())]
            if len(matching) > 1:
                raise AlbumDataError('照片版本关系不明确，未改写。',409)
            if matching:
                matching[0].update(file)
            else:
                asset['files'].append(file)
        asset['preferred_file'] = files[-1]['path']
        revision = next((revision for old,revision in assets if old['asset_id']==asset['asset_id']), 'missing')
        if revision=='missing' or old_data!=json.dumps(asset,sort_keys=True):
            store.write(folder,asset['asset_id']+'.json',asset,revision,asset=True)
        return asset, ids

    def details(self, ident):
        row = self.library.photo_row(ident)
        source, folder = row['source_id'], row['folder']
        self.sync_folder(source, folder)
        with self.library.db() as db:
            pair = db.execute('SELECT original_id,edited_id FROM photo_edits WHERE original_id=? OR edited_id=?',(ident,ident)).fetchone()
            ids = tuple(pair) if pair else (ident,)
            assets = {item[0] for item in db.execute('SELECT DISTINCT asset_id FROM asset_files WHERE photo_id IN ('+','.join('?'*len(ids))+')',ids)}
            error = db.execute('SELECT error FROM favorite_sync WHERE source_id=? AND folder=?',(source,folder)).fetchone()
            asset = next(iter(assets)) if len(assets)==1 else None
            record = db.execute('SELECT revision,payload FROM portable_favorites WHERE source_id=? AND folder=? AND asset_id=?',(source,folder,asset)).fetchone()
        return row, asset, record, error[0] if error else ''

    def set(self, ident, value, revision=None, created_at=None, migrating=False):
        if self.export_error:
            self.export_legacy()
            if self.export_error:
                raise AlbumDataError(self.export_error,503)
        with self.library.lock:
            row = self.library.photo_row(ident)
            source, folder = row['source_id'], row['folder']
            store = AlbumStore(self.library.source(source)['root'])
            with store.locks([folder]):
                asset, ids = self.ensure_asset(store,folder,ident)
                data, current = self.read(store,folder,asset['asset_id'])
                if revision is not None and revision != current:
                    raise AlbumDataError('收藏已被其他设备或应用修改，请重新读取后再操作。',409)
                if migrating and data and not data['favorite']:
                    raise AlbumDataError('目录中的取消收藏记录与旧收藏冲突，请打开照片确认后选择收藏或取消。',409)
                if not data:
                    data = {'schema_version':1,'asset_id':asset['asset_id'],'owner':self.owner,'favorite':value,'created_at':timestamp(created_at),'updated_at':timestamp()}
                elif data['favorite'] != value:
                    data['favorite'] = value; data['updated_at'] = timestamp()
                if current=='missing' or json.dumps(data,sort_keys=True)!=json.dumps(self.read(store,folder,asset['asset_id'])[0],sort_keys=True):
                    self.write(store,folder,asset['asset_id'],data,current)
                persisted, _ = self.read(store,folder,asset['asset_id'])
                if persisted != data:
                    raise AlbumDataError('收藏文件回读校验失败，保留旧记录。',503)
                with self.library.db() as db:
                    db.executemany("UPDATE favorite_migration SET state='done',asset_id=?,error='' WHERE photo_id=?",[(asset['asset_id'],item) for item in ids])
            try:
                self.library._sync_album_folder(source,folder,bump_revision=False)
                self.sync_folder(source,folder,strict=True)
            except Exception as error:
                raise AlbumDataError('收藏已保存到目录，但索引更新失败。请重新读取，不必重复保存。',503) from error

    def migrate_source(self, source):
        if self.export_error:
            self.export_legacy()
            if self.export_error:
                return
        with self.library.db() as db:
            pending = [dict(row) for row in db.execute("SELECT * FROM favorite_migration WHERE source_id=? AND state!='done'",(source,))]
        for item in pending:
            if self.library.stop.is_set():
                break
            with self.library.db() as db:
                if db.execute('SELECT state FROM favorite_migration WHERE photo_id=?',(item['photo_id'],)).fetchone()[0]=='done':
                    continue
            try:
                row = self.library.photo_row(item['photo_id'])
                path = self.library.safe_path(row['path'],source)
                stat = path.stat()
                if (str(self.library.source(source)['root']),row['path'],stat.st_size,stat.st_mtime_ns)!=(item['root'],item['path'],item['size'],item['mtime']):
                    raise AlbumDataError('原收藏照片已移动或变化，旧记录保存在迁移备份中，请恢复原路径后重试。',409)
                self.set(item['photo_id'],True,created_at=item['created_at'],migrating=True)
            except Exception as error:
                message = str(error) if isinstance(error,AlbumDataError) else '收藏迁移暂未完成，请检查磁盘、原文件和写入权限。'
                with self.library.db() as db:
                    db.execute("UPDATE favorite_migration SET error=? WHERE photo_id=? AND state!='done'",(message,item['photo_id']))


def migration_status(db):
    row = db.execute("SELECT count(*) AS total,coalesce(sum(state!='done'),0) AS pending,coalesce(sum(state!='done' AND error!=''),0) AS failed FROM favorite_migration").fetchone()
    issues = db.execute("SELECT count(*) FROM favorite_sync WHERE error!=''").fetchone()[0]
    details = [dict(item) for item in db.execute("SELECT path,error FROM favorite_migration WHERE state!='done' AND error!='' LIMIT 5")]
    details += [dict(item) for item in db.execute("SELECT folder AS path,error FROM favorite_sync WHERE error!='' LIMIT 5")]
    return {'issues':details,'total':row['total'],'pending':row['pending'],'failed':row['failed'],'folder_issues':issues,'storage':'portable-json'}
