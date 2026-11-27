import argparse
import pathlib
import json
import tempfile
import time
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from server import AlbumServer, Handler
from tools.timeline_fixture import FixtureAuth, FixtureLibrary, jpeg_size, seed

A, B = 'a' * 32, 'b' * 32
YEAR = '我的照片2025'
TRIP = YEAR + '/2025.01.27.春节.泰国之行'
GARDEN = YEAR + '/2025.01.08.周三.荷兰花卉小镇'
GROUPS = [
    (A, '', '2024-07-01', 2),
    (A, '我的照片2026/2026.06.15.济南之行.泉城印象', '2026-06-15', 6),
    (A, '我的照片2026/2026.06.12.周五.美术馆', '2026-06-12', 4),
    (A, '我的照片2026/2026.06.05.大南山晚霞', '2026-06-05', 5),
    (B, '2026.06.02.在家的日子', '2026-06-02', 4),
    (A, TRIP + '/2025.01.27.曼谷', '2025-01-27', 4),
    (A, TRIP + '/2025.01.30.清迈', '2025-01-30', 4),
    (A, TRIP + '/2025.02.02.海岛', '2025-02-02', 4),
    (A, TRIP, '2025-01-28', 2),
    (A, GARDEN, '2025-01-08', 3),
    (A, YEAR, '2025-08-01', 1),
    (A, '我的照片2024/2024.10.05.秋日山行', '2024-10-05', 4),
]


def seed_albums(library):
    with library.db() as db:
        if db.execute("SELECT value FROM settings WHERE key='album_fixture'").fetchone():
            return
        for ident, name in [(A, '我的照片'), (B, '家庭相册')]:
            db.execute("INSERT INTO sources(id,name,root,recursive,state,revision) VALUES (?,?,?,1,'ready',1)", (ident, name, str(library.data / name)))
        assets = sorted((REPO / 'docs/design/assets').glob('*.jpg'))
        dimensions = [jpeg_size(path) for path in assets]
        index, folders = 0, {(A, YEAR + '/空文件夹')}
        for source, folder, day, count in GROUPS:
            parent = folder
            while parent:
                folders.add((source, parent)); parent = parent.rpartition('/')[0]
            for _ in range(count):
                index += 1
                name = f'DSC_{index:04}.jpg'
                width, height = dimensions[index % len(dimensions)]
                db.execute('''INSERT INTO photos(id,source_id,path,folder,name,size,mtime,generation,timeline_at,photo_date,
                    date_source,date_precision,width,height,metadata_state) VALUES (?,?,?,?,?,?,1,'demo',?,?,'exif','second',?,?,'ready')''',
                    (f'{index:032x}', source, (folder+'/' if folder else '')+name, folder, name, 125000, day+f'T12:30:{index:02}', day, width, height))
        for source, path in folders:
            db.execute('INSERT INTO folders VALUES (?,?,?,?,?)', (source, path, path.rpartition('/')[0], path.rsplit('/',1)[-1], 'demo'))
        db.execute("INSERT INTO settings VALUES ('album_fixture','1')")


class DemoHandler(Handler):
    def do_POST(self):
        if self.path.startswith("/photo-album/api/favorites/"):
            return super().do_POST()
        self.response(403, {'error': '相册演示只允许读取。'})


def benchmark():
    with tempfile.TemporaryDirectory(prefix='luz-album-benchmark-') as directory:
        library=FixtureLibrary(None,pathlib.Path(directory),sys.executable)
        seed(library,100000)
        start=time.perf_counter(); first=library.album_view(); cold=(time.perf_counter()-start)*1000
        start=time.perf_counter(); second=library.album_view(offset=60,revision=first['revision']); warm=(time.perf_counter()-start)*1000
        start=time.perf_counter(); last=library.album_view(offset=first['total']//60*60,revision=first['revision']); deep=(time.perf_counter()-start)*1000
        print(json.dumps({'photos':100000,'albums':first['total'],'first_ms':round(cold,2),'cached_ms':round(warm,2),'last_page_ms':round(deep,2),'page_cards':len(first['items']),'payload_bytes':len(json.dumps(first).encode()),'last_cards':len(last['items'])}))
        library.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=47838)
    parser.add_argument('--benchmark', action='store_true')
    args = parser.parse_args()
    if args.benchmark:
        return benchmark()
    library = FixtureLibrary(None, REPO / '.local' / 'album-demo', sys.executable)
    seed_albums(library)
    server = AlbumServer(('127.0.0.1', args.port), library, FixtureAuth(), ['127.0.0.1', 'localhost'])
    server.RequestHandlerClass = DemoHandler
    print(f'http://127.0.0.1:{args.port}/photo-album/#albums', flush=True)
    try:
        server.serve_forever()
    finally:
        library.close(); server.server_close()


if __name__ == '__main__':
    main()
