import argparse
import os
import pathlib
import shutil
import sys

REPO=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO))
from library import Library, SourceError
from server import AlbumServer, Handler
from tools.timeline_fixture import FixtureAuth, jpeg_size


class DemoLibrary(Library):
    def _metadata_worker(self):
        while not self.stop.is_set():
            self.metadata_wake.clear()
            if not self._location_batch():
                self.metadata_wake.wait(1)

    def preview(self,ident,large=False,original=False):
        return self.photo(ident)[1]

    def directories(self,path='',offset=0):
        raise SourceError('演示只使用临时示例图片。',403)


class DemoHandler(Handler):
    def do_POST(self):
        if self.path == '/photo-album/api/album-metadata' or self.path.startswith('/photo-album/api/favorites/') or self.path.startswith('/photo-album/api/photo-metadata/'):
            return super().do_POST()
        return self.response(403,{'error':'演示只允许修改示例相册信息、照片信息与收藏。'})


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=47839);args=parser.parse_args()
    base=REPO/'.local/album-metadata-demo';root=base/'photos';root.mkdir(parents=True,exist_ok=True)
    assets=sorted((REPO/'docs/design/assets').glob('*.jpg'))
    for album,count in [('2025/2025.01.27.春节旅行/2025.01.28.河畔漫步',75),('2025/2025.01.27.春节旅行/2025.01.29.山间午后',8)]:
        folder=root/album;folder.mkdir(parents=True,exist_ok=True)
        for index in range(count):
            target=folder/f'回忆_{index+1:03}.jpg'
            if not target.exists():shutil.copy2(assets[index%len(assets)],target)
    library=DemoLibrary(root,base/'index',os.environ.get('PHOTO_TEST_FFMPEG',sys.executable));library.scan()
    with library.db() as db:
        db.execute("UPDATE sources SET name='示例照片'")
        for row in db.execute('SELECT id,path FROM photos').fetchall():
            width,height=jpeg_size(root/row['path'])
            db.execute("UPDATE photos SET width=?,height=?,metadata_state='ready' WHERE id=?",(width,height,row['id']))
    server=AlbumServer(('127.0.0.1',args.port),library,FixtureAuth(),['127.0.0.1','localhost']);server.RequestHandlerClass=DemoHandler
    print(f'http://127.0.0.1:{args.port}/photo-album/#albums',flush=True)
    try:server.serve_forever()
    finally:library.close();server.server_close()


if __name__=='__main__':main()
