import contextlib
import hashlib
import http.client
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from album_store import AlbumStore
from library import Library, SourceError
from server import AlbumServer, BuckyAuth, BASE
from test_server import IdentityHandler, bmp


class AlbumMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base/'photos'; self.root.mkdir()
        self.folder = self.root/'2025'/'trip'/'day'; self.folder.mkdir(parents=True)
        bmp(self.folder/'IMG_0001.bmp'); bmp(self.folder/'IMG_E0001.bmp')
        bmp(self.root/'root.bmp')
        self.worker = patch.object(Library, '_metadata_worker'); self.worker.start()
        self.library = Library(self.root, self.base/'data', sys.executable)
        self.library.scan()
        self.source = self.library.sources()[0]['id']
        self.photo = self.library.photos('2025/trip/day', '', 0, 'timeline', self.source)['items'][0]['id']
        self.before = {p:(p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).digest()) for p in self.root.rglob('*.bmp')}

    def tearDown(self):
        self.library.close(); self.worker.stop(); self.temp.cleanup()

    def save(self, path='2025/trip/day', **changes):
        current = self.library.album_metadata(self.source,path)
        return self.library.save_album_metadata(self.source,path,current['revision'],changes)

    def test_browsing_never_creates_metadata(self):
        result = self.library.album_metadata(self.source, '2025/trip/day')
        self.assertEqual(result['revision'], 'missing')
        self.assertFalse(list(self.root.rglob('.album')))

    def test_save_title_description_cover_and_preserve_originals(self):
        result=self.save(title='旅行第一天',description='第一行\n第二行',cover_photo_id=self.photo)
        manifest=self.folder/'.album'/'album.json'
        content=json.loads(manifest.read_text(encoding='utf-8'))
        self.assertEqual(content['title'],'旅行第一天'); self.assertEqual(result['cover_photo_id'],self.photo)
        self.assertEqual(content['cover']['path_hint'],'IMG_E0001.bmp')
        assets=list((self.folder/'.album/items').glob('*.json')); self.assertEqual(len(assets),1)
        asset=json.loads(assets[0].read_text(encoding='utf-8')); self.assertEqual(len(asset['files']),2)
        self.assertNotIn(self.source,manifest.read_text(encoding='utf-8'))
        self.assertFalse((self.folder/'.album/.write.lock').exists())
        self.assertEqual(self.before,{p:(p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).digest()) for p in self.before})
        card=self.library.album_view(self.source,parent='2025/trip')['items'][0]
        self.assertEqual((card['name'],card['description'],card['covers']),('旅行第一天','第一行\n第二行',[self.photo]))
        self.assertEqual(self.library.album_view(query='旅行第一天')['total'],1)

    def test_collection_cover_from_descendant_and_return_to_automatic(self):
        result=self.save('2025/trip',title='全家旅行',cover_photo_id=self.photo)
        self.assertEqual(result['cover']['path_hint'],'day/IMG_E0001.bmp')
        card=self.library.album_view(self.source,query='全家旅行')['items'][0]
        self.assertEqual(card['covers'],[self.photo]); self.assertTrue(card['custom_cover'])
        cleared=self.save('2025/trip',cover_photo_id=None)
        self.assertIsNone(cleared['cover'])
        self.assertEqual(len(list((self.folder/'.album/items').glob('*.json'))),1)

    def test_external_null_cover_is_readable_and_editable(self):
        self.save(title='portable')
        manifest = self.folder/'.album/album.json'
        data = json.loads(manifest.read_text(encoding='utf-8'))
        data['cover'] = None
        manifest.write_text(json.dumps(data), encoding='utf-8')
        result = self.library.album_metadata(self.source, '2025/trip/day')
        self.assertIsNone(result['cover'])
        self.assertFalse(result['cover_missing'])
        self.assertEqual(self.save(description='edited')['description'], 'edited')

    def test_same_asset_is_reused_by_multiple_album_covers(self):
        first=self.save(cover_photo_id=self.photo)
        second=self.save('2025/trip',cover_photo_id=self.photo)
        self.assertEqual(first['cover']['asset_id'],second['cover']['asset_id'])
        self.assertEqual(len(list((self.folder/'.album/items').glob('*.json'))),1)

    def test_external_fields_preserved_and_stale_revision_rejected(self):
        old=self.save(title='old',cover_photo_id=self.photo)
        manifest=self.folder/'.album/album.json'
        data=json.loads(manifest.read_text(encoding='utf-8')); data['extensions']={'other-app':{'order':[1,2]}};data['title']='external'
        manifest.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaises(SourceError) as error:
            self.library.save_album_metadata(self.source,'2025/trip/day',old['revision'],{'title':'overwrite'})
        self.assertEqual(error.exception.status,409); self.assertEqual(json.loads(manifest.read_text())['title'],'external')
        self.save(description='new description')
        self.assertEqual(json.loads(manifest.read_text(encoding='utf-8'))['extensions'],data['extensions'])

    def test_readonly_error_and_lock_conflict_do_not_report_success(self):
        with patch('album_store.os.replace',side_effect=PermissionError('read only')):
            with self.assertRaises(PermissionError): self.save(title='will fail')
        self.assertFalse((self.folder/'.album/album.json').exists())
        self.assertFalse(list((self.folder/'.album').glob('*.tmp')))
        lock=self.folder/'.album/.write.lock';lock.write_text('another writer')
        with self.assertRaises(SourceError) as error: self.save(title='conflict')
        self.assertEqual(error.exception.status,409);self.assertEqual(lock.read_text(),'another writer')

    def test_corrupt_and_future_manifest_never_overwritten(self):
        self.save(title='saved')
        manifest=self.folder/'.album/album.json'
        for raw in ['{broken', '{"extension":NaN}', '['*2000+']'*2000, json.dumps({'schema_version':2,'album_id':'future'}), '{"schema_version":1,"schema_version":1}']:
            manifest.write_text(raw,encoding='utf-8')
            view=self.library.album_metadata(self.source,'2025/trip/day');self.assertTrue(view['metadata_error'])
            with self.assertRaises(SourceError):
                self.library.save_album_metadata(self.source,'2025/trip/day',view['revision'],{'title':'overwrite'})
            self.assertEqual(manifest.read_text(encoding='utf-8'),raw)

    def test_clear_index_and_copy_to_new_root_restore_metadata(self):
        original=self.save('2025/trip',title='持久相册',description='随目录保存',cover_photo_id=self.photo)
        copied=self.base/'copied';shutil.copytree(self.root,copied)
        other=Library(copied,self.base/'empty-index',sys.executable)
        try:
            other.scan();source=other.sources()[0]['id']
            restored=other.album_metadata(source,'2025/trip')
            self.assertNotEqual(source,self.source);self.assertNotEqual(restored['cover_photo_id'],self.photo)
            self.assertEqual(restored['album_id'],original['album_id']);self.assertEqual(restored['cover'],original['cover'])
            self.assertEqual(restored['title'],'持久相册');self.assertEqual(restored['description'],'随目录保存')
            self.assertFalse(restored['cover_missing'])
        finally:other.close()

    def test_child_directory_rename_resolves_identity_and_missing_cover_falls_back(self):
        saved=self.save('2025/trip',cover_photo_id=self.photo)
        moved=self.folder.with_name('renamed');self.folder.rename(moved)
        self.library.scan()
        card=self.library.album_view(self.source,parent='2025/trip')['parent']
        self.assertTrue(card['custom_cover']);self.assertNotEqual(card['covers'],[self.photo])
        for photo in moved.glob('*.bmp'):photo.unlink()
        self.library.scan()
        after=self.library.album_metadata(self.source,'2025/trip')
        self.assertEqual(after['cover'],saved['cover']);self.assertTrue(after['cover_missing'])

    def test_source_removal_keeps_portable_files(self):
        self.save(title='preserved',cover_photo_id=self.photo)
        files={p:p.read_bytes() for p in self.root.rglob('*.json')}
        self.library.remove_source(self.source)
        self.assertEqual(files,{p:p.read_bytes() for p in files})

    def test_path_escape_cross_album_and_cross_source_rejected(self):
        for path in ['../outside','2025/../trip','/absolute','2025\\trip','.album']:
            with self.assertRaises(SourceError):self.library.album_metadata(self.source,path)
        root_photo=self.library.photos('', '', 0, 'timeline', self.source,direct=True)['items'][0]['id']
        with self.assertRaises(SourceError) as error:self.save(cover_photo_id=root_photo)
        self.assertEqual(error.exception.status,403)
        other=self.base/'other';other.mkdir();bmp(other/'other.bmp')
        added=self.library.add_source(str(other),'other');self.library.scan(added['id'])
        other_id=self.library.photos('','',0,'timeline',added['id'])['items'][0]['id']
        with self.assertRaises(SourceError):self.save(cover_photo_id=other_id)

    def test_metadata_directory_link_never_written(self):
        outside=self.base/'outside';outside.mkdir()
        metadata=self.folder/'.album'
        with patch('album_store.linked',side_effect=lambda path:Path(path)==metadata):
            result=self.library.album_metadata(self.source,'2025/trip/day');self.assertTrue(result['metadata_error'])
            with self.assertRaises(SourceError):self.save(title='linked')
        self.assertFalse(metadata.exists());self.assertFalse(list(outside.iterdir()))

    def test_v5_migration_backs_up_without_writing_photo_directories(self):
        data=self.library.data;self.library.close()
        with contextlib.closing(sqlite3.connect(data/'library.sqlite')) as db:
            db.execute('DROP TABLE album_manifests');db.execute('DROP TABLE album_assets');db.execute("UPDATE settings SET value='5' WHERE key='schema_version'");db.commit()
        self.library=Library(None,data,sys.executable)
        with contextlib.closing(sqlite3.connect(data/'library-v5-backup.sqlite')) as db:
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0],'5')
        self.assertFalse(list(self.root.rglob('.album')))

    def test_http_owner_origin_and_payload_guards(self):
        identity=ThreadingHTTPServer(('127.0.0.1',0),IdentityHandler)
        threading.Thread(target=identity.serve_forever,daemon=True).start()
        server=AlbumServer(('127.0.0.1',0),self.library,BuckyAuth('owner',f'http://127.0.0.1:{identity.server_port}/kapi/control-panel'),['127.0.0.1'])
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def request(token='owner',method='POST',headers=None,changes=None):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port)
            values={'Authorization':'Bearer '+token,'Content-Type':'application/json'};values.update(headers or {})
            payload={'source':self.source,'path':'2025/trip/day','revision':'missing','changes':changes or {'title':'HTTP title'}}
            query=f'?source={self.source}&path=2025/trip/day' if method=='GET' else ''
            conn.request(method,BASE+'api/album-metadata'+query,json.dumps(payload),values)
            response=conn.getresponse();body=response.read();status=response.status;conn.close();return status,body
        try:
            for token in ['','other','restricted']:
                self.assertEqual(request(token)[0],401);self.assertEqual(request(token,method='GET')[0],401)
            self.assertEqual(request(headers={'Origin':'https://attacker.invalid'})[0],403)
            self.assertEqual(request(headers={'Sec-Fetch-Site':'cross-site'})[0],403)
            self.assertEqual(request(changes={'unknown':True})[0],400)
            status,body=request(changes={'title':'HTTP title','description':'中'*4000});self.assertEqual(status,200,body)
            self.assertEqual(request()[0],409)
            self.assertEqual(json.loads(request(method='GET')[1])['title'],'HTTP title')
        finally:server.shutdown();server.server_close();identity.shutdown();identity.server_close()


if __name__=='__main__':unittest.main()
