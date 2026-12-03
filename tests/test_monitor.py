import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT=Path(os.environ.get('BAOKUAN_TEST_RUNTIME') or Path(__file__).resolve().parents[1]/'runtime')
sys.path.insert(0,str(ROOT))
import radar
import workbench
import monitor
import dy_worker
import focus


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old=radar.DATA
        radar.DATA=Path(self.tmp.name)
        self.db=radar.connect()
        self.creator=monitor.add_creator(self.db,{'profile_id':'legacy','url':'https://www.douyin.com/user/MS4wLjABabcdefghi'})
        self.id=self.creator['id']
        self.db.execute('update monitored_creators set added_epoch=1000 where id=?',(self.id,));self.db.commit()

    def tearDown(self):
        self.db.close();radar.DATA=self.old;self.tmp.cleanup()

    def item(self,ident,ts,likes=10,views=None):
        return {'aweme_id':ident,'url':'https://www.douyin.com/video/'+ident,
                'desc':'一条可验证的参考标题','author':'测试博主','published_at':'',
                'published_epoch':ts,'followers':100,'likes':likes,'views':views,
                'comments':0,'favorites':0,'shares':0,'duration':30,'cover':'','play_url':'https://example.com/video'}

    def response(self,items,complete=True):
        return {'ok':True,'items':items,'complete':complete,'resolved_url':'https://www.douyin.com/user/MS4wLjABabcdefghi'}

    def test_url_validation_and_duplicate_creator(self):
        self.assertEqual(monitor.normalize_creator_url('分享账号 https://v.douyin.com/abcde/ 请查看'),'https://v.douyin.com/abcde/')
        for url in ('https://evil.example/user/MS4wLjABabcdefghi','https://www.douyin.com/video/12345678901','https://user@douyin.com/user/MS4wLjABabcdefghi'):
            with self.assertRaises(ValueError):monitor.normalize_creator_url(url)
        again=monitor.add_creator(self.db,{'profile_id':'legacy','url':'https://douyin.com/user/MS4wLjABabcdefghi?foo=1'})
        self.assertEqual(again['id'],self.id)
        self.assertEqual(len(monitor.creators(self.db,'legacy')),1)
        monitor.set_enabled(self.db,self.id,'legacy',False)
        resumed=monitor.add_creator(self.db,{'profile_id':'legacy','url':'https://www.douyin.com/user/MS4wLjABabcdefghi'})
        self.assertEqual(resumed['id'],self.id)
        self.assertTrue(resumed['enabled'])

    def test_new_old_unknown_and_missing_data(self):
        items=[self.item('11111111111',1001,7,None),self.item('22222222222',900),self.item('33333333333',None)]
        message=monitor.scan_creator(self.db,self.id,'legacy',reader=lambda *_:self.response(items),at=2000)
        states={r['video_id']:r['state'] for r in self.db.execute('select * from monitored_videos')}
        self.assertEqual(states,{'11111111111':'queued','22222222222':'history','33333333333':'unknown_time'})
        self.assertIn('1 条新增',message)
        self.assertIsNone(self.db.execute('select views from videos where aweme_id=?',('11111111111',)).fetchone()[0])
        self.assertEqual(self.db.execute('select last_complete from monitored_creators').fetchone()[0],2000)

    def test_partial_response_and_existing_data_are_preserved(self):
        item=self.item('11111111111',1001,7,300)
        monitor.scan_creator(self.db,self.id,'legacy',reader=lambda *_:self.response([item]),at=2000)
        self.db.execute("update videos set transcript='我的原稿',note='保留的备注' where aweme_id=?",('11111111111',))
        self.db.execute("update monitored_videos set state='done' where video_id=?",('11111111111',));self.db.commit()
        item2=self.item('11111111111',1001,None,None)
        item2['desc']='';item2['author']=''
        message=monitor.scan_creator(self.db,self.id,'legacy',reader=lambda *_:self.response([item2],False),at=6000)
        row=self.db.execute('select * from videos where aweme_id=?',('11111111111',)).fetchone()
        self.assertEqual((row['transcript'],row['note'],row['likes'],row['views']),('我的原稿','保留的备注',7,300))
        self.assertEqual((row['desc'],row['author']),('一条可验证的参考标题','测试博主'))
        self.assertEqual(self.db.execute('select state from monitored_videos').fetchone()[0],'done')
        self.assertEqual(self.db.execute('select last_complete from monitored_creators').fetchone()[0],2000)
        self.assertIn('不完整',message)

    def test_analyze_new_video_and_do_not_repeat_completed(self):
        item=self.item('11111111111',1001)
        monitor.scan_creator(self.db,self.id,'legacy',reader=lambda *_:self.response([item]),at=2000)
        focus.save_relevance(self.db,'legacy','11111111111','related','测试中确认属于当前领域','manual')
        calls=[]
        def transcriber(row):
            calls.append('transcribe')
            return '这是足够长的一段用于测试的完整中文口播逐字稿内容，不应覆盖用户资料。',[{'start':0,'end':3,'text':'开头'}]
        def analyzer(db,vid,force=False,field=None):
            calls.append(('analyze',field,force));db.execute("update videos set analysis='{}',status='done' where aweme_id=?",(vid,));db.commit();return True
        self.assertEqual(monitor.analyze_queued(self.db,self.id,'legacy',transcriber=transcriber,analyzer=analyzer,at=2001),(1,0))
        self.assertTrue(monitor.video_status(self.db,'legacy','11111111111')['has_timestamps'])
        monitor.analyze_queued(self.db,self.id,'legacy',transcriber=transcriber,analyzer=analyzer,at=2002)
        self.assertEqual(len(calls),2)
        self.assertTrue(calls[1][2])

    def test_save_suggestion_is_idempotent_and_keeps_source(self):
        item=self.item('11111111111',1001)
        monitor.scan_creator(self.db,self.id,'legacy',reader=lambda *_:self.response([item]),at=2000)
        analysis={'summary':'一个待验证的想法','audience':'观众','gaps':'需要核实',
                  'adapted_topics':[{'title':'自己的新选题','opening':'开场','outline':['步骤一','步骤二'],'source_mechanism':'选题角度'}]}
        self.db.execute('update videos set analysis=? where aweme_id=?',(json.dumps(analysis,ensure_ascii=False),'11111111111'));self.db.commit()
        request={'profile_id':'legacy','id':'11111111111','index':0}
        one=monitor.save_suggestion(self.db,request);two=monitor.save_suggestion(self.db,request)
        self.assertEqual(one['id'],two['id'])
        self.assertEqual(one['source_ids'],['11111111111'])
        self.assertEqual(self.db.execute('select count(*) from production_topics').fetchone()[0],1)

    def test_login_failure_is_not_reported_as_empty_success(self):
        message=monitor.scan_creator(self.db,self.id,'legacy',reader=lambda *_:{'ok':False,'error':{'code':'NEED_LOGIN'}},at=2000)
        self.assertIn('登录',message)
        self.assertIsNone(self.db.execute('select last_complete from monitored_creators').fetchone()[0])

    def test_public_play_count_does_not_turn_missing_or_placeholder_into_zero(self):
        raw={'aweme_id':'11111111111','statistics':{'digg_count':0,'play_count':0},'author':{},'video':{}}
        item=dy_worker.public_item(raw)
        self.assertEqual(item['likes'],0)
        self.assertIsNone(item['views'])
        raw['statistics']['play_count']=531
        self.assertEqual(dy_worker.public_item(raw)['views'],531)

    def test_daily_scheduler_only_checks_when_due_and_honors_pause(self):
        now=time.time()
        self.db.execute('update monitored_creators set last_attempt=? where id=?',(now-monitor.DAY-1,self.id));self.db.commit()
        item=self.item('11111111111',1001)
        with patch.object(monitor,'_read_creator',return_value=self.response([item])) as reader, patch.object(monitor,'analyze_queued',return_value=(0,0)):
            monitor.run_scheduled();monitor.run_scheduled()
            self.assertEqual(reader.call_count,1)
            monitor.set_enabled(self.db,self.id,'legacy',False)
            self.db.execute('update monitored_creators set last_attempt=0 where id=?',(self.id,));self.db.commit()
            monitor.run_scheduled()
            self.assertEqual(reader.call_count,1)

    def test_like_sort_orders_known_values_and_keeps_unknown_last(self):
        items=[self.item('11111111111',1001,None),self.item('22222222222',1002,0),self.item('33333333333',1003,900)]
        monitor.scan_creator(self.db,self.id,'legacy',reader=lambda *_:self.response(items),at=2000)
        rows=workbench.list_refs(self.db,'legacy',scope='tracked',order='likes')['items']
        self.assertEqual([x['likes'] for x in rows],[900,0,None])

    def test_creator_scans_respect_existing_search_interval(self):
        other=monitor.add_creator(self.db,{'profile_id':'legacy','url':'https://www.douyin.com/user/MS4wLjABsecondtest'})
        with patch.object(monitor,'_read_creator',return_value=self.response([])) as reader:
            monitor.scan_creator(self.db,self.id,'legacy',at=2000)
            message=monitor.scan_creator(self.db,other['id'],'legacy',at=2050)
            self.assertIn('分钟后',message)
            self.assertEqual(reader.call_count,1)
            self.assertIsNone(monitor.creator(self.db,other['id'],'legacy')['last_attempt'])


if __name__=='__main__':unittest.main()
