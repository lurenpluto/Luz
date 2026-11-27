import contextlib
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from album_store import AlbumDataError
from library import Library, SourceError
from portable_favorites import principal


class PortableFavoriteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base/'photos';self.root.mkdir()
        self.data = self.base/'data'
        self.worker = patch.object(Library,'_metadata_worker');self.worker.start()
        self.owner = principal('alice','example.test')
        self.original = self.root/'trip'/'IMG_0001.jpg';self.original.parent.mkdir()
        self.original.write_bytes(b'original photo content')
        self.edited = self.original.with_name('IMG_E0001.jpg');self.edited.write_bytes(b'edited photo content')
        self.library = Library(self.root,self.data,sys.executable,owner=self.owner)
        self.library.scan();self.source=self.library.sources()[0]['id']
        self.ident=self.library.photos('','',0,'timeline')['items'][0]['id']

    def tearDown(self):
        self.library.close();self.worker.stop();self.temp.cleanup()

    def record(self):
        paths=list(self.root.rglob('users/*/favorites/*.json'))
        self.assertEqual(len(paths),1)
        return paths[0]

    def legacy(self):
        self.library.close()
        with contextlib.closing(sqlite3.connect(self.data/'library.sqlite')) as db:
            for table in ['favorite_migration','asset_files','portable_favorites','favorite_sync']:
                db.execute('DROP TABLE '+table)
            db.execute("DELETE FROM settings WHERE key='favorite_owner'")
            db.execute("UPDATE settings SET value='6' WHERE key='schema_version'")
            ids=[row[0] for row in db.execute('SELECT id FROM photos')]
            db.executemany('INSERT OR REPLACE INTO favorites VALUES (?,?)',[(ident,1700000000000000000) for ident in ids])
            db.commit()
        self.library=Library(None,self.data,sys.executable,owner=self.owner)

    def test_portable_record_and_shared_edit_identity_preserve_original_bytes(self):
        before={path:(path.read_bytes(),path.stat().st_mtime_ns) for path in (self.original,self.edited)}
        saved=self.library.favorite(self.ident,True)
        record=json.loads(self.record().read_text(encoding='utf-8'))
        self.assertEqual(record['owner'],self.owner);self.assertTrue(record['favorite'])
        self.assertEqual(saved['asset_id'],record['asset_id']);self.assertNotIn(self.source,self.record().read_text())
        self.assertEqual(len(list(self.root.rglob('items/*.json'))),1)
        self.assertEqual(before,{path:(path.read_bytes(),path.stat().st_mtime_ns) for path in before})

    def test_copy_new_root_empty_database_restores_favorite_and_cover(self):
        saved=self.library.favorite(self.ident,True)
        self.library.save_album_metadata(self.source,'trip','missing',{'title':'A trip','cover_photo_id':self.ident})
        copied=self.base/'copied';shutil.copytree(self.root,copied)
        other=Library(copied,self.base/'new-index',sys.executable,owner=self.owner)
        try:
            other.scan();items=other.photos('','',0,'timeline',favorites=True)['items']
            self.assertEqual(len(items),1);self.assertNotEqual(items[0]['id'],self.ident)
            self.assertEqual(other.favorite(items[0]['id'])['asset_id'],saved['asset_id'])
            album=other.album_metadata(other.sources()[0]['id'],'trip')
            self.assertEqual(album['cover_photo_id'],items[0]['id'])
        finally:other.close()

    def test_remove_and_readd_keeps_favorite_files(self):
        self.library.favorite(self.ident,True);path=self.record();raw=path.read_bytes()
        self.library.remove_source(self.source);self.assertEqual(path.read_bytes(),raw)
        source=self.library.add_source(str(self.root),'restored');self.library.scan(source['id'])
        self.assertEqual(self.library.status()['favorite_total'],1)

    def test_rename_matches_content_and_wrong_content_does_not_inherit(self):
        self.library.favorite(self.ident,True)
        self.edited.rename(self.edited.with_name('renamed.jpg'));self.original.unlink()
        self.library.scan();items=self.library.photos('','',0,'timeline',favorites=True)['items']
        self.assertEqual([item['name'] for item in items],['renamed.jpg'])
        replacement=self.edited.with_name('renamed.jpg');replacement.write_bytes(b'X'*len(replacement.read_bytes()))
        self.library.scan();self.assertEqual(self.library.status()['favorite_total'],0)
        self.assertTrue(json.loads(self.record().read_text())['favorite'])
        self.assertEqual(self.library.status()['favorite_migration']['folder_issues'],1)

    def test_ambiguous_renamed_copies_do_not_receive_favorite(self):
        self.library.favorite(self.ident,True)
        content=self.edited.read_bytes();self.original.unlink();self.edited.unlink()
        for name in ('one.jpg','two.jpg'):(self.root/'trip'/name).write_bytes(content)
        self.library.scan();self.assertEqual(self.library.status()['favorite_total'],0)
        self.assertTrue(self.record().exists())

    def test_new_edited_version_is_recorded_before_original_removal(self):
        self.edited.unlink();self.library.scan();original_id=self.library.photos('','',0,'timeline')['items'][0]['id']
        saved=self.library.favorite(original_id,True)
        self.edited.write_bytes(b'new edit exported later');self.library.scan()
        asset=json.loads(next(self.root.rglob('items/*.json')).read_text())
        self.assertEqual(asset['asset_id'],saved['asset_id']);self.assertEqual(len(asset['files']),2)
        self.original.unlink();self.library.scan();self.assertEqual(self.library.status()['favorite_total'],1)

    def test_unfavorite_tombstone_survives_new_index(self):
        self.library.favorite(self.ident,True);self.library.favorite(self.ident,False)
        self.assertFalse(json.loads(self.record().read_text())['favorite'])
        other=Library(self.root,self.base/'fresh',sys.executable,owner=self.owner)
        try:other.scan();self.assertEqual(other.status()['favorite_total'],0)
        finally:other.close()

    def test_user_scope_does_not_import_another_users_favorites(self):
        self.library.favorite(self.ident,True)
        other=Library(self.root,self.base/'bob',sys.executable,owner=principal('bob','example.test'))
        try:
            other.scan();self.assertEqual(other.status()['favorite_total'],0)
            ident=other.photos('','',0,'timeline')['items'][0]['id'];other.favorite(ident,True)
            self.assertEqual(len(list(self.root.rglob('users/*/favorites/*.json'))),2)
        finally:other.close()
        with self.assertRaises(ValueError):Library(None,self.data,sys.executable,owner=principal('other','example.test'))

    def test_external_unknown_fields_and_revision_conflict(self):
        saved=self.library.favorite(self.ident,True);path=self.record()
        data=json.loads(path.read_text());data['extensions']={'other':{'comment':'kept'}}
        path.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaises(SourceError) as error:self.library.favorite(self.ident,False,saved['revision'])
        self.assertEqual(error.exception.status,409);self.assertTrue(json.loads(path.read_text())['favorite'])
        current=self.library.favorite(self.ident);self.library.favorite(self.ident,False,current['revision'])
        self.assertEqual(json.loads(path.read_text())['extensions'],data['extensions'])

    def test_corrupt_record_retains_cache_and_is_never_overwritten(self):
        self.library.favorite(self.ident,True);path=self.record();path.write_text('{broken')
        current=self.library.favorite(self.ident);self.assertTrue(current['favorite']);self.assertTrue(current['warning'])
        with self.assertRaises(SourceError):self.library.favorite(self.ident,False)
        self.assertEqual(path.read_text(),'{broken')

    def test_offline_keeps_cache_and_fails_writes(self):
        self.library.favorite(self.ident,True);offline=self.root.with_name('disconnected');self.root.rename(offline)
        self.assertTrue(self.library.favorite(self.ident)['favorite'])
        with self.assertRaises(SourceError):self.library.favorite(self.ident,False)
        self.assertEqual(self.library.status()['favorite_total'],1)
        offline.rename(self.root);self.library.scan();self.assertEqual(self.library.status()['favorite_total'],1)

    def test_legacy_export_backup_and_roundtrip_verification(self):
        self.legacy()
        self.assertEqual(self.library.status()['favorite_migration']['pending'],2)
        exported=json.loads((self.data/'favorites-v6-export.json').read_text())
        self.assertEqual(len(exported['favorites']),2);self.assertTrue((self.data/'library-v6-backup.sqlite').exists())
        self.assertFalse(list(self.root.rglob('.album')))
        self.library.scan();self.assertEqual(self.library.status()['favorite_migration']['pending'],0)
        self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertTrue(json.loads(self.record().read_text())['favorite'])
        self.assertEqual(exported,json.loads((self.data/'favorites-v6-export.json').read_text()))

    def test_failed_migration_preserves_favorites_and_retries_after_restart(self):
        self.legacy()
        with patch('portable_favorites.PortableFavorites.write',side_effect=PermissionError('read only')):
            self.library.scan()
        self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertEqual(self.library.status()['favorite_migration']['pending'],2)
        with self.assertRaises(SourceError):self.library.remove_source(self.source)
        self.library.close();self.library=Library(None,self.data,sys.executable,owner=self.owner)
        self.library.scan();self.assertEqual(self.library.status()['favorite_migration']['pending'],0)
        self.assertEqual(self.library.status()['favorite_total'],1)

    def test_missing_legacy_file_is_not_cascaded_out_of_favorites(self):
        self.legacy();self.original.unlink();self.edited.unlink();self.library.scan()
        self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertEqual(self.library.status()['favorite_migration']['pending'],2)
        self.assertTrue((self.data/'favorites-v6-export.json').exists())

    def test_crash_after_file_write_before_migration_mark_is_idempotent(self):
        self.legacy()
        original=self.library.portable.read
        calls=0
        def interrupted(*args,**kwargs):
            nonlocal calls
            calls+=1
            if calls==2:raise OSError('interrupted after write')
            return original(*args,**kwargs)
        with patch.object(self.library.portable,'read',side_effect=interrupted):
            with self.assertRaises(OSError):self.library.portable.set(self.ident,True,migrating=True)
        self.assertTrue(self.record().exists())
        self.library.close();self.library=Library(None,self.data,sys.executable,owner=self.owner);self.library.scan()
        self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertEqual(self.library.status()['favorite_migration']['pending'],0)
        self.assertEqual(len(list(self.root.rglob('items/*.json'))),1)

    def test_migration_conflict_does_not_resurrect_external_unfavorite(self):
        self.library.favorite(self.ident,True);self.library.favorite(self.ident,False);self.legacy()
        self.library.scan();self.assertEqual(self.library.status()['favorite_migration']['pending'],2)
        self.assertFalse(json.loads(self.record().read_text())['favorite'])
        current=self.library.favorite(self.ident);self.library.favorite(self.ident,False,current['revision'])
        self.assertEqual(self.library.status()['favorite_migration']['pending'],0)
        self.assertEqual(self.library.status()['favorite_total'],0)

    def test_migration_can_keep_edited_favorite_when_original_disappeared(self):
        self.legacy();self.original.unlink();self.library.scan()
        self.assertEqual(self.library.status()['favorite_migration']['pending'],0)
        self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertEqual(self.library.photos('','',0,'timeline',favorites=True)['items'][0]['name'],self.edited.name)

    def test_linked_personal_metadata_is_never_written(self):
        self.library.favorite(self.ident,True);path=self.record();raw=path.read_bytes()
        with patch('portable_favorites.linked',side_effect=lambda value:Path(value).name=='users'):
            with self.assertRaises(SourceError):self.library.favorite(self.ident,False)
        self.assertEqual(path.read_bytes(),raw)

    def test_export_failure_never_starts_cutover(self):
        self.legacy();export=self.data/'favorites-v6-export.json';export.write_text('broken')
        self.library.portable.export_legacy();self.library.scan()
        self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertEqual(self.library.status()['favorite_migration']['pending'],2)
        self.assertFalse(list(self.root.rglob('users/*/favorites/*.json')))

    def test_cache_failure_after_save_reports_file_saved_and_recovers(self):
        with patch.object(self.library.portable,'sync_folder',side_effect=OSError('database busy')):
            with self.assertRaises(SourceError) as error:self.library.favorite(self.ident,True)
        self.assertIn('已保存到目录',str(error.exception))
        self.assertTrue(json.loads(self.record().read_text())['favorite'])
        self.assertTrue(self.library.favorite(self.ident)['favorite'])


if __name__=='__main__':unittest.main()
