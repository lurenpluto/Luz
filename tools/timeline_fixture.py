import argparse
import datetime as dt
import json
import pathlib
import sys
import struct
import time

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from library import Library, SourceError
from server import AlbumServer, Handler, WEB


def jpeg_size(path):
    data = path.read_bytes()
    offset = 2
    while offset < len(data):
        marker = data[offset+1]
        length = struct.unpack('>H', data[offset+2:offset+4])[0]
        if marker in (0xc0,0xc1,0xc2):
            height,width = struct.unpack('>HH', data[offset+5:offset+9])
            return width,height
        offset += 2+length
    raise ValueError('JPEG dimensions missing')


def seed(library, count):
    with library.db() as db:
        if db.execute("SELECT value FROM settings WHERE key='fixture_version'").fetchone() and db.execute('SELECT count(*) FROM photos').fetchone()[0] == count:
            return
        db.execute('DELETE FROM sources')
        for ident, name in [('a' * 32, '旅行记忆'), ('b' * 32, '生活片段')]:
            db.execute("INSERT INTO sources(id,name,root,recursive,state,revision) VALUES (?,?,?,1,'ready',1)",
                       (ident, name, str(library.data / name)))
        assets = sorted((REPO / 'docs/design/assets').glob('*.jpg'))
        dimensions = [jpeg_size(path) for path in assets]
        rows = []
        for index in range(count):
            day = (dt.date(2026, 11, 26) - dt.timedelta(days=index // 37)).isoformat()
            folder = day[:4] + '/' + day + '.回忆'
            name = f'DSC_{index:06}.jpg'
            width, height = dimensions[(index+1) % len(dimensions)]
            rows.append((f'{index+1:032x}', ('b' if index % 4 == 0 else 'a') * 32, folder+'/'+name, folder, name,
                         125000, 1, 'fixture', day+f'T12:30:{59 - (index % 37)//2:02}', day, 'exif', 'second', width, height, 'ready'))
        db.executemany('''INSERT INTO photos(id,source_id,path,folder,name,size,mtime,generation,timeline_at,photo_date,
            date_source,date_precision,width,height,metadata_state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', rows)
        db.execute("INSERT OR REPLACE INTO settings VALUES ('fixture_version','2')")


class FixtureLibrary(Library):
    def favorite(self, ident, value=None, revision=None):
        if value is not None:
            row = self.photo_row(ident)
            path = pathlib.Path(self.source(row['source_id'])['root']) / row['path']
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                assets = sorted((REPO / 'docs/design/assets').glob('*.jpg'))
                path.write_bytes(assets[int(ident,16) % len(assets)].read_bytes())
        return super().favorite(ident,value,revision)

    def _directory(self, value):
        raise SourceError('性能演示不接受真实照片目录。')

    def directories(self, path='', offset=0):
        raise SourceError('性能演示不访问磁盘目录。')

    def request_scan(self, ident):
        raise SourceError('性能演示不扫描真实目录。')

    def preview(self, ident, full=False, original=False):
        assets = sorted((REPO / 'docs/design/assets').glob('*.jpg'))
        return assets[int(ident, 16) % len(assets)]

    def photo(self, ident):
        return self.photo_row(ident), self.preview(ident)


class FixtureAuth:
    def allowed(self, token):
        return True


PROBE = '''<script>
const metrics={opens:[],renders:0,maxRender:0,maxCards:0,maxCache:0,longTasks:0,maxLongTask:0,firstCards:0};
const originalStart=LuzTimeline.prototype.start;
LuzTimeline.prototype.start=async function(scope,preserve){const anchor=preserve&&this.active?this.anchor():null;await originalStart.call(this,scope,preserve);if(anchor){const card=document.querySelector('[data-photo-id="'+anchor.id+'"]');metrics.anchor={id:anchor.id,expected:anchor.delta,actual:card?.getBoundingClientRect().top}}};
const originalOpen=LuzTimeline.prototype.open;
LuzTimeline.prototype.open=async function(index){const before=scrollY;const result=await originalOpen.call(this,index);metrics.opens.push({before,after:scrollY,saved:this.returnScroll});return result};
const originalRender=LuzTimeline.prototype.render;
LuzTimeline.prototype.render=function(){const t=performance.now();originalRender.call(this);metrics.renders++;metrics.maxRender=Math.max(metrics.maxRender,performance.now()-t);metrics.maxCards=Math.max(metrics.maxCards,document.querySelectorAll('.timeline-photo').length);metrics.maxCache=Math.max(metrics.maxCache,Number(document.getElementById('grid').dataset.cachedPhotos)||0);if(!metrics.firstCards&&metrics.maxCards)metrics.firstCards=performance.now();document.getElementById('fixture-metrics').textContent=JSON.stringify(metrics)};
new PerformanceObserver(list=>{for(const e of list.getEntries()){metrics.longTasks++;metrics.maxLongTask=Math.max(metrics.maxLongTask,e.duration)}}).observe({type:'longtask',buffered:true});
document.getElementById('fixture-update').onclick=async()=>{await fetch('/__fixture__/reindex',{method:'POST'});await refreshStatus()};
</script>'''


class FixtureHandler(Handler):
    def do_GET(self):
        if self.path == '/__fixture__/probe.js':
            return self.response(200, PROBE.removeprefix('<script>').removesuffix('</script>').encode(), 'text/javascript')
        if self.path == '/__fixture__/probe.css':
            return self.response(200, b'#fixture-panel{position:fixed;bottom:4px;left:6px;z-index:40;background:white;border:1px solid #ddd;max-width:230px;font-size:11px}', 'text/css')
        if self.path.split('?')[0] == '/photo-album/':
            html = (WEB/'index.html').read_text(encoding='utf-8')
            panel = '<details id="fixture-panel"><summary>十万图库测试 · 合成数据</summary><output id="fixture-metrics"></output><button id="fixture-update">模拟日期回填</button></details>'
            return self.response(200, html.replace('</body>', panel+'<link rel="stylesheet" href="/__fixture__/probe.css"><script src="/__fixture__/probe.js"></script></body>').encode(), 'text/html; charset=utf-8')
        start = time.perf_counter()
        super().do_GET()
        if '/api/photos' in self.path or '/api/timeline' in self.path:
            print(json.dumps({'path': self.path, 'ms': round((time.perf_counter()-start)*1000, 2)}), flush=True)

    def do_POST(self):
        if self.path.startswith('/photo-album/api/favorites/'):
            return super().do_POST()
        if self.path == '/__fixture__/reindex':
            with self.server.library.db() as db:
                db.execute("UPDATE photos SET timeline_at='2026-11-27T12:00:00',photo_date='2026-11-27' WHERE id IN (SELECT id FROM photos ORDER BY id DESC LIMIT 10)")
                db.execute('UPDATE sources SET revision=revision+1')
            return self.response(200, {'ok': True})
        return self.response(403, {'error': '性能演示只允许读取。'})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--count', type=int, default=100000)
    parser.add_argument('--port', type=int, default=47837)
    args = parser.parse_args()
    if not 1 <= args.count <= 200000:
        parser.error('count must be between 1 and 200000')
    library = FixtureLibrary(None, REPO/'.local'/f'timeline-{args.count}', sys.executable)
    seed(library, args.count)
    server = AlbumServer(('127.0.0.1',args.port), library, FixtureAuth(), ['127.0.0.1','localhost'])
    server.RequestHandlerClass = FixtureHandler
    print(f'http://127.0.0.1:{args.port}/photo-album/ ({args.count} synthetic records)', flush=True)
    try:
        server.serve_forever()
    finally:
        library.close()
        server.server_close()


if __name__ == '__main__':
    main()
