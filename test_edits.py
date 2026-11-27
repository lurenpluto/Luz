import contextlib
import hashlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from library import Library


class EditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)/'photos'; self.root.mkdir()
        self.worker = patch.object(Library, '_metadata_worker'); self.worker.start()
        self.library = Library(self.root, Path(self.temp.name)/'data', sys.executable)
        self.source = self.library.sources()[0]['id']

    def tearDown(self):
        self.library.close(); self.worker.stop(); self.temp.cleanup()

    def put(self, name):
        path = self.root/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'fixture '+name.encode())
        return path

    def scan(self):
        self.library.scan()
        return self.library.photos('', '', 0, 'timeline')['items']

    def test_pair_counts_search_anchor_and_read_only(self):
        original = self.put('2025.12.31/IMG_9281.HEIC')
        ident = self.scan()[0]['id']
        edited = self.put('2025.12.31/IMG_E9281.HEIC'); self.put('2025.12.31/IMG_9281.AAE')
        before = {p:(p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).digest()) for p in self.root.rglob('*') if p.is_file()}
        items = self.scan(); self.assertEqual(len(items),1)
        self.assertEqual(items[0]['name'],edited.name); self.assertEqual(items[0]['original_id'],ident); self.assertTrue(items[0]['has_aae'])
        self.assertEqual(self.library.status()['total'],1); self.assertEqual(self.library.timeline()['total'],1)
        cards=self.library.album_view()['items']; self.assertEqual(cards[0]['photo_count'],1)
        found=self.library.photos('',original.name,0,'timeline'); self.assertEqual(found['items'][0]['id'],items[0]['id'])
        located=self.library.photos('','',0,'timeline',anchor=ident); self.assertEqual(located['anchor_offset'],0)
        self.assertEqual(self.library.photo(ident)[1],original)
        self.assertEqual(before,{p:(p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).digest()) for p in before})
        with self.library.db() as db: self.assertEqual(db.execute('SELECT count(*) FROM photos').fetchone()[0],2)

    def test_sidecar_only_keeps_original_and_does_not_execute_adjustments(self):
        self.put('IMG_0001.HEIC'); sidecar=self.put('IMG_0001.AAE')
        items=self.scan(); self.assertEqual(len(items),1); self.assertTrue(items[0]['has_aae']); self.assertIsNone(items[0]['original_id'])
        sidecar.unlink(); self.assertFalse(self.scan()[0]['has_aae'])

    def test_pairs_without_sidecar_case_insensitive_and_cross_format(self):
        self.put('img_0123.HeIc'); self.put('Img_e0123.JPG')
        items=self.scan(); self.assertEqual(len(items),1); self.assertEqual(items[0]['name'],'Img_e0123.JPG'); self.assertFalse(items[0]['has_aae'])

    def test_never_pairs_across_folders_or_sources_or_similar_names(self):
        for name in ['one/IMG_0001.jpg','two/IMG_E0001.jpg','IMG_0002.jpg','IMG_0003.jpg','IMG_E0003 copy.jpg','IMG_10000.jpg','IMG_E10000.jpg']:
            self.put(name)
        elsewhere=Path(self.temp.name)/'other'; elsewhere.mkdir(); (elsewhere/'IMG_E0002.jpg').write_bytes(b'test')
        self.library.add_source(str(elsewhere),'other')
        self.assertEqual(len(self.scan()),8)

    def test_ambiguous_group_preserved_then_resolved_after_removal(self):
        self.put('IMG_0001.heic'); duplicate=self.put('IMG_0001.jpg'); self.put('IMG_E0001.jpg')
        self.assertEqual(len(self.scan()),3)
        duplicate.unlink(); self.assertEqual(len(self.scan()),1)
        self.put('IMG_E0001.png'); self.assertEqual(len(self.scan()),3)

    def test_favorites_follow_pair_and_survive_either_file_removal(self):
        original=self.put('IMG_0001.heic'); original_id=self.scan()[0]['id']; self.library.favorite(original_id,True)
        edited=self.put('IMG_E0001.jpg'); item=self.scan()[0]; edited_id=item['id']
        self.assertTrue(item['favorite']); self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertEqual(self.library.favorite(edited_id)['favorite_total'],1)
        self.assertEqual(self.library.photos('','',0,'timeline',favorites=True)['total'],1)
        self.library.favorite(edited_id,False); self.assertFalse(self.library.favorite(original_id)['favorite'])
        self.library.favorite(original_id,True); edited.unlink()
        item=self.scan()[0]; self.assertEqual(item['id'],original_id); self.assertTrue(item['favorite'])
        self.put(edited.name); self.scan(); original.unlink()
        item=self.scan()[0]; self.assertEqual(item['id'],edited_id); self.assertTrue(item['favorite'])

    def test_v4_migration_preserves_ids_favorites_and_backup(self):
        self.put('IMG_0001.heic'); self.put('IMG_E0001.jpg'); self.scan()
        with self.library.db() as db:
            ids={row[0] for row in db.execute('SELECT id FROM photos')}
            original=db.execute('SELECT original_id FROM photo_edits').fetchone()[0]
            db.execute('DROP VIEW visible_photos'); db.execute('DROP TABLE photo_edits'); db.execute('DROP TABLE photo_sidecars')
            db.execute("UPDATE settings SET value='4' WHERE key='schema_version'")
            db.execute('INSERT INTO favorites VALUES (?,1)',(original,))
        data=self.library.data; self.library.close(); self.library=Library(None,data,sys.executable)
        self.assertEqual(self.library.status()['total'],1); self.assertEqual(self.library.status()['favorite_total'],1)
        self.assertTrue(self.library.photos('','',0,'timeline')['items'][0]['favorite'])
        with self.library.db() as db:
            self.assertEqual(ids,{row[0] for row in db.execute('SELECT id FROM photos')})
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0],'7')
        with contextlib.closing(sqlite3.connect(data/'library-v4-backup.sqlite')) as db:
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0],'4')
            self.assertEqual(db.execute('SELECT count(*) FROM photos').fetchone()[0],2)


if __name__ == '__main__': unittest.main()
