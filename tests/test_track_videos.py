import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

sys.path.insert(0, str(Path(os.environ.get('BAOKUAN_TEST_RUNTIME') or Path(__file__).resolve().parents[1] / 'runtime')))
import radar, workbench, monitor, evidence


class TrackVideoTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.previous=radar.DATA;radar.DATA=Path(self.temp.name)
        self.db=radar.connect();self.now=datetime(2026,11,19,12,0,tzinfo=radar.CST)
        self.account={'status':'ready','logged_in':True,'last_search_at':0}

    def tearDown(self):
        self.db.close();radar.DATA=self.previous;self.temp.cleanup()

    def row(self,ident,days,likes,comments=None,views=None):
        return {'aweme_id':ident,'desc':'参考作品 '+ident,'author':'测试作者',
                'published_at':(self.now-timedelta(days=days)).isoformat() if days is not None else '',
                'likes':likes,'comments':comments,'views':views}

    def discover(self,query,rows):
        with patch.object(radar,'account',return_value=self.account),patch.object(radar,'now',return_value=self.now):
            return workbench.discover_track_videos(self.db,'legacy','汽车',query,
                reader=lambda action,q,limit,days:{'ok':True,'items':rows})

    def test_real_sample_sort_dates_and_unavailable_counts(self):
        rows=[self.row('11111111111',1,50,5),self.row('22222222222',2,500,None,None),
              self.row('33333333333',7,20),self.row('44444444444',8,999),
              self.row('55555555555',None,888),self.row('22222222222',2,400)]
        self.discover('新能源选车',rows)
        got=workbench.track_videos(self.db,'legacy','汽车')
        self.assertEqual([v['id'] for v in got['items']],['22222222222','11111111111','33333333333'])
        self.assertEqual(got['search']['last_success_query'],'新能源选车')
        self.assertIsNone(got['items'][0]['views']);self.assertIsNone(got['items'][0]['comments'])
        self.assertIn('2 条发布时间不明或不在近 7 天',got['search']['message'])
        self.assertEqual(self.db.execute('select count(*) from research_refs').fetchone()[0],0)

    def test_failure_preserves_previous_results_and_origin(self):
        self.discover('旧搜索词',[self.row('11111111111',1,12)])
        with patch.object(radar,'account',return_value=self.account),patch.object(radar,'now',return_value=self.now):
            with self.assertRaisesRegex(ValueError,'超时'):
                workbench.discover_track_videos(self.db,'legacy','汽车','新搜索词',reader=lambda *args:{'ok':False,'error':{'code':'TIMEOUT'}})
        doc=workbench.track_videos(self.db,'legacy','汽车')
        self.assertEqual(doc['search']['status'],'failed')
        self.assertEqual(doc['search']['query'],'新搜索词')
        self.assertEqual(doc['search']['last_success_query'],'旧搜索词')
        self.assertEqual([x['id'] for x in doc['items']],['11111111111'])

    def test_cooldown_prevents_network_read(self):
        account=dict(self.account,last_search_at=time.time()-2)
        reader=unittest.mock.Mock()
        with patch.object(radar,'account',return_value=account):
            with self.assertRaisesRegex(ValueError,'分钟后再试'):
                workbench.discover_track_videos(self.db,'legacy','汽车','汽车',reader=reader)
        reader.assert_not_called()
        self.assertIsNone(workbench.track_videos(self.db,'legacy','汽车')['search'])

    def test_reference_and_topic_keep_source_and_observation_time(self):
        self.discover('汽车',[self.row('11111111111',1,20,3)])
        saved=workbench.save_track_reference(self.db,'legacy','汽车','11111111111')
        self.assertEqual(saved['likes'],20)
        observed=self.db.execute('select observed_at from track_video_results').fetchone()[0]
        self.assertEqual(self.db.execute('select observed_at from research_observations').fetchone()[0],observed)
        topic=workbench.save_topic(self.db,{'profile_id':'legacy','document':{'title':'自己的选题'},'source_ids':[saved['id']]})
        self.assertEqual(topic['source_ids'],['11111111111'])
        self.assertEqual(topic['sources'][0]['url'],'https://www.douyin.com/video/11111111111')

    def test_empty_response_and_wrong_track_are_not_reported_as_success(self):
        self.discover('汽车',[self.row('11111111111',1,1)])
        with patch.object(radar,'account',return_value=self.account),patch.object(radar,'now',return_value=self.now):
            with self.assertRaisesRegex(ValueError,'不能确认'):
                workbench.discover_track_videos(self.db,'legacy','汽车','汽车',reader=lambda *args:{'ok':True,'items':[]})
        self.assertEqual(len(workbench.track_videos(self.db,'legacy','汽车')['items']),1)
        with patch.object(radar,'account',return_value=self.account),patch.object(radar,'now',return_value=self.now):
            with self.assertRaisesRegex(ValueError,'格式无法识别'):
                workbench.discover_track_videos(self.db,'legacy','汽车','汽车',reader=lambda *args:{'ok':True,'items':[{'bad':'row'}]})
        self.assertEqual(len(workbench.track_videos(self.db,'legacy','汽车')['items']),1)
        with self.assertRaises(ValueError):workbench.track_videos(self.db,'legacy','不存在')

    def test_queue_can_be_cancelled_without_losing_previous_results(self):
        self.discover('先前关键词',[self.row('11111111111',1,50)])
        with patch.object(radar,'account',return_value=self.account),patch.object(radar,'now',return_value=self.now):
            workbench.enqueue_track_videos(self.db,'legacy','汽车','新的关键词')
        queued=workbench.track_videos(self.db,'legacy','汽车')
        self.assertEqual(queued['search']['status'],'queued')
        self.assertEqual(queued['search']['last_success_query'],'先前关键词')
        workbench.cancel_track_videos(self.db,'legacy','汽车')
        cancelled=workbench.track_videos(self.db,'legacy','汽车')
        self.assertEqual(cancelled['search']['status'],'cancelled')
        self.assertEqual([x['id'] for x in cancelled['items']],['11111111111'])
        with self.assertRaises(ValueError):workbench.cancel_track_videos(self.db,'legacy','汽车')

    def test_scheduler_respects_cooldown_and_existing_video_priority(self):
        import collection
        with patch.object(radar,'account',return_value=self.account),patch.object(radar,'now',return_value=self.now):
            workbench.enqueue_track_videos(self.db,'legacy','汽车','新能源')
        reader=unittest.mock.Mock(return_value={'ok':True,'items':[self.row('11111111111',1,30)]})
        with patch.object(radar,'account',return_value=self.account),patch.object(collection,'run_next',return_value='已有参考任务在前'),patch.object(radar,'dy',reader):
            self.assertEqual(monitor.run_scheduled(),'已有参考任务在前')
        reader.assert_not_called()
        cooling=dict(self.account,last_search_at=time.time()-2)
        with patch.object(radar,'account',return_value=cooling),patch.object(collection,'run_next',return_value=None),patch.object(radar,'dy',reader):
            self.assertIn('等待读取',monitor.run_scheduled())
        reader.assert_not_called()
        self.assertEqual(workbench.track_videos(self.db,'legacy','汽车')['search']['status'],'queued')
        with patch.object(radar,'account',return_value=self.account),patch.object(radar,'now',return_value=self.now),patch.object(evidence,'run_next',return_value=None),patch.object(radar,'dy',reader):
            self.assertIn('读到 1 条',monitor.run_scheduled())
        reader.assert_called_once_with('search','新能源',30,7)
        self.assertEqual(workbench.track_videos(self.db,'legacy','汽车')['search']['status'],'done')


if __name__=='__main__':unittest.main()
