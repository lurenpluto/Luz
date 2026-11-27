import contextlib
import concurrent.futures
import hashlib
import http.client
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from library import Library, SourceError
from server import AlbumServer, BuckyAuth, BASE
from test_server import IdentityHandler, bmp
from tools.album_fixture import seed_albums, A, B, TRIP


class FavoriteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.library = Library(None, Path(self.temp.name)/'index', sys.executable)
        seed_albums(self.library)
        with self.library.db() as db:
            for row in db.execute('SELECT p.*,s.root FROM photos p JOIN sources s ON s.id=p.source_id').fetchall():
                path=Path(row['root'])/row['path'];path.parent.mkdir(parents=True,exist_ok=True);bmp(path)
                stat=path.stat();db.execute('UPDATE photos SET size=?,mtime=? WHERE id=?',(stat.st_size,stat.st_mtime_ns,row['id']))
        self.ident = f'{1:032x}'

    def tearDown(self):
        self.library.close(); self.temp.cleanup()

    def test_persistence_idempotence_and_separate_revision(self):
        before = self.library.photos('', '', 0, 'timeline')['revision']
        first = self.library.favorite(self.ident, True)
        again = self.library.favorite(self.ident, True)
        self.assertEqual(first, again)
        self.assertEqual((first['favorite_total'], first['source_favorite_total']), (1,1))
        self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertEqual(self.library.photos('', '', 0, 'timeline')['revision'],before)
        self.assertTrue(self.library.photos('', '', 0, 'timeline', favorites=True)['items'][0]['favorite'])
        data = self.library.data; self.library.close()
        self.library = Library(None,data,sys.executable)
        self.assertTrue(self.library.favorite(self.ident)['favorite'])
        cleared = self.library.favorite(self.ident,False)
        self.assertNotEqual(cleared['favorites_revision'],first['favorites_revision'])
        self.assertEqual(self.library.favorite(self.ident,False),cleared)

    def test_favorite_reads_for_identity_but_never_changes_original(self):
        row,path=self.library.photo(self.ident)
        stat=path.stat();digest=hashlib.sha256(path.read_bytes()).digest()
        self.library.favorite(self.ident,True)
        self.assertTrue(self.library.favorite(self.ident)['favorite'])
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(),digest)
        self.assertEqual(path.stat().st_mtime_ns,stat.st_mtime_ns)

    def test_source_and_photo_removal_cascade_only_luz_records(self):
        self.library.favorite(self.ident,True)
        other = f'{18:032x}'; self.library.favorite(other,True)
        self.library.remove_source(B)
        self.assertEqual(self.library.status()['favorite_total'],1)
        with self.library.db() as db: db.execute('DELETE FROM photos WHERE id=?',(self.ident,))
        self.assertEqual(self.library.status()['favorite_total'],0)
        with self.assertRaises(SourceError) as caught: self.library.favorite(self.ident,True)
        self.assertEqual(caught.exception.status,404)

    def test_scoped_filters_and_months_use_only_favorites(self):
        for index in [1,18,22,34,39]: self.library.favorite(f'{index:032x}',True)
        self.assertEqual(self.library.photos('', '', 0, 'timeline',favorites=True)['total'],5)
        self.assertEqual(self.library.photos('', '', 0, 'timeline',B,favorites=True)['total'],1)
        self.assertEqual(self.library.photos(TRIP, '', 0, 'timeline',A,favorites=True)['total'],2)
        self.assertEqual(self.library.photos(TRIP, '', 0, 'timeline',A,direct=True,favorites=True)['total'],1)
        self.assertEqual(self.library.photos('', 'DSC_0034', 0, 'timeline',A,favorites=True)['total'],1)
        self.assertEqual(self.library.photos('', '', 0, 'timeline',A,'2025','01',favorites=True)['total'],2)
        self.assertEqual(self.library.timeline(source_id=A,favorites=True)['total'],4)

    def test_paginated_favorites_pin_revision_and_anchor(self):
        with self.library.db() as db:
            for index in range(125):
                ident=f'{index+1000:032x}'; name=f'{index}.jpg'
                db.execute("INSERT INTO photos(id,source_id,path,folder,name,size,mtime,generation,timeline_at,photo_date,metadata_state) VALUES (?,?,?,'',?,1,1,'test','2025-01-01','2025-01-01','ready')",(ident,A,name,name))
                db.execute('INSERT INTO favorites VALUES (?,1)',(ident,))
        first = self.library.photos('', '', 0, 'timeline',favorites=True)
        second = self.library.photos('', '', 60, 'timeline',revision=first['revision'],favorites=True)
        self.assertEqual(len(first['items']),60)
        self.assertFalse({p['id'] for p in first['items']} & {p['id'] for p in second['items']})
        target=second['items'][4]['id']
        anchored=self.library.photos('', '', 0, 'timeline',anchor=target,favorites=True)
        self.assertEqual(anchored['anchor_offset'],64)
        row=self.library.photo_row(target);path=Path(self.library.source(A)['root'])/row['path'];bmp(path)
        self.library.favorite(target,False)
        with self.assertRaises(SourceError) as caught: self.library.photos('', '', 120, 'timeline',revision=first['revision'],favorites=True)
        self.assertEqual(caught.exception.status,409)
        self.assertIsNone(self.library.photos('', '', 0, 'timeline',anchor=target,favorites=True)['anchor_offset'])

    def test_v3_upgrade_backs_up_and_preserves_ids(self):
        data=self.library.data; self.library.close()
        with contextlib.closing(sqlite3.connect(data/'library.sqlite')) as db, db:
            db.execute('DROP TABLE favorites'); db.execute("DELETE FROM settings WHERE key='favorites_revision'")
            db.execute("UPDATE settings SET value='3' WHERE key='schema_version'")
        self.library=Library(None,data,sys.executable)
        self.assertEqual(self.library.status()['total'],43)
        self.assertFalse(self.library.favorite(self.ident)['favorite'])
        with contextlib.closing(sqlite3.connect(data/'library-v3-backup.sqlite')) as db:
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0],'3')
            self.assertEqual(db.execute('SELECT count(*) FROM photos').fetchone()[0],43)

    def test_concurrent_repeated_saves_have_one_effect(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:self.library.favorite(self.ident,True),range(8)))
        self.assertEqual({r['favorites_revision'] for r in results},{'1'})
        self.assertEqual(self.library.status()['favorite_total'],1)
        for value in ['true',1,[],{}]:
            with self.assertRaises(SourceError): self.library.favorite(self.ident,value)

    def test_http_identity_origin_payload_and_read_only_boundaries(self):
        identity=ThreadingHTTPServer(('127.0.0.1',0),IdentityHandler)
        threading.Thread(target=identity.serve_forever,daemon=True).start()
        auth=BuckyAuth('owner',f'http://127.0.0.1:{identity.server_port}/kapi/control-panel')
        server=AlbumServer(('127.0.0.1',0),self.library,auth,['127.0.0.1'])
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def request(method='POST',body=None,token='owner',headers=None,path=None):
            connection=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            combined={'Authorization':'Bearer '+token,'Content-Type':'application/json'};combined.update(headers or {})
            connection.request(method,BASE+(path or 'api/favorites/'+self.ident),json.dumps({'favorite':True,'revision':'missing'} if body is None else body) if method!='GET' else None,combined)
            response=connection.getresponse();status,data=response.status,response.read();connection.close();return status,data
        try:
            for token in ['','invalid','other','restricted']:
                self.assertEqual(request(token=token)[0],401)
                self.assertEqual(request('GET',token=token)[0],401)
            for headers in [{'Origin':'https://evil.example'},{'Sec-Fetch-Site':'cross-site'},{'Authorization':'','Cookie':'buckyos_session_token=owner'}]:
                self.assertEqual(request(headers=headers)[0],403)
            for body in [{},{'favorite':'true'},{'favorite':1},{'favorite':None},{'favorite':True,'path':'elsewhere'}]: self.assertEqual(request(body=body)[0],400)
            self.assertEqual(request(headers={'Content-Type':'text/plain'})[0],415)
            self.assertEqual(request(headers={'Origin':f'http://127.0.0.1:{server.server_port}'})[0],200)
            self.assertEqual(request()[0],409)
            self.assertTrue(json.loads(request('GET')[1])['favorite'])
            self.assertEqual(json.loads(request('GET',path='api/photos?favorites=1')[1])['total'],1)
            self.assertEqual(json.loads(request('GET',path='api/timeline?favorites=1')[1])['total'],1)
            self.assertEqual(request('PUT')[0],405)
            self.assertEqual(request(path='original/'+self.ident)[0],405)
        finally:
            server.shutdown();server.server_close();identity.shutdown();identity.server_close()


if __name__=='__main__':unittest.main()
