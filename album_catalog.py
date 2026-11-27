import re
import json

from album_store import resolve_cover

from metadata import named_date


YEAR_FOLDER = re.compile(r'(?:(?:我的)?(?:照片|相册)|photos?|albums?|pictures?)?[\s_.-]*((?:19|20)\d{2})年?[\s_.-]*(?:照片|相册|photos?|albums?|pictures?)?', re.I)


def folder_year(name):
    match = YEAR_FOLDER.fullmatch(name.strip())
    return int(match[1]) if match else None


class AlbumCatalog:
    def __init__(self, db, revision):
        self.revision = revision
        self.nodes = {}
        self.sources = {row['id']: dict(row) for row in db.execute('SELECT * FROM sources ORDER BY rowid')}
        self.partial = any(source['state'] in ('queued', 'scanning') for source in self.sources.values())
        for source in self.sources:
            self.ensure(source, '')
        for row in db.execute('SELECT source_id,path FROM folders'):
            self.ensure(row['source_id'], row['path'])
        groups = db.execute('''SELECT source_id,folder,count(*) AS count,min(photo_date) AS first_date,
            max(photo_date) AS last_date,sum(metadata_state='pending') AS pending
            FROM visible_photos GROUP BY source_id,folder''').fetchall()
        for row in groups:
            node = self.ensure(row['source_id'], row['folder'])
            node['direct_count'] = node['photo_count'] = row['count']
            node['first_date'] = node['direct_first_date'] = row['first_date']
            node['last_date'] = node['direct_last_date'] = row['last_date']
            self.partial = self.partial or bool(row['pending'])
            node['direct_covers'] = [dict(cover) for cover in db.execute('''SELECT id,timeline_at FROM visible_photos
                WHERE source_id=? AND folder=? ORDER BY timeline_at DESC,id DESC LIMIT 3''', (row['source_id'], row['folder']))]
            node['covers'] = list(node['direct_covers'])
        for key in sorted(self.nodes, key=lambda key: (key[1].count('/') + bool(key[1]), key), reverse=True):
            node = self.nodes[key]
            if node['path']:
                parent = self.nodes[(node['source_id'], node['path'].rpartition('/')[0])]
                parent['photo_count'] += node['photo_count']
                if node['photo_count']:
                    parent['children'].append(key)
                    parent['first_date'] = min(value for value in (parent['first_date'], node['first_date']) if value)
                    parent['last_date'] = max(parent['last_date'], node['last_date'])
                    parent['covers'] = sorted(parent['covers'] + node['covers'], key=lambda cover: (cover['timeline_at'], cover['id']), reverse=True)[:3]
            date = named_date(node['folder_name'])
            node['date'] = date.isoformat()[:10] if date else node['last_date']
            node['date_source'] = 'folder' if date else 'photos'
            node['kind'] = 'year' if node['year'] else 'collection' if node['children'] else 'album'

        assets = {}
        for row in db.execute('SELECT * FROM album_assets'):
            assets.setdefault((row['source_id'], row['asset_id']), []).append((row['folder'], json.loads(row['payload'])))
        for row in db.execute('SELECT * FROM album_manifests'):
            node = self.nodes.get((row['source_id'], row['folder']))
            if node is None:
                continue
            data = json.loads(row['payload']) if row['payload'] else {}
            node['name'] = data.get('title') or node['name']
            node['description'] = data.get('description', '')
            node['album_id'] = data.get('album_id')
            node['metadata_error'] = row['error']
            node['custom_cover'] = resolve_cover(db, row['source_id'], row['folder'], data.get('cover'), assets)
            node['cover_missing'] = bool(data.get('cover') and not node['custom_cover'])

    def ensure(self, source_id, path):
        key = (source_id, path)
        if key not in self.nodes:
            source = self.sources[source_id]
            name = path.rsplit('/', 1)[-1] if path else source['name']
            root_name = source['root'].replace('\\', '/').rstrip('/').rsplit('/', 1)[-1]
            self.nodes[key] = {'source_id': source_id, 'source_name': source['name'], 'source_state': source['state'],
                'path': path, 'name': name, 'folder_name': name if path else root_name, 'direct_first_date': '', 'direct_last_date': '', 'year': folder_year(name if path else root_name),
                'description': '', 'album_id': None, 'custom_cover': None, 'cover_missing': False, 'metadata_error': '', 'children': [], 'photo_count': 0, 'direct_count': 0, 'first_date': '', 'last_date': '', 'covers': [], 'direct_covers': []}
            current = path
            while current:
                current = current.rpartition('/')[0]
                if (source_id, current) not in self.nodes:
                    self.ensure(source_id, current)
        return self.nodes[key]

    def card(self, key, direct=False):
        node = self.nodes[key]
        fields = ('source_id', 'source_name', 'source_state', 'path', 'name', 'year', 'kind', 'date', 'date_source', 'first_date', 'last_date', 'photo_count', 'direct_count', 'description', 'album_id', 'cover_missing', 'metadata_error')
        result = {field: node[field] for field in fields}
        result['direct'] = direct
        result['covers'] = [cover['id'] for cover in node['direct_covers']] if direct else [cover['id'] for cover in node['covers']]
        result['child_count'] = len(self.expand(node['children']))
        if direct:
            result.update(kind='album', photo_count=node['direct_count'], child_count=0, first_date=node['direct_first_date'], last_date=node['direct_last_date'])
            result['name'] = node['name'] + (' · 本目录照片' if node['children'] or node['year'] else '')
            result['date'] = node['direct_covers'][0]['timeline_at'][:10] if node['direct_covers'] else ''
            result['date_source'] = 'photos'
            if not node['children'] and not node['year']:
                result['date'], result['date_source'] = node['date'], node['date_source']
        custom = node['custom_cover']
        result['custom_cover'] = bool(custom and (not direct or custom['folder'] == node['path']))
        if result['custom_cover']:
            result['covers'] = [custom['id']]
        return result

    def expand(self, keys):
        result, pending = [], list(keys)
        while pending:
            key = pending.pop()
            node = self.nodes[key]
            if not node['photo_count']:
                continue
            if node['year']:
                pending.extend(node['children'])
                if node['direct_count']:
                    result.append((key, True))
            else:
                result.append((key, False))
        return result

    def listing(self, source_id='', parent=None, mode='events', query='', offset=0):
        roots = [(source_id, '')] if source_id else [(ident, '') for ident in self.sources]
        parent_key = (source_id, parent) if parent is not None else None
        parent_node = self.nodes[parent_key] if parent_key else None
        containers = [parent_key] if parent_key else roots
        candidates = []
        for key in containers:
            node = self.nodes[key]
            if not parent_key and mode == 'years' and node['year'] and node['photo_count']:
                candidates.append((key, False))
                continue
            candidates.extend(self.expand(node['children']) if mode == 'events' else [(child, False) for child in node['children']])
            if not parent_key and node['direct_count']:
                candidates.append((key, True))
        if query:
            candidates = []
            for key, node in self.nodes.items():
                if source_id and key[0] != source_id:
                    continue
                if parent is not None and (key[1] == parent or (parent and not key[1].startswith(parent + '/'))):
                    continue
                if not node['photo_count'] or (node['year'] and mode == 'events' and not node['direct_count']):
                    continue
                if not key[1] and not node['direct_count']:
                    continue
                if query.casefold() in node['name'].casefold():
                    candidates.append((key, not key[1] or bool(node['year'] and mode == 'events')))
        cards = [self.card(key, direct) for key, direct in candidates]
        cards.sort(key=lambda card: (card['source_id'], card['path'], card['direct']))
        cards.sort(key=lambda card: card['date'], reverse=True)
        breadcrumbs = []
        if parent_key:
            parts = parent.split('/') if parent else []
            for path in ['', *['/'.join(parts[:i]) for i in range(1, len(parts) + 1)]]:
                breadcrumbs.append(self.card((source_id, path)))
        return {'items': cards[offset:offset + 60], 'total': len(cards), 'offset': offset,
            'next': offset + 60 if offset + 60 < len(cards) else None, 'revision': self.revision,
            'partial': self.partial, 'parent': self.card(parent_key) if parent_key else None,
            'breadcrumbs': breadcrumbs, 'photo_count': sum(self.nodes[key]['photo_count'] for key in containers)}
