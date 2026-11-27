import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

from album_catalog import folder_year
from library import Library, SourceError
from server import AlbumServer, BuckyAuth, BASE
from test_server import IdentityHandler
from http.server import ThreadingHTTPServer
from tools.album_fixture import seed_albums, A, B, YEAR, TRIP, GARDEN


class YearTests(unittest.TestCase):
    def test_only_explicit_year_containers_are_flattened(self):
        for name in ['2025', '2025年', '我的照片2025', '照片 2025', '相册2025', 'Photos 2025', '2025 albums']:
            self.assertEqual(folder_year(name),2025,name)
        for name in ['2025.01.08.公园', '2025年泰国之行', '2025计划', '编号12025', '2025-2026', 'IMG_2025', '旅行2025']:
            self.assertIsNone(folder_year(name),name)


class AlbumTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.library=Library(None,Path(self.temp.name),sys.executable)
        seed_albums(self.library)

    def tearDown(self):
        self.library.close();self.temp.cleanup()

    def test_default_flattens_years_but_keeps_trip_and_preserves_all_photos(self):
        result=self.library.album_view()
        self.assertEqual(result['total'],9)
        self.assertEqual(sum(card['photo_count'] for card in result['items']),43)
        self.assertFalse(any(card['kind']=='year' for card in result['items']))
        trip=next(card for card in result['items'] if card['path']==TRIP)
        self.assertEqual((trip['kind'],trip['photo_count'],trip['direct_count'],trip['child_count']),('collection',14,2,3))
        self.assertFalse(any(card['path'].startswith(TRIP+'/') for card in result['items']))
        self.assertEqual([card['date'] for card in result['items']],sorted([card['date'] for card in result['items']],reverse=True))

    def test_year_view_preserves_containers_and_counts(self):
        result=self.library.album_view(mode='years')
        year=next(card for card in result['items'] if card['path']==YEAR)
        self.assertEqual((year['kind'],year['photo_count']),('year',18))
        self.assertEqual(sum(card['photo_count'] for card in result['items']),43)
        self.assertEqual(self.library.album_view(A,YEAR)['total'],2)

    def test_collection_children_and_direct_photos_are_disjoint(self):
        result=self.library.album_view(A,TRIP)
        self.assertEqual(result['total'],3)
        self.assertEqual(sum(card['photo_count'] for card in result['items']),12)
        direct=self.library.photos(TRIP,'',0,'timeline',A,direct=True)
        all_photos=self.library.photos(TRIP,'',0,'timeline',A)
        self.assertEqual((direct['total'],all_photos['total']),(2,14))
        self.assertEqual(self.library.timeline(TRIP,source_id=A,direct=True)['total'],2)
        self.assertEqual([crumb['path'] for crumb in result['breadcrumbs']],['',YEAR,TRIP])
        self.assertTrue(all(item['folder']==TRIP for item in direct['items']))

    def test_root_loose_photos_and_year_loose_photos_have_direct_entries(self):
        result=self.library.album_view(A)
        direct={card['path']:card for card in result['items'] if card['direct']}
        self.assertEqual(direct['']['photo_count'],2)
        self.assertEqual(direct[YEAR]['photo_count'],1)
        self.assertEqual((direct[YEAR]['first_date'],direct[YEAR]['last_date']),('2025-08-01','2025-08-01'))
        self.assertTrue(self.library.album_view(A,query=YEAR)['items'][0]['direct'])
        self.assertEqual(self.library.photos('','',0,'timeline',A,direct=True)['total'],2)
        self.assertEqual(self.library.timeline(source_id=A,direct=True)['total'],2)
        with self.assertRaises(SourceError):self.library.photos('','',0,'timeline',direct=True)

    def test_folder_date_is_activity_date_even_if_a_photo_was_taken_later(self):
        card=next(card for card in self.library.album_view()['items'] if card['path']==TRIP)
        self.assertEqual((card['date'],card['date_source'],card['last_date']),('2025-01-27','folder','2025-02-02'))
        self.assertEqual(len(card['covers']),3)
        latest=self.library.photos(TRIP,'',0,'timeline',A)['items'][0]['id']
        self.assertEqual(card['covers'][0],latest)

    def test_source_scope_and_unknown_paths(self):
        result=self.library.album_view(B)
        self.assertEqual(result['total'],1)
        self.assertTrue(all(card['source_id']==B for card in result['items']))
        for source,path in [(B,TRIP),(A,'../escape'),('missing',None)]:
            with self.assertRaises(SourceError) as error:self.library.album_view(source,path)
            self.assertEqual(error.exception.status,404)
        with self.assertRaises(SourceError):self.library.album_view(parent=TRIP)
        with self.assertRaises(SourceError):self.library.album_view(mode='invalid')

    def test_album_search_finds_nested_album_without_expanding_trip_in_default_list(self):
        result=self.library.album_view(query='曼谷')
        self.assertEqual(result['total'],1)
        self.assertEqual(result['items'][0]['path'],TRIP+'/2025.01.27.曼谷')
        self.assertEqual(self.library.album_view(B,query='曼谷')['total'],0)
        self.assertEqual(self.library.album_view(A,GARDEN,query='曼谷')['total'],0)

    def test_snapshot_reuse_revision_change_offline_and_source_removal(self):
        before=self.library.album_view()
        snapshot=self.library.album_snapshot
        self.library.album_view(A)
        self.assertIs(snapshot,self.library.album_snapshot)
        with self.library.db() as db:db.execute("UPDATE sources SET state='offline',revision=revision+1 WHERE id=?",(A,))
        offline=self.library.album_view(A)
        self.assertTrue(all(card['source_state']=='offline' for card in offline['items']))
        self.assertIsNot(snapshot,self.library.album_snapshot)
        with self.assertRaises(SourceError) as error:self.library.album_view(revision=before['revision'])
        self.assertEqual(error.exception.status,409)
        self.library.remove_source(B)
        self.assertFalse(any(card['source_id']==B for card in self.library.album_view()['items']))

    def test_source_root_that_is_a_year_and_nested_years(self):
        with self.library.db() as db:
            db.execute("UPDATE sources SET root='Z:/Demo/我的照片2023',revision=revision+1 WHERE id=?",(B,))
        self.assertEqual(self.library.album_view(B,mode='years')['items'][0]['kind'],'year')
        self.assertEqual(self.library.album_view(B)['items'][0]['kind'],'album')

    def test_album_pagination_is_stable_and_bounded(self):
        with self.library.db() as db:
            for i in range(125):
                folder=f'更多相册/2025.03.01.{i:03}'
                db.execute('''INSERT INTO photos(id,source_id,path,folder,name,size,mtime,generation,timeline_at,photo_date,metadata_state)
                    VALUES (?,?,?,?,?,1,1,'test','2025-03-01','2025-03-01','ready')''',(f'{i+1000:032x}',A,folder+'/a.jpg',folder,'a.jpg'))
            db.execute('UPDATE sources SET revision=revision+1')
        pages=[self.library.album_view(A,'更多相册',offset=offset) for offset in (0,60,120)]
        self.assertEqual([len(page['items']) for page in pages],[60,60,5])
        keys=[card['path'] for page in pages for card in page['items']]
        self.assertEqual(len(set(keys)),125)
        self.assertEqual(keys,sorted(keys))

    def test_http_auth_direct_root_blank_parent_and_new_script(self):
        identity=ThreadingHTTPServer(('127.0.0.1',0),IdentityHandler)
        threading.Thread(target=identity.serve_forever,daemon=True).start()
        auth=BuckyAuth('owner',f'http://127.0.0.1:{identity.server_port}/kapi/control-panel')
        server=AlbumServer(('127.0.0.1',0),self.library,auth,['127.0.0.1'])
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def request(route,token='owner'):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=3)
            conn.request('GET',BASE+route,headers={'Authorization':'Bearer '+token})
            response=conn.getresponse();status,body=response.status,response.read();conn.close()
            return status,json.loads(body) if route.startswith('api/') else body
        try:
            for token in ['', 'other', 'restricted']:
                self.assertEqual(request('api/albums',token)[0],401)
                self.assertEqual(request('api/photos?'+urlencode({'source':A,'direct':'1'}),token)[0],401)
            status,result=request('api/albums?'+urlencode({'source':A,'parent':''}))
            self.assertEqual(status,200);self.assertEqual(result['parent']['path'],'')
            self.assertEqual(request('api/photos?'+urlencode({'source':A,'direct':'1'}))[1]['total'],2)
            self.assertEqual(request('api/timeline?'+urlencode({'source':A,'direct':'1'}))[1]['total'],2)
            self.assertEqual(request('api/albums?mode=bad')[0],400)
            self.assertEqual(request('albums.js','')[0],200)
        finally:
            server.shutdown();server.server_close();identity.shutdown();identity.server_close()


if __name__=='__main__':unittest.main()
