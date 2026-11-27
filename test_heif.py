import hashlib
import http.client
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

from library import Library
from metadata import MetadataError, parse_probe, read_metadata
from server import AlbumServer, BuckyAuth
from test_server import IdentityHandler


def group(width=4032, height=3024, primary=True, rotation=0):
    return {'type': 'Tile Grid', 'disposition': {'default': int(primary)}, 'components': [
        {'width': width, 'height': height, 'side_data_list': [{'rotation': rotation}]}]}


def seed(library, path, ident='b'*32):
    stat = path.stat()
    with library.db() as db:
        db.execute("INSERT OR IGNORE INTO sources(id,name,root,recursive,state,revision) VALUES (?, 'test', ?, 1, 'ready', 1)", ('a'*32, str(path.parent)))
        db.execute("INSERT INTO photos(id,source_id,path,folder,name,size,mtime,generation,width,height,metadata_state) VALUES (?,?,?,'',?,?,?,'test',512,512,'ready')",
                   (ident, 'a'*32, path.name, path.name, stat.st_size, stat.st_mtime_ns))
    return ident


class HeifTests(unittest.TestCase):
    def test_tile_grid_dimensions_replace_single_tile_dimensions(self):
        result = parse_probe({'frames': [{'width': 512, 'height': 512}], 'stream_groups': [group()]})
        self.assertEqual((result['width'], result['height']), (4032, 3024))

    def test_primary_group_wins_over_larger_auxiliary_image(self):
        result = parse_probe({'streams': [{'width': 512, 'height': 512}], 'stream_groups': [group(8000,6000,False), group(3000,2000)]})
        self.assertEqual((result['width'],result['height']), (3000,2000))

    def test_group_rotation_is_applied_once_and_frame_date_is_preserved(self):
        result = parse_probe({'frames': [{'width':512,'height':512,'side_data_list':[{'rotation':180}],
                             'tags': {'DateTimeOriginal':'2025:12:31 12:30:00'}}], 'stream_groups': [group(rotation=-90)]})
        self.assertEqual((result['width'],result['height'],result['rotation']), (3024,4032,270))
        self.assertEqual(result['captured_at'], '2025-12-31T12:30:00')

    def test_invalid_grid_does_not_silently_use_a_tile(self):
        with self.assertRaises(MetadataError):
            parse_probe({'frames':[{'width':512,'height':512}], 'stream_groups':[group(0,0)]})

    def test_default_single_image_wins_over_auxiliary_grid(self):
        result=parse_probe({'streams':[{'width':4000,'height':3000,'disposition':{'default':1}}],
                            'stream_groups':[group(1000,750,False)]})
        self.assertEqual((result['width'],result['height']),(4000,3000))

    def test_single_image_heif_keeps_standard_frame_dimensions(self):
        result = parse_probe({'frames':[{'width':1200,'height':800}], 'stream_groups':[]})
        self.assertEqual((result['width'],result['height']), (1200,800))

    def test_heif_cache_version_does_not_invalidate_jpeg_cache(self):
        library = Library.__new__(Library)
        row={'id':'b'*32,'name':'one.jpg','size':100,'mtime':123}
        old=hashlib.sha256(f"{row['id']}:100:123:480:v1".encode()).hexdigest()
        self.assertEqual(library._cache_key(row,480), old)
        row['name']='one.HEIC'
        self.assertNotEqual(library._cache_key(row,480),old)

    def test_existing_heif_metadata_is_requeued_once_without_losing_favorites(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(Library, '_metadata_worker'):
            root=Path(directory);image=root/'one.HEIC';image.write_bytes(b'fixture')
            jpeg=root/'two.jpg';jpeg.write_bytes(b'fixture')
            library=Library(None,root/'index',sys.executable)
            try:
                ident=seed(library,image);other=seed(library,jpeg,'c'*32);library.favorite(ident,True)
                with library.db() as db:
                    db.execute("DELETE FROM settings WHERE key='heif_metadata_version'")
            finally: library.close()
            library=Library(None,root/'index',sys.executable)
            try:
                row=library.photo_row(ident)
                self.assertEqual((row['width'],row['height'],row['metadata_state']),(None,None,'pending'))
                self.assertEqual(library.photo_row(other)['width'],512)
                self.assertTrue(library.favorite(ident)['favorite'])
                with library.db() as db:
                    db.execute("UPDATE photos SET width=4032,height=3024,metadata_state='ready' WHERE id=?",(ident,))
            finally: library.close()
            library=Library(None,root/'index',sys.executable)
            try:
                self.assertEqual(library.photo_row(ident)['width'],4032)
                self.assertEqual(library.photo_row(ident)['metadata_state'],'ready')
            finally: library.close()


class RealHeifTests(unittest.TestCase):
    def test_real_heic_thumbnail_large_preview_and_owner_auth(self):
        sample=os.environ.get('PHOTO_TEST_HEIC')
        executable=os.environ.get('PHOTO_TEST_FFMPEG') or shutil.which('ffmpeg')
        if not sample or not executable:
            self.skipTest('Set PHOTO_TEST_HEIC and PHOTO_TEST_FFMPEG for the read-only HEIC integration test')
        path=Path(sample).resolve(strict=True);ffmpeg=Path(executable);ffprobe=ffmpeg.with_name('ffprobe'+ffmpeg.suffix)
        before=(hashlib.sha256(path.read_bytes()).hexdigest(),path.stat().st_mtime_ns)
        dimensions=read_metadata(path,ffprobe,threading.Event())
        self.assertGreater(max(dimensions['width'],dimensions['height']),512)
        with tempfile.TemporaryDirectory() as directory, patch.object(Library,'_metadata_worker'):
            library=Library(None,Path(directory)/'data',ffmpeg)
            identity=ThreadingHTTPServer(('127.0.0.1',0),IdentityHandler)
            threading.Thread(target=identity.serve_forever,daemon=True).start()
            server=AlbumServer(('127.0.0.1',0),library,BuckyAuth('owner',f'http://127.0.0.1:{identity.server_port}/kapi/control-panel'),['127.0.0.1'])
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                ident=seed(library,path)
                for route,size in [('thumb',480),('preview',1920),('view-original',max(dimensions['width'],dimensions['height']))]:
                    for token in ['', 'other', 'owner']:
                        connection=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=55)
                        connection.request('GET',f'/photo-album/{route}/{ident}',headers={'Authorization':'Bearer '+token})
                        response=connection.getresponse();body=response.read();connection.close()
                        self.assertEqual(response.status,200 if token=='owner' else 401)
                        if token=='owner':
                            self.assertTrue(body.startswith(b'\xff\xd8'))
                            target=Path(directory)/(route+'.jpg');target.write_bytes(body)
                            actual=read_metadata(target,ffprobe,threading.Event())
                            ratio=min(1,size/max(dimensions['width'],dimensions['height']))
                            self.assertEqual((actual['width'],actual['height']),
                                (round(dimensions['width']*ratio),round(dimensions['height']*ratio)))
                self.assertEqual(before,(hashlib.sha256(path.read_bytes()).hexdigest(),path.stat().st_mtime_ns))
                self.assertEqual(len(list(library.cache.rglob('*.jpg'))),3)
            finally:
                server.shutdown();server.server_close();identity.shutdown();identity.server_close();library.close()


if __name__=='__main__':
    unittest.main()
