from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from xml.dom import Node, minidom
from xml.parsers import expat

from album_store import AlbumDataError, AlbumStore, linked


RDF = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'
DC = 'http://purl.org/dc/elements/1.1/'
XML = 'http://www.w3.org/XML/1998/namespace'
XMLNS = 'http://www.w3.org/2000/xmlns/'
XMP = 'adobe:ns:meta/'
MAX_BYTES = 2 * 1024 * 1024
FIELDS = {'title': 'title', 'description': 'description', 'tags': 'subject'}
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.tiff', '.tif', '.heic', '.heif', '.avif', '.raw', '.dng', '.cr2', '.cr3', '.nef', '.arw', '.orf', '.rw2', '.raf', '.pef', '.srw'}


def children(node):
    return [child for child in node.childNodes if child.nodeType == Node.ELEMENT_NODE]


def named(node, uri, name):
    return node.namespaceURI == uri and node.localName == name


def simple(node):
    if children(node) or any(a.namespaceURI == RDF and a.localName in ('resource', 'parseType', 'datatype', 'nodeID') for a in node.attributes.values()):
        raise AlbumDataError('XMP 字段包含 Luz 暂不支持的结构，未覆盖旁车。', 422)
    return ''.join(c.data for c in node.childNodes if c.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE))


def element(document, uri, prefix, name):
    node = document.createElementNS(uri, prefix + ':' + name)
    node.setAttributeNS(XMLNS, 'xmlns:' + prefix, uri)
    return node


def text_value(node, value):
    for child in list(node.childNodes):
        if child.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
            node.removeChild(child)
    node.appendChild(node.ownerDocument.createTextNode(value))


def parse(raw):
    if len(raw) > MAX_BYTES:
        raise AlbumDataError('XMP 旁车超过 2 MiB，暂不编辑。', 422)
    parser = expat.ParserCreate()
    depth = count = 0

    def start(name, attrs):
        nonlocal depth, count
        depth += 1; count += 1
        if depth > 64 or count > 50000:
            raise AlbumDataError('XMP 结构过于复杂，暂不编辑。', 422)

    def end(name):
        nonlocal depth
        depth -= 1

    def reject(*args):
        raise AlbumDataError('XMP 包含不支持的 DTD 或外部实体，未读取或覆盖。', 422)

    def declaration(version, encoding, standalone):
        if version != '1.0':
            raise AlbumDataError('暂不支持此 XML 版本。', 422)

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.StartDoctypeDeclHandler = reject
    parser.ExternalEntityRefHandler = reject
    parser.XmlDeclHandler = declaration
    try:
        parser.Parse(raw, True)
        document = minidom.parseString(raw)
    except (expat.ExpatError, ValueError) as error:
        if isinstance(error, AlbumDataError):
            raise
        raise AlbumDataError('XMP 旁车不是有效 XML，未覆盖。', 422) from error
    root = document.documentElement
    if named(root, RDF, 'RDF'):
        rdf = root
    elif named(root, XMP, 'xmpmeta') and len(children(root)) == 1 and named(children(root)[0], RDF, 'RDF'):
        rdf = children(root)[0]
    else:
        raise AlbumDataError('XMP 根结构不受支持，未覆盖。', 422)
    descriptions = [n for n in children(rdf) if named(n, RDF, 'Description') and n.hasAttributeNS(RDF, 'about') and n.getAttributeNS(RDF, 'about') == '']
    if not descriptions:
        raise AlbumDataError('XMP 缺少明确属于本照片的描述节点，未覆盖。', 422)
    return document, descriptions


def properties(descriptions):
    result = {}
    for key, name in FIELDS.items():
        matches = []
        for description in descriptions:
            if description.hasAttributeNS(DC, name):
                matches.append(description.getAttributeNodeNS(DC, name))
            matches.extend(n for n in children(description) if named(n, DC, name))
        if len(matches) > 1:
            raise AlbumDataError('XMP 中同一字段出现多次，需先消除歧义。', 422)
        result[key] = matches[0] if matches else None
    return result


def field_value(node, key):
    if node is None:
        return [] if key == 'tags' else ''
    if node.nodeType == Node.ATTRIBUTE_NODE:
        if key == 'tags':
            raise AlbumDataError('XMP 标签不是标准列表，未覆盖。', 422)
        return node.value
    elements = children(node)
    if any(a.namespaceURI == RDF and a.localName in ('resource', 'parseType', 'datatype', 'nodeID') for a in node.attributes.values()):
        raise AlbumDataError('XMP 字段带有不支持的 RDF 限定，未覆盖。', 422)
    if not elements:
        value = simple(node)
        if key == 'tags':
            if value.strip():
                raise AlbumDataError('XMP 标签不是标准列表，未覆盖。', 422)
            return []
        return value
    kind = 'Bag' if key == 'tags' else 'Alt'
    if len(elements) != 1 or not named(elements[0], RDF, kind):
        raise AlbumDataError('XMP 字段结构不受支持，未覆盖。', 422)
    container = elements[0]
    if any(c.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE) and c.data.strip() for parent in (node, container) for c in parent.childNodes):
        raise AlbumDataError('XMP 字段混合了文字和列表，未覆盖。', 422)
    items = children(container)
    if any(not named(n, RDF, 'li') for n in items):
        raise AlbumDataError('XMP 列表包含不支持的节点，未覆盖。', 422)
    values = [simple(n) for n in items]
    if key == 'tags':
        return values
    languages = [n.getAttributeNS(XML, 'lang') for n in items]
    if any(not language for language in languages) or len(set(languages)) != len(languages):
        raise AlbumDataError('XMP 多语言字段存在歧义，未覆盖。', 422)
    return values[languages.index('x-default')] if 'x-default' in languages else ''


def update_field(document, description, node, key, value):
    if node is not None and node.nodeType == Node.ATTRIBUTE_NODE:
        owner = node.ownerElement
        owner.removeAttributeNode(node)
        node = None
        description = owner
    if node is None:
        node = element(document, DC, 'dc', FIELDS[key]); description.appendChild(node)
    elements = children(node)
    if elements:
        container = elements[0]
    else:
        text_value(node, '')
        container = element(document, RDF, 'rdf', 'Bag' if key == 'tags' else 'Alt')
        node.appendChild(container)
    items = children(container)
    if key == 'tags':
        existing = {}
        for item in items:
            existing.setdefault(simple(item), []).append(item)
        if any(item.attributes.length > 0 for item in items if simple(item) not in value):
            raise AlbumDataError('待移除的标签包含其他软件的限定信息，暂不修改标签。', 422)
        for item in items:
            container.removeChild(item)
        for tag in value:
            prior = existing.get(tag, [])
            if prior:
                for item in prior: container.appendChild(item)
            else:
                item = element(document, RDF, 'rdf', 'li'); text_value(item, tag); container.appendChild(item)
    else:
        item = next((n for n in items if n.getAttributeNS(XML, 'lang') == 'x-default'), None)
        if item is None:
            item = element(document, RDF, 'rdf', 'li'); item.setAttributeNS(XML, 'xml:lang', 'x-default')
            container.insertBefore(item, container.firstChild)
        text_value(item, value)


def validate_changes(changes):
    if not isinstance(changes, dict) or not changes or set(changes) - FIELDS.keys():
        raise AlbumDataError('请提供照片标题、说明或标签的修改。')

    def valid(value, limit):
        return isinstance(value, str) and len(value) <= limit and all(c in '\t\r\n' or 0x20 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF for c in value)

    result = {}
    for key, value in changes.items():
        if key == 'tags':
            if not isinstance(value, list) or len(value) > 100 or any(not valid(tag, 100) or not tag.strip() or '\n' in tag or '\r' in tag for tag in value):
                raise AlbumDataError('最多 100 个标签，每个 1–100 字且不包含换行。')
            result[key] = list(dict.fromkeys(tag.strip() for tag in value))
        else:
            if not valid(value, 300 if key == 'title' else 10000):
                raise AlbumDataError('标题最多 300 字，说明最多 10000 字，不能包含无效字符。')
            result[key] = value.strip()
    return result


def serialize(document):
    def escape(value, attribute=False):
        value = value.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('\r', '&#13;')
        if attribute:
            value = value.replace('"', '&quot;').replace('\n', '&#10;').replace('\t', '&#9;')
        return value

    def render(node):
        if node.nodeType == Node.DOCUMENT_NODE:
            return '<?xml version="1.0" encoding="utf-8"?>' + ''.join(render(c) for c in node.childNodes)
        if node.nodeType == Node.ELEMENT_NODE:
            attrs = ''.join(' ' + a.name + '="' + escape(a.value, True) + '"' for a in node.attributes.values())
            if not node.childNodes: return '<' + node.tagName + attrs + '/>'
            return '<' + node.tagName + attrs + '>' + ''.join(render(c) for c in node.childNodes) + '</' + node.tagName + '>'
        if node.nodeType == Node.TEXT_NODE: return escape(node.data)
        if node.nodeType == Node.CDATA_SECTION_NODE: return '<![CDATA[' + node.data + ']]>'
        if node.nodeType == Node.COMMENT_NODE: return '<!--' + node.data + '-->'
        if node.nodeType == Node.PROCESSING_INSTRUCTION_NODE: return '<?' + node.target + ' ' + node.data + '?>'
        raise AlbumDataError('XML 包含不支持的节点，未覆盖。', 422)

    return render(document).encode('utf-8')


class XmpStore:
    def __init__(self, root, folder, filename):
        self.store = AlbumStore(root)
        self.folder = folder
        self.directory = self.store.directory(folder)
        if Path(filename).name != filename or '/' in filename or '\\' in filename:
            raise AlbumDataError('照片文件名无效。')
        self.photo = self.directory / filename

    def select(self):
        self.store.directory(self.folder)
        if linked(self.photo) or not self.photo.is_file():
            raise AlbumDataError('照片不存在或指向链接，不能编辑信息。', 422)
        names = (self.photo.name + '.xmp', self.photo.stem + '.xmp')
        with os.scandir(self.directory) as entries:
            paths = [Path(entry.path) for entry in entries if entry.name.casefold() in {n.casefold() for n in names}]
        if len(paths) > 1:
            raise AlbumDataError('存在多份对应的 XMP 旁车，请先保留唯一有效的一份。', 409)
        path = paths[0] if paths else self.directory / names[0]
        if paths and path.name.casefold() == names[1].casefold():
            with os.scandir(self.directory) as entries:
                siblings = [entry.name for entry in entries if Path(entry.name).stem.casefold() == self.photo.stem.casefold() and Path(entry.name).suffix.lower() in IMAGE_EXTENSIONS]
            if len(siblings) != 1:
                raise AlbumDataError('同名的多种图片共用一个 XMP，无法确定归属，未覆盖。', 409)
        if linked(path) or (path.exists() and not path.is_file()):
            raise AlbumDataError('XMP 路径是链接或不是普通文件，未读取或写入。', 422)
        return path

    def snapshot(self):
        path = self.select()
        raw = None
        try:
            with path.open('rb') as stream: raw = stream.read(MAX_BYTES + 1)
        except FileNotFoundError:
            pass
        if raw is not None and len(raw) > MAX_BYTES:
            raise AlbumDataError('XMP 旁车超过 2 MiB，暂不编辑。', 422)
        stat = self.photo.stat()
        digest = hashlib.sha256(path.name.encode() + b'\0' + str((stat.st_size, stat.st_mtime_ns)).encode() + b'\0' + (b'missing' if raw is None else b'file' + raw)).hexdigest()
        return path, raw, digest

    def read(self):
        path, raw, revision = self.snapshot()
        values = {'title': '', 'description': '', 'tags': []}
        languages = {}
        if raw is not None:
            document, descriptions = parse(raw)
            try:
                for key, node in properties(descriptions).items():
                    values[key] = field_value(node, key)
                    if node is not None and node.nodeType == Node.ELEMENT_NODE and key != 'tags' and children(node):
                        languages[key] = [n.getAttributeNS(XML, 'lang') for n in children(children(node)[0]) if n.getAttributeNS(XML, 'lang') != 'x-default']
            finally: document.unlink()
        return {**values, 'revision': revision, 'sidecar': path.name, 'exists': raw is not None, 'languages': languages}

    def write(self, revision, changes, before_write=None):
        changes = validate_changes(changes)
        if not isinstance(revision, str) or not revision:
            raise AlbumDataError('请先读取照片信息版本。')
        with self.store.locks([self.folder]):
            path, raw, current = self.snapshot()
            if current != revision:
                raise AlbumDataError('照片或 XMP 已被其他程序修改，请重新读取后再保存。', 409)
            document, descriptions = parse(raw if raw is not None else b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about=""/></rdf:RDF></x:xmpmeta>')
            try:
                nodes = properties(descriptions)
                values = {key: field_value(node, key) for key, node in nodes.items()}
                for key, value in changes.items():
                    if value != values[key]: update_field(document, descriptions[0], nodes[key], key, value)
                encoded = serialize(document)
                if len(encoded) > MAX_BYTES:
                    raise AlbumDataError('保存后的 XMP 超过 2 MiB，未写入。', 422)
                if before_write: before_write()
                handle, name = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp', dir=self.directory)
                try:
                    with os.fdopen(handle, 'wb') as stream:
                        stream.write(encoded); stream.flush(); os.fsync(stream.fileno())
                    if self.snapshot()[2] != current:
                        raise AlbumDataError('保存期间 XMP 已被其他程序修改，请重新读取。', 409)
                    os.replace(name, path)
                finally:
                    if os.path.exists(name): os.unlink(name)
            finally: document.unlink()
        try:
            return self.read()
        except (OSError, AlbumDataError) as error:
            raise AlbumDataError('XMP 已保存，但回读失败。请重新读取照片信息，不必重复保存。', 503) from error
