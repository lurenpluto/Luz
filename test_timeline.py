import sys
import tempfile
import unittest
from pathlib import Path

from library import Library, SourceError
from tools.timeline_fixture import seed


class TimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.library = Library(None,Path(cls.temp.name),sys.executable)
        seed(cls.library,100000)

    @classmethod
    def tearDownClass(cls):
        cls.library.close()
        cls.temp.cleanup()

    def test_deep_page_day_continuation_and_stable_ties(self):
        first=self.library.photos('','',79740,'timeline')
        following=self.library.photos('','',79800,'timeline',revision=first['revision'])
        self.assertEqual(first['total'],100000)
        self.assertEqual(following['previous_date'],first['items'][-1]['photo_date'])
        self.assertFalse({p['id'] for p in first['items']} & {p['id'] for p in following['items']})
        keys=[(p['timeline_at'],p['id']) for p in first['items']+following['items']]
        self.assertEqual(keys,sorted(keys,reverse=True))

    def test_month_offsets_point_to_first_photo_without_fetching_previous_pages(self):
        calendar=self.library.timeline()
        offset=0
        for month in calendar['items']:
            if month['month'].endswith('-12') or offset==0:
                result=self.library.photos('','',offset,'timeline',revision=calendar['revision'])
                self.assertEqual(result['items'][0]['photo_date'][:7],month['month'])
                self.assertNotEqual((result['previous_date'] or '')[:7],month['month'])
            offset+=month['count']
        self.assertEqual(offset,100000)

    def test_anchor_returns_containing_page_and_exact_position(self):
        item=self.library.photos('','',88000,'timeline')['items'][13]
        result=self.library.photos('','',0,'timeline',anchor=item['id'])
        self.assertEqual(result['anchor_offset'],88013)
        self.assertEqual(result['offset'],88013//60*60)
        self.assertEqual(result['items'][88013%60]['id'],item['id'])
        filtered=self.library.photos('','',0,'timeline',source_id=item['source_id'],anchor=item['id'])
        self.assertEqual(filtered['items'][filtered['anchor_offset']%60]['id'],item['id'])

    def test_anchor_cannot_escape_scope_and_invalid_parameters_are_rejected(self):
        item=self.library.photos('','',0,'timeline')['items'][0]
        result=self.library.photos('','not-matching',0,'timeline',anchor=item['id'])
        self.assertIsNone(result['anchor_offset'])
        self.assertEqual(result['total'],0)
        for anchor,order in [('invalid','timeline'),(item['id'],'name')]:
            with self.assertRaises(SourceError):self.library.photos('','',0,order,anchor=anchor)

    def test_revision_change_requires_refresh_and_anchor_survives_reordering(self):
        before=self.library.photos('','',0,'timeline')
        item=before['items'][0]
        with self.library.db() as db:
            db.execute("UPDATE photos SET timeline_at='2010-01-01',photo_date='2010-01-01' WHERE id=?",(item['id'],))
            db.execute('UPDATE sources SET revision=revision+1')
        try:
            with self.assertRaises(SourceError) as error:self.library.photos('','',60,'timeline',revision=before['revision'])
            self.assertEqual(error.exception.status,409)
            result=self.library.photos('','',0,'timeline',anchor=item['id'])
            self.assertEqual(result['anchor_offset'],99999)
            self.assertEqual(result['items'][-1]['id'],item['id'])
        finally:
            with self.library.db() as db:
                db.execute('UPDATE photos SET timeline_at=?,photo_date=? WHERE id=?',(item['timeline_at'],item['photo_date'],item['id']))
                db.execute('UPDATE sources SET revision=revision+1')


if __name__=='__main__':unittest.main()
