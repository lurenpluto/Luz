from __future__ import annotations

import contextlib
import hashlib
import json
import os
import uuid
from pathlib import Path, PurePosixPath


class AlbumDataError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def relative(value, empty=False):
    if not isinstance(value, str) or '\\' in value or ':' in value or value.startswith('/'):
        raise AlbumDataError('相册路径无效。')
    if empty and value == '':
        return value
    if not value or any(part in ('', '.', '..', '.album') for part in value.split('/')):
        raise AlbumDataError('相册路径无效。')
    return value


def uuid_text(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except (ValueError, AttributeError):
        return False


def linked(path):
    return path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction())


def validate(data, asset=False):
    if not isinstance(data, dict) or type(data.get('schema_version')) is not int or data['schema_version'] != 1:
        raise AlbumDataError('此元数据格式尚不支持，未覆盖原文件。', 409)
    if not uuid_text(data.get('asset_id' if asset else 'album_id')):
        raise AlbumDataError('元数据缺少有效的持久身份。', 409)
    if asset:
        files = data.get('files')
        if not isinstance(files, list) or not 1 <= len(files) <= 100:
            raise AlbumDataError('照片版本记录无效。', 409)
        names = []
        for item in files:
            if not isinstance(item, dict):
                raise AlbumDataError('照片版本记录无效。', 409)
            name = relative(item.get('path'))
            if '/' in name or name in names or type(item.get('size')) is not int or item['size'] < 0:
                raise AlbumDataError('照片版本路径或大小无效。', 409)
            digest = item.get('sha256')
            if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                raise AlbumDataError('照片指纹无效。', 409)
            names.append(name)
        if data.get('preferred_file') not in names:
            raise AlbumDataError('首选照片版本不存在。', 409)
    else:
        for key, limit in [('title', 120), ('description', 4000)]:
            value = data.get(key, '')
            if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 and c not in '\n\t\r' for c in value):
                raise AlbumDataError('相册名称或说明格式无效。', 409)
        cover = data.get('cover')
        if cover is not None:
            if not isinstance(cover, dict) or not uuid_text(cover.get('asset_id')) or cover.get('variant') != 'preferred':
                raise AlbumDataError('封面引用格式尚不支持，未覆盖原文件。', 409)
            relative(cover.get('path_hint'))
    return data


def invalid_constant(value):
    raise AlbumDataError('元数据包含无效JSON数值，未覆盖原文件。', 409)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AlbumDataError('元数据存在重复字段，未覆盖原文件。', 409)
        result[key] = value
    return result


class AlbumStore:
    def __init__(self, root):
        self.root = Path(root)

    def directory(self, folder):
        relative(folder, empty=True)
        current = self.root
        for path in [current, *current.parents]:
            if linked(path):
                raise AlbumDataError('来源路径包含链接，不能读写相册元数据。', 403)
        for part in folder.split('/') if folder else []:
            current /= part
            if linked(current):
                raise AlbumDataError('相册路径包含链接，不能读写元数据。', 403)
        if not current.is_dir():
            raise AlbumDataError('相册目录暂不可用，请检查磁盘连接。', 503)
        return current

    def metadata_dir(self, folder, create=False):
        directory = self.directory(folder) / '.album'
        if linked(directory):
            raise AlbumDataError('相册元数据目录是链接，未访问其内容。', 403)
        if create:
            directory.mkdir(exist_ok=True)
        if directory.exists() and not directory.is_dir():
            raise AlbumDataError('.album 已被其他文件占用，未修改它。', 409)
        return directory

    def read(self, path, asset=False, validator=None):
        if linked(path):
            raise AlbumDataError('元数据文件是链接，未访问其内容。', 403)
        try:
            with path.open('rb') as stream:
                raw = stream.read(262145)
        except FileNotFoundError:
            return None, 'missing'
        if len(raw) > 262144:
            raise AlbumDataError('元数据文件超过 256 KiB，未覆盖原文件。', 409)
        try:
            data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique_object, parse_constant=invalid_constant)
        except (ValueError, UnicodeError, RecursionError) as error:
            raise AlbumDataError('元数据文件无法解析，未覆盖原文件。', 409) from error
        return (validator(data) if validator else validate(data, asset)), hashlib.sha256(raw).hexdigest()

    def album(self, folder):
        return self.read(self.metadata_dir(folder) / 'album.json')

    def assets(self, folder):
        directory = self.metadata_dir(folder) / 'items'
        if linked(directory):
            raise AlbumDataError('照片身份目录是链接，未访问其内容。', 403)
        if not directory.exists():
            return []
        result = []
        for path in directory.iterdir():
            if path.suffix != '.json' or not uuid_text(path.stem):
                continue
            data, revision = self.read(path, asset=True)
            if data is not None:
                if data['asset_id'] != path.stem:
                    raise AlbumDataError('照片身份与元数据文件名不一致。', 409)
                result.append((data, revision))
        return result

    @contextlib.contextmanager
    def locks(self, folders):
        acquired = []
        try:
            for folder in sorted(set(folders)):
                lock = self.metadata_dir(folder, create=True) / '.write.lock'
                try:
                    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                except FileExistsError as error:
                    raise AlbumDataError('此相册有其他写入任务，未保存。请稍后重试；若应用异常退出留下锁，请确认无其他写入后再移除 .album/.write.lock。', 409) from error
                os.close(descriptor)
                acquired.append(lock)
            yield
        finally:
            for lock in acquired:
                lock.unlink(missing_ok=True)

    def data_directory(self, folder, parts, create=False):
        directory = self.metadata_dir(folder, create=create)
        for part in parts:
            relative(part)
            if '/' in part:
                raise AlbumDataError('元数据目录无效。')
            directory /= part
            if linked(directory):
                raise AlbumDataError('元数据目录包含链接，未写入。', 403)
            if create:
                directory.mkdir(exist_ok=True)
        return directory

    def write(self, folder, name, data, revision, asset=False, validator=None, subdirectory=()):
        relative(name)
        if '/' in name:
            raise AlbumDataError('元数据文件名无效。')
        parts = ('items',) if asset else subdirectory
        directory = self.data_directory(folder, parts, create=True)
        path = directory / name
        validator(data) if validator else validate(data, asset)
        if self.read(path, asset, validator)[1] != revision:
            raise AlbumDataError('数据已被其他应用修改，请重新加载后再保存。', 409)
        raw = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')
        if len(raw) > 262144:
            raise AlbumDataError('元数据内容过大，未保存。', 413)
        temporary = directory / ('.' + uuid.uuid4().hex + '.tmp')
        try:
            with temporary.open('xb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            self.data_directory(folder, parts)
            if self.read(path, asset, validator)[1] != revision:
                raise AlbumDataError('数据已变化，请重新加载后再保存。', 409)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        return hashlib.sha256(raw).hexdigest()


def resolve_cover(db, source, folder, cover, assets):
    if not cover:
        return None
    candidates = [item for item in assets.get((source, cover['asset_id']), [])
                  if not folder or item[0] == folder or item[0].startswith(folder + '/')]
    hint = '/'.join(part for part in [folder, cover['path_hint']] if part)
    exact = [item for item in candidates if item[0] == hint.rpartition('/')[0]
             and any(file['path'] == hint.rsplit('/', 1)[-1] for file in item[1]['files'])]
    chosen = exact if exact else candidates
    if len(chosen) != 1:
        return None
    asset_folder, asset = chosen[0]
    files = sorted(asset['files'], key=lambda file: file['path'] != asset['preferred_file'])
    for file in files:
        row = db.execute("""SELECT p.id,p.size,p.folder FROM asset_files f JOIN photos p ON p.id=f.photo_id
            WHERE f.source_id=? AND f.folder=? AND f.asset_id=? AND f.file_path=? AND f.sha256=?""",
            (source,asset_folder,asset['asset_id'],file['path'],file['sha256'])).fetchone()
        if row and row['size'] == file['size']:
            edited = db.execute('SELECT edited_id FROM photo_edits WHERE original_id=?', (row['id'],)).fetchone()
            return {'id': edited[0] if edited else row['id'], 'folder': row['folder']}
    return None
