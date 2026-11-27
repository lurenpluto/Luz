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
from pathlib import Path
from unittest.mock import patch

from library import Library
from metadata import MetadataError, parse_location, read_location
from server import AlbumServer, BASE
from test_server import bmp


class LocationParserTests(unittest.TestCase):
    def test_coordinates_hemispheres_and_zero(self):
        for latitude,longitude in [(22.5,114.1),(-22.5,-114.1),(0,0),(90,180)]:
            self.assertEqual(parse_location([{'GPSLatitude':latitude,'GPSLongitude':longitude}]),{'latitude':latitude,'longitude':longitude})
        self.assertIsNone(parse_location([{'SourceFile':'photo.jpg'}]))

    def test_invalid_values_unknown_datum_and_errors_do_not_produce_a_location(self):
        for tags in [{'GPSLatitude':value,'GPSLongitude':114} for value in [None,True,'22.5',91,float('nan'),float('inf')]] + [
            {'GPSLatitude':22,'GPSLongitude':114,'GPSMapDatum':'TOKYO'}, {'GPSLatitude':22}, {'Error':'invalid file'}]:
            with self.subTest(tags=tags), self.assertRaises(MetadataError):parse_location([tags])
        for value in [{},[],[{},{}]]:
            with self.assertRaises(MetadataError):parse_location(value)


class LocationCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.root=self.base/'photos';self.root.mkdir()
        self.photo=self.root/'sample.bmp';bmp(self.photo)
        self.worker=patch.object(Library,'_metadata_worker',return_value=None);self.worker.start()
        self.library=Library(self.root,self.base/'index',sys.executable);self.library.scan()
        self.ident=self.library.photos('','',0,'name')['items'][0]['id']

    def tearDown(self):
        self.library.close();self.worker.stop();self.temp.cleanup()

    def test_read_queues_once_caches_and_does_not_modify_photo_or_timeline(self):
        before=(self.photo.read_bytes(),self.photo.stat().st_mtime_ns)
        with self.library.db() as db: revision=db.execute('SELECT revision FROM sources').fetchone()[0]
        with patch('library.read_location',return_value={'latitude':22.5,'longitude':114.1}) as reader:
            self.assertEqual(self.library.photo_location(self.ident)['state'],'pending');self.library.photo_location(self.ident);reader.assert_not_called()
            self.assertTrue(self.library._location_batch());self.assertEqual(self.library.photo_location(self.ident)['latitude'],22.5)
            self.assertFalse(self.library._location_batch());self.assertEqual(reader.call_count,1)
        self.assertEqual((self.photo.read_bytes(),self.photo.stat().st_mtime_ns),before)
        with self.library.db() as db:self.assertEqual(db.execute('SELECT revision FROM sources').fetchone()[0],revision)

    def test_empty_result_is_cached_and_changed_file_is_invalidated(self):
        with patch('library.read_location',return_value=None) as reader:
            self.library.photo_location(self.ident);self.library._location_batch();self.assertEqual(self.library.photo_location(self.ident)['state'],'empty')
            self.assertFalse(self.library._location_batch());self.photo.write_bytes(self.photo.read_bytes()+b'changed')
            self.assertEqual(self.library.photo_location(self.ident)['state'],'pending');self.library._location_batch();self.assertEqual(reader.call_count,2)

    def test_failure_is_retryable_without_an_automatic_retry_loop(self):
        with patch('library.read_location',side_effect=MetadataError('probe_timeout')):
            self.library.photo_location(self.ident);self.library._location_batch();self.assertEqual(self.library.photo_location(self.ident)['state'],'error')
            self.assertFalse(self.library._location_batch());self.assertEqual(self.library.photo_location(self.ident,True)['state'],'pending')

    def test_file_changed_during_read_does_not_save_stale_coordinates(self):
        def read(*args):self.photo.write_bytes(self.photo.read_bytes()+b'new');return {'latitude':22,'longitude':114}
        self.library.photo_location(self.ident)
        with patch('library.read_location',side_effect=read):self.library._location_batch()
        with self.library.db() as db:
            row=db.execute('SELECT * FROM photo_locations').fetchone();self.assertEqual(row['state'],'error');self.assertIsNone(row['latitude'])

    def test_removing_source_cascades_only_cache(self):
        self.library.photo_location(self.ident);self.library.remove_source(self.library.sources()[0]['id'])
        with self.library.db() as db:self.assertEqual(db.execute('SELECT count(*) FROM photo_locations').fetchone()[0],0)
        self.assertTrue(self.photo.is_file())

    def test_v7_upgrade_backups_existing_index_without_queueing_the_library(self):
        self.library.close()
        with sqlite3.connect(self.base/'index/library.sqlite') as db:
            db.execute('DROP TABLE photo_locations');db.execute("UPDATE settings SET value='7' WHERE key='schema_version'")
        db.close()
        self.library=Library(None,self.base/'index',sys.executable)
        self.assertTrue((self.base/'index/library-v7-backup.sqlite').is_file())
        with self.library.db() as db:
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0],'8')
            self.assertEqual(db.execute('SELECT count(*) FROM photo_locations').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT id FROM photos').fetchone()[0],self.ident)

    def test_location_http_requires_owner_and_does_not_read_in_request(self):
        class Auth:
            def allowed(self,token):return token=='owner'
        server=AlbumServer(('127.0.0.1',0),self.library,Auth(),['127.0.0.1']);threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with patch('library.read_location') as reader:
                for token,status in [('guest',401),('owner',200)]:
                    conn=http.client.HTTPConnection('127.0.0.1',server.server_port);conn.request('GET',BASE+'api/photo-location/'+self.ident,headers={'Authorization':'Bearer '+token})
                    response=conn.getresponse();self.assertEqual(response.status,status);response.read();conn.close()
                reader.assert_not_called()
        finally:server.shutdown();server.server_close()


class LocationWorkerTests(unittest.TestCase):
    def test_detail_request_runs_in_background_before_the_next_indexed_photo(self):
        from test_metadata import wait_until
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'photos';root.mkdir();bmp(root/'a.bmp');bmp(root/'b.bmp')
            entered,release=threading.Event(),threading.Event();calls=[]
            def metadata(path,probe,stop):
                calls.append('index');entered.set();release.wait(5)
                return {'width':800,'height':600,'rotation':0}
            def location(path,tool,stop):
                calls.append('location');return {'latitude':22.5,'longitude':114.1}
            with patch('library.read_metadata',side_effect=metadata), patch('library.read_location',side_effect=location):
                library=Library(root,Path(temp)/'index',sys.executable)
                try:
                    library.scan();self.assertTrue(entered.wait(3));ident=library.photos('','',0,'name')['items'][0]['id']
                    self.assertEqual(library.photo_location(ident)['state'],'pending');self.assertEqual(calls,['index']);release.set()
                    wait_until(lambda:library.photo_location(ident)['state']=='ready')
                    self.assertEqual(calls[:2],['index','location'])
                finally:release.set();library.close()


@unittest.skipUnless(os.environ.get('PHOTO_TEST_EXIFTOOL'),'set ExifTool for real GPS extraction')
class RealLocationTests(unittest.TestCase):
    def test_reads_embedded_coordinates_and_preserves_image(self):
        from test_xmp import ExifToolInteropTests
        with tempfile.TemporaryDirectory() as temp:
            self.base=Path(temp);photo=self.base/'sample.jpg';shutil.copy2(next((Path(__file__).parent/'docs/design/assets').glob('*.jpg')),photo)
            ExifToolInteropTests.exiftool(self,'-overwrite_original','-GPSLatitude=22.5','-GPSLatitudeRef=N','-GPSLongitude=114.1','-GPSLongitudeRef=E',str(photo))
            before=(hashlib.sha256(photo.read_bytes()).hexdigest(),photo.stat().st_mtime_ns)
            tool=Path(os.environ['PHOTO_TEST_EXIFTOOL'])
            self.assertEqual(read_location(photo,tool,threading.Event()),{'latitude':22.5,'longitude':114.1})
            self.assertEqual((hashlib.sha256(photo.read_bytes()).hexdigest(),photo.stat().st_mtime_ns),before)


if __name__=='__main__':unittest.main()
