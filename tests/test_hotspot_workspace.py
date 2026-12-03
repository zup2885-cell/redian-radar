import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(os.environ.get('BAOKUAN_TEST_RUNTIME') or Path(__file__).resolve().parents[1] / 'runtime')))
import radar, server


class HotspotWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.previous=radar.DATA
        radar.DATA=Path(self.tmp.name)
        self.db=radar.connect()
        self.day=radar.today()
        radar.save_hot(self.db,self.day,[{'rank':1,'word':'已有真实榜单','hot_value':500}])

    def tearDown(self):
        self.db.close()
        radar.DATA=self.previous
        self.tmp.cleanup()

    def test_refresh_failure_preserves_previous_list(self):
        with patch.object(radar,'fetch_hot',side_effect=OSError('network unavailable')):
            with self.assertRaises(OSError):server.refresh_douyin_hot_work()
        self.assertEqual([x['word'] for x in radar.hot_items(self.db,self.day,platform='douyin')],['已有真实榜单'])

    def test_refresh_saves_before_classification_and_preserves_unclassified(self):
        incoming=[{'rank':1,'word':'新话题','hot_value':900},{'rank':2,'word':'另一话题','hot_value':None}]
        with patch.object(radar,'fetch_hot',return_value=incoming),patch.object(radar,'try_classify_hot',return_value='热榜分类失败'):
            result=server.refresh_douyin_hot_work()
        rows=radar.hot_items(self.db,self.day,platform='douyin')
        self.assertEqual([r['word'] for r in rows],['新话题','另一话题'])
        self.assertEqual([r['track'] for r in rows],['未分类','未分类'])
        self.assertIsNone(rows[1]['hot_value'])
        self.assertIn('热榜分类失败',result)


if __name__=='__main__':unittest.main()
