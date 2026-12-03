import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.environ.get('BAOKUAN_TEST_RUNTIME') or str(Path(__file__).resolve().parents[1] / 'runtime'))
import collection
import evidence
import qovia
import radar
import workbench


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old=radar.DATA;radar.DATA=Path(self.tmp.name)
        self.db=radar.connect()
        self.vid='7700000000000000123'
        self.add(self.vid)
        self.keys={'douyin':'fixture','xingtu':'fixture'}
        self.caption='家庭选车先看真实空间、续航与日常用车场景，再结合预算来比较。'

    def tearDown(self):
        self.db.close();radar.DATA=self.old;self.tmp.cleanup()

    def add(self,vid):
        workbench.import_link(self.db,{'profile_id':'legacy','url':'https://www.douyin.com/video/'+vid,'title':'家庭用车怎么选'})

    def request(self,path,params,key):
        vid=params['item_id']
        if path=='douyin/video_v2':return {'aweme_id':vid,'desc':'家庭用车怎么选','author':{'nickname':'真实作者'},'statistics':{'digg_count':21,'comment_count':1},'video':{}}
        if path=='xingtu/video_report':return {'extra':{'source_id':vid},'metrics':{'plays':2100,'finish_rate':.07}}
        if path=='douyin/comments':return {'items':[{'cid':'12345678','text':'后排空间如何？','likes':2}]}
        if path=='xingtu/video_transcript':return {'item_id':vid,'text':self.caption}
        raise AssertionError(path)

    def fetch(self,vid):return qovia.fetch(vid,requester=self.request,keys=self.keys)
    def transcribe(self,row):return qovia.transcribe(row['aweme_id'],requester=self.request,token='fixture')
    def run_one(self,**kwargs):
        return collection.run_next(self.db,reader=self.fetch,transcriber=self.transcribe,keys=self.keys,at=1000,**kwargs)

    def test_all_collected_videos_enter_queue_without_first_success_gate(self):
        for i in range(5):self.add(str(7700000000000000200+i))
        self.db.execute("insert into videos(aweme_id,platform) values('bili-test','bilibili')");self.db.commit()
        collection.queue_all(self.db)
        self.assertEqual(self.db.execute('select count(*) from collection_jobs').fetchone()[0],6)
        self.assertFalse(radar.setting(self.db,'evidence_pipeline_verified'))

    def test_five_fields_complete_independently_of_domain_or_model(self):
        with patch.object(evidence,'analyze',side_effect=AssertionError('data collection must not call the model')):
            self.run_one()
        status=collection.video_status(self.db,self.vid)
        self.assertTrue(status['complete']);self.assertEqual(status['status'],'complete')
        self.assertEqual(status['missing'],[])
        ref=workbench.get_ref(self.db,self.vid,'legacy')
        self.assertEqual((ref['views'],ref['finish_rate'],ref['likes']),(2100,.07,21))
        self.assertEqual(ref['transcript'],self.caption)
        self.assertEqual(len(evidence.get(self.db,'legacy',self.vid)['comments']),1)

    def test_no_key_means_visible_wait_and_no_upstream_requests(self):
        with patch.object(qovia,'fetch',side_effect=AssertionError('no API call allowed')):
            self.assertIsNone(collection.run_next(self.db,keys={'douyin':'','xingtu':''}))
        self.assertEqual(collection.summary(self.db)['waiting_connection'],1)
        self.assertEqual(self.db.execute('select attempts from collection_jobs').fetchone()[0],0)

    def test_no_metric_is_not_zero_and_failure_keeps_reason(self):
        real=self.request
        def request(path,params,key):
            if path=='xingtu/video_report':raise qovia.QoviaError('NOT_FOUND','星图未收录这条作品')
            return real(path,params,key)
        with patch.object(self,'request',side_effect=request):self.run_one()
        ref=workbench.get_ref(self.db,self.vid,'legacy')
        self.assertIsNone(ref['views']);self.assertIsNone(ref['finish_rate'])
        status=collection.video_status(self.db,self.vid)
        self.assertEqual(status['status'],'unavailable');self.assertIn('星图未收录',status['error'])
        self.assertEqual(status['missing'],['播放量','完播率'])

    def test_balance_failure_stops_whole_queue_without_asr(self):
        self.add('7700000000000000124')
        calls=[]
        def request(path,params,key):
            calls.append(path);raise qovia.QoviaError('BALANCE','Qovia 余额不足')
        with patch.object(self,'request',side_effect=request),patch.object(evidence,'local_transcribe',side_effect=AssertionError('must stop')):
            self.run_one()
        self.assertEqual(calls,['douyin/video_v2'])
        self.assertEqual(collection.summary(self.db)['blocked'],2)
        self.assertIsNone(self.run_one())

    def test_existing_user_transcript_and_notes_survive_refresh(self):
        self.db.execute("update videos set transcript='用户已修订的逐字稿',transcript_source='manual',note='自己的备注' where aweme_id=?",(self.vid,));self.db.commit()
        with patch.object(self,'transcribe',side_effect=AssertionError('must preserve')):self.run_one()
        row=self.db.execute('select transcript,note from videos where aweme_id=?',(self.vid,)).fetchone()
        self.assertEqual(tuple(row),('用户已修订的逐字稿','自己的备注'))

    def test_retry_calls_only_missing_endpoints(self):
        self.run_one()
        self.db.execute('update videos set views=null where aweme_id=?',(self.vid,));self.db.commit()
        collection.enqueue(self.db,self.vid)
        paths=[]
        def request(path,params,key):paths.append(path);return self.request(path,params,key)
        with patch.object(qovia,'request',side_effect=request):
            collection.run_next(self.db,keys=self.keys,at=2000)
        self.assertEqual(paths,['xingtu/video_report'])
        self.assertTrue(collection.video_status(self.db,self.vid)['complete'])

    def test_same_video_in_two_profiles_is_fetched_once(self):
        profile=workbench.profile(self.db,'legacy');profile['id']='second'
        self.db.execute('insert into research_profiles values(?,?,?,?)',('second',json.dumps(profile),'now','now'))
        self.db.execute("insert into research_refs values('second',?,'unassigned','',0,'测试','now','now')",(self.vid,));self.db.commit()
        with patch.object(qovia,'request',side_effect=self.request) as request:
            collection.run_next(self.db,keys=self.keys,transcriber=self.transcribe,at=1000)
            self.assertIsNone(collection.run_next(self.db,keys=self.keys,at=2000))
        self.assertEqual(request.call_count,3)
        self.assertEqual(len(evidence.get(self.db,'second',self.vid)['comments']),1)


if __name__=='__main__':unittest.main()
