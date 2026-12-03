import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.environ.get('BAOKUAN_TEST_RUNTIME') or str(Path(__file__).resolve().parents[1] / 'runtime'))
import evidence
import focus
import qovia
import radar
import workbench


class CompletionIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_data = radar.DATA
        radar.DATA = Path(self.temp.name)
        self.db = radar.connect()
        self.vid = '7700000000000000311'
        workbench.import_link(self.db, {'profile_id': 'legacy',
            'url': 'https://www.douyin.com/video/' + self.vid, 'title': '家庭用车怎么选择'})
        self.db.execute("update videos set note='保留的笔记' where aweme_id=?", (self.vid,))
        self.db.commit()
        self.detail = {'aweme_id': self.vid, 'desc': '家庭用车怎么选择',
            'author': {'nickname': '测试作者'},
            'statistics': {'digg_count': 250, 'comment_count': 1, 'collect_count': 8, 'share_count': 3},
            'video': {'play_addr': {'url_list': ['https://example.douyinvod.com/test']}, 'duration': 60000}}

    def tearDown(self):
        self.db.close()
        radar.DATA = self.old_data
        self.temp.cleanup()

    def fetch(self, metrics, source_id=None):
        def request(path, params, key):
            self.assertEqual(params['item_id'], self.vid)
            if path == 'douyin/video_v2':
                return self.detail
            if path == 'xingtu/video_report':
                return {'extra': {'source_id': source_id or self.vid}, 'metrics': metrics}
            if path == 'douyin/comments':
                return {'items': [{'cid': '12345678', 'text': '续航表现怎么样', 'likes': 12}]}
            raise AssertionError(path)
        return qovia.fetch(self.vid, requester=request, keys={'douyin': 'fixture', 'xingtu': 'fixture'})

    def run_external(self, response):
        evidence.enqueue(self.db, 'legacy', self.vid, allow_irrelevant=True)
        with patch.object(focus, 'screen', return_value={'status': 'review'}):
            return evidence.run_next(self.db, reader=lambda _: response, external=True,
                video_id=self.vid, profile_id='legacy',
                transcriber=lambda _: ('家庭选车需要先看实际空间与续航，再结合日常预算。', 'aliyun-asr'))

    def test_same_video_plays_and_fraction_survive_to_reference(self):
        result = self.fetch({'plays': 43210, 'finish_rate': .0882})
        self.assertEqual(result['items'][0]['finish_rate'], .0882)
        self.run_external(result)
        ref = workbench.get_ref(self.db, self.vid, 'legacy')
        self.assertEqual(ref['views'], 43210)
        self.assertEqual(ref['finish_rate'], .0882)
        self.assertIn('Qovia 星图', ref['finish_note'])
        self.assertEqual(self.db.execute('select note from videos where aweme_id=?', (self.vid,)).fetchone()[0], '保留的笔记')

    def test_missing_or_invalid_rate_is_not_zero_or_one_hundred_percent(self):
        for rate in (None, True, -.01, 1.01, float('nan'), float('inf'), '8.82%'):
            with self.subTest(rate=rate):
                item = self.fetch({'plays': 12345, 'finish_rate': rate})['items'][0]
                self.assertIsNone(item['finish_rate'])
                self.assertEqual(item['views'], 12345)
        for rate in (0, 1):
            with self.subTest(rate=rate):
                self.assertEqual(self.fetch({'plays': 12345, 'finish_rate': rate})['items'][0]['finish_rate'], float(rate))

    def test_wrong_video_is_rejected_for_both_metrics(self):
        item = self.fetch({'plays': 43210, 'finish_rate': .5}, source_id='7700000000000000000')['items'][0]
        self.assertIsNone(item['views'])
        self.assertIsNone(item['finish_rate'])

    def test_rate_does_not_depend_on_play_count_and_failed_refresh_preserves_old(self):
        self.run_external(self.fetch({'plays': None, 'finish_rate': .42}))
        self.assertEqual(workbench.get_ref(self.db, self.vid, 'legacy')['finish_rate'], .42)
        self.run_external(self.fetch({'plays': 888, 'finish_rate': None}))
        ref = workbench.get_ref(self.db, self.vid, 'legacy')
        self.assertEqual(ref['views'], 888)
        self.assertEqual(ref['finish_rate'], .42)
        self.assertIn('Qovia 星图', ref['views_note'])
        self.assertEqual(self.db.execute("select count(*) from research_observations where video_id=? and origin='Qovia 星图'", (self.vid,)).fetchone()[0], 2)

    def test_irrelevant_video_can_fetch_metrics_but_is_not_analyzed(self):
        focus.save_relevance(self.db, 'legacy', self.vid, 'irrelevant', '人工确认', 'manual')
        with self.assertRaises(ValueError):
            evidence.enqueue(self.db, 'legacy', self.vid)
        evidence.enqueue(self.db, 'legacy', self.vid, allow_irrelevant=True)
        response = self.fetch({'plays': 43210, 'finish_rate': .25})
        result = evidence.run_next(self.db, reader=lambda _: response, external=True,
            video_id=self.vid, profile_id='legacy',
            transcriber=lambda _: ('这是足够长的一段测试转写文字，内容已经保存。', 'aliyun-asr'),
            analyzer=lambda *_: self.fail('不应拆解不相关视频'))
        self.assertIn('无关', result)
        self.assertEqual(workbench.get_ref(self.db, self.vid, 'legacy')['finish_rate'], .25)

    def test_qovia_transcript_is_checked_and_saved_without_overwriting_user_text(self):
        caption='家庭选车先看实际的空间和续航，再结合自己的预算和日常用车场景来比较。'
        calls=[]
        def request(path,params,key):
            calls.append((path,params['item_id']))
            return {'item_id':self.vid,'text':caption}
        def transcriber(row):
            return qovia.transcribe(row['aweme_id'],requester=request,token='fixture')
        evidence.enqueue(self.db,'legacy',self.vid,allow_irrelevant=True)
        with patch.object(focus,'screen',return_value={'status':'review'}):
            evidence.run_next(self.db,reader=lambda _: self.fetch({'plays':43210,'finish_rate':.2}),
                transcriber=transcriber,external=True,video_id=self.vid,profile_id='legacy')
        ref=workbench.get_ref(self.db,self.vid,'legacy')
        self.assertEqual((ref['transcript'],ref['transcript_source']),(caption,'qovia-xingtu'))
        self.assertEqual(calls,[('xingtu/video_transcript',self.vid)])
        self.db.execute("update videos set transcript='用户自己的逐字稿',transcript_source='manual' where aweme_id=?",(self.vid,));self.db.commit()
        evidence.enqueue(self.db,'legacy',self.vid,allow_irrelevant=True)
        with patch.object(focus,'screen',return_value={'status':'review'}):
            evidence.run_next(self.db,reader=lambda _: self.fetch({'plays':43210,'finish_rate':.2}),
                transcriber=transcriber,external=True,video_id=self.vid,profile_id='legacy')
        ref=workbench.get_ref(self.db,self.vid,'legacy')
        self.assertEqual((ref['transcript'],ref['transcript_source']),('用户自己的逐字稿','manual'))
        self.assertEqual(len(calls),1)

    def test_qovia_transcript_rejects_wrong_video_and_bad_or_short_text(self):
        for doc in ({'item_id':'7700000000000000000','text':'这是另一条视频的足够长的文字，不能保存到当前视频里面。'},
                    {'item_id':self.vid,'text':'太短'},
                    {'item_id':self.vid,'text':None},
                    {'item_id':self.vid,'text':'字'*60001}):
            with self.subTest(doc=repr(doc)[:50]),self.assertRaises(ValueError):
                qovia.transcribe(self.vid,requester=lambda *_:doc,token='fixture')


if __name__ == '__main__':
    unittest.main()
