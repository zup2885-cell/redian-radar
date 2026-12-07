"""Integration contracts for the live reference UI; isolated copy, no network or model calls."""
import importlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNTIME=Path(os.environ.get('BAOKUAN_TEST_RUNTIME') or Path(__file__).resolve().parents[1]/'runtime')
sys.path.insert(0,str(RUNTIME))


class LiveStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        prod_db=Path.home()/'Library/Application Support/BaokuanRadar/radar.sqlite3'
        if not prod_db.is_file():raise unittest.SkipTest('未找到本机快照库')
        source=sqlite3.connect(prod_db.as_uri()+'?mode=ro',uri=True)
        target=sqlite3.connect(root/'radar.sqlite3');source.backup(target);target.close();source.close()
        cls.radar=importlib.import_module('radar');cls.api=importlib.import_module('studio_api')
        cls.enterClassContext(patch.object(cls.radar,'DATA',root))
        cls.db=cls.radar.connect();cls.addClassCleanup(cls.db.close);cls.api.init_schema(cls.db)

    def test_01_real_metrics_and_comments(self):
        data=self.api.read(self.db,'/all',{}, {})
        self.assertEqual(len(data['library']),4)
        for v in data['library']:
            row=self.db.execute('select * from videos where aweme_id=?',(v['id'],)).fetchone()
            self.assertEqual(v['play'],row['views']);self.assertEqual(v['like'],row['likes'])
            self.assertEqual(v['cmt'],row['comments']);self.assertEqual(v['shares'],row['shares'])
            self.assertEqual(v['sample_count'],len(v['evidence']['comments']))
            self.assertEqual(''.join(x['text'] for x in v['transcript']),''.join((row['transcript'] or '').splitlines()))
            self.assertIsNone(v['mult'])
        self.assertEqual(sum(v['sample_count'] for v in data['library']),310)
        self.assertTrue(all(t['comment_count']>=2 for t in data['topics'] if t['source']=='评论选题'))
        self.assertTrue(any(t['source']=='拆解延伸' and t['outline'] for t in data['topics']))

    def test_02_persistent_favorite_and_no_duplicate(self):
        t=self.api.read(self.db,'/all',{}, {})['topics'][0]
        first=self.api.mutate(self.db,'/topics/fav',{'id':t['id'],'fav':True})
        second=self.api.mutate(self.db,'/topics/fav',{'id':t['id'],'fav':True})
        self.assertEqual(first['id'],second['id'])
        reopened=self.radar.connect()
        home=self.api.read(reopened,'/home',{},{});reopened.close()
        match=[f for f in home['favs'] if f['snapshot']['saved_id']==first['id']]
        self.assertEqual(len(match),1)
        topic=self.api.workbench.get_topic(self.db,first['id'])
        self.assertEqual(topic['source_ids'],[t['video_id']]);self.assertTrue(topic['document']['opening'])
        self.api.mutate(self.db,'/topics/fav',{'id':t['id'],'fav':False})
        self.assertFalse(any(f['id']==first['id'] for f in self.api.home(self.db,'legacy')['favs']))
        self.assertFalse(next(x for x in self.api.read(self.db,'/all',{}, {})['topics'] if x['id']==t['id'])['fav'])
        self.api.mutate(self.db,'/topics/fav',{'id':t['id'],'fav':True})
        self.assertTrue(any(f['id']==first['id'] for f in self.api.home(self.db,'legacy')['favs']))

    def test_03_notes_goal_and_restart(self):
        day=self.radar.today()
        self.api.mutate(self.db,'/home',{'action':'goal','goal':5})
        before={n['id'] for n in self.api.home(self.db,'legacy')['notes']}
        self.api.mutate(self.db,'/home',{'action':'add','day':day,'text':'隔离测试：试驾前核对车位','remind':True,'publish_time':'20:30'})
        reopened=self.radar.connect();home=self.api.home(reopened,'legacy');reopened.close()
        self.assertEqual(home['weekly_goal'],5)
        note=next(n for n in home['notes'] if n['id'] not in before)
        self.assertEqual(note['text'],'隔离测试：试驾前核对车位')
        self.api.mutate(self.db,'/home',{'action':'toggle','id':note['id']})
        self.assertEqual(next(n for n in self.api.home(self.db,'legacy')['notes'] if n['id']==note['id'])['done'],1)
        with self.assertRaises(ValueError):self.api.mutate(self.db,'/home',{'action':'goal','goal':0})
        with self.assertRaises(ValueError):self.api.mutate(self.db,'/home',{'action':'add','day':'bad','text':'x'})

    def test_04_profile_isolation(self):
        p=self.api.mutate(self.db,'/ips',{'IP名称':'隔离测试方向','一句话定位':'家用汽车'})
        self.api.mutate(self.db,'/ips/current',{'id':p['id']})
        self.assertEqual(self.api.home(self.db,p['id'])['favs'],[])
        self.assertEqual(self.api.home(self.db,p['id'])['notes'],[])
        self.assertEqual(self.api.library(self.db,p['id']),[])
        old=self.db.execute("select id from studio_notes where profile_id='legacy' limit 1").fetchone()[0]
        with self.assertRaises(ValueError):self.api.mutate(self.db,'/home',{'action':'toggle','id':old})
        self.api.mutate(self.db,'/ips/current',{'id':'legacy'})

    def test_05_project_and_recoverable_done(self):
        topic=self.api.mutate(self.db,'/projects',{'name':'隔离测试原创选题','source':'原创'})['project']
        self.assertEqual(topic['stage'],'ready')
        self.assertTrue(any(f['id']==topic['id'] and f['used'] for f in self.api.home(self.db,'legacy')['favs']))
        self.api.mutate(self.db,'/done_topics',{'title':'隔离测试做过的选题'})
        done=self.api.read(self.db,'/done_topics',{}, {})['done_topics'][0]
        self.api.mutate(self.db,'/done_topics/'+done['id'],{},'DELETE')
        self.assertFalse(any(t['id']==done['id'] for t in self.api.read(self.db,'/done_topics',{}, {})['done_topics']))

    def test_06_mark_done_on_a_recommendation(self):
        from urllib.parse import quote
        t=self.api.read(self.db,'/all',{}, {})['topics'][0]
        self.api.mutate(self.db,'/topics/'+quote(t['id'],safe='')+'/mark_done',{})
        self.assertTrue(any(x['title']==t['title'] for x in self.api.read(self.db,'/done_topics',{}, {})['done_topics']))

    def test_07_transcript_idea_keeps_outline_and_source(self):
        t=next(t for t in self.api.read(self.db,'/all',{}, {})['topics'] if t['source']=='拆解延伸')
        first=self.api.mutate(self.db,'/topics/fav',{'id':t['id'],'fav':True})
        again=self.api.mutate(self.db,'/topics/fav',{'id':t['id'],'fav':True})
        self.assertEqual(first['id'],again['id'])
        saved=self.api.workbench.get_topic(self.db,first['id'])
        self.assertEqual(saved['source_ids'],[t['video_id']]);self.assertEqual(saved['document']['outline'],t['outline'])
        self.api.mutate(self.db,'/topics/stage',{'id':first['id'],'stage':'published','published_url':'https://www.douyin.com/video/1234567890123456789'})
        self.assertGreaterEqual(self.api.home(self.db,'legacy')['weekly_published'],1)

    def test_08_follower_snapshots_and_boundaries(self):
        from datetime import date,timedelta
        # Exercise manual snapshots independently from any imported Excel data in the copied DB.
        self.radar.put(self.db,'own_account:legacy',{})
        day=date.fromisoformat(self.radar.today())
        for gap,n in [(7,1000),(1,1100),(0,1120)]:self.api.mutate(self.db,'/account-snapshots',{'day':(day-timedelta(days=gap)).isoformat(),'fans':n})
        metrics=self.api.read(self.db,'/account-snapshots',{}, {})['metrics']
        self.assertEqual((metrics['fans'],metrics['today'],metrics['week']),(1120,20,120))
        for value in (-1,True,1.5,'20'):
            with self.assertRaises(ValueError):self.api.mutate(self.db,'/account-snapshots',{'day':str(day),'fans':value})
        with self.assertRaises(ValueError):self.api.mutate(self.db,'/account-snapshots',{'day':str(day+timedelta(days=1)),'fans':1})
        self.assertIsNone(self.api.own_metrics(self.db,'unrelated')['fans'])

    def test_09_account_status_and_notes_persist(self):
        a=self.api.accounts(self.db,'legacy')[0]
        self.api.mutate(self.db,'/accounts/'+a['id'],{'status':'待确认','note':'隔离测试备注','mode':'数据','position':'汽车实测'},'PATCH')
        updated=next(x for x in self.api.accounts(self.db,'legacy') if x['id']==a['id'])
        self.assertEqual((updated['status'],updated['note'],updated['mode']),('待确认','隔离测试备注','数据'))
        self.assertFalse(updated['enabled'])

    def test_10_research_queue_pause_and_resume(self):
        import studio_research as queue
        ids=[a['id'] for a in self.api.accounts(self.db,'legacy')[:2]]
        queue.prepare(self.db,'legacy',{'creators':ids,'modes':{i:'数据' for i in ids},'range':0,'auto_summary':False})
        seen=[]
        def refresh(db,ident):
            seen.append(ident)
            if len(seen)==1:queue.pause(db,'legacy',True)
            return '隔离测试读取'
        queue.run(self.db,'legacy',refresh=refresh)
        self.assertEqual(seen,[ids[0]]);self.assertEqual(queue.state(self.db,'legacy')['status'],'paused')
        queue.prepare(self.db,'legacy',{'resume':True});queue.run(self.db,'legacy',refresh=lambda db,ident:seen.append(ident))
        self.assertEqual(seen,ids);self.assertEqual(queue.state(self.db,'legacy')['status'],'finished')
        with self.assertRaises(ValueError):queue.prepare(self.db,'legacy',{'creators':ids,'range':4})

    def test_11_categories_and_comment_hotspots(self):
        v=self.api.library(self.db,'legacy')[0]
        self.api.mutate(self.db,'/videos/category',{'id':v['id'],'category':'实车试驾'})
        self.assertEqual(self.api.video(self.db,'legacy',v['id'])['category'],'实车试驾')
        with self.assertRaises(ValueError):self.api.mutate(self.db,'/videos/category',{'id':v['id'],'category':'bad'})
        hots=self.api.hot_items(self.db,'legacy',self.radar.today())
        derived=[x for x in hots if x['source']=='对标评论线索']
        self.assertTrue(derived)
        self.assertTrue(all(x['heat'] is None and '条评论' in x['heat_label'] for x in derived))
        for t in self.api.recommendations(self.db,'legacy',self.api.library(self.db,'legacy')):
            if 'evidence_index' in t:
                v=self.api.video(self.db,'legacy',t['video_id'])
                self.assertFalse(v['idea_checks'][t['evidence_index']])

    def test_12_awake_process_released_after_error(self):
        import studio_research as queue
        from unittest.mock import patch,MagicMock
        row=self.api.accounts(self.db,'legacy')[0]
        queue.prepare(self.db,'legacy',{'creators':[row['id']],'keep_awake':True})
        child=MagicMock()
        with patch.object(queue.shutil,'which',return_value='/usr/bin/caffeinate'),patch.object(queue.subprocess,'Popen',return_value=child),patch.object(queue,'run_queue',side_effect=RuntimeError('isolated error')):
            with self.assertRaises(RuntimeError):queue.run(self.db,'legacy')
        child.terminate.assert_called_once();child.wait.assert_called_once()
        self.assertFalse(queue.state(self.db,'legacy')['awake_active'])

    def test_13_range_skips_old_work(self):
        import studio_research as queue,time
        from unittest.mock import MagicMock
        ident=self.api.accounts(self.db,'legacy')[0]['id']
        old=self.db.execute('select published_epoch from latest_creator_slots where creator_id=?',(ident,)).fetchone()[0]
        try:
            self.db.execute('update latest_creator_slots set published_epoch=? where creator_id=?',(time.time()-90*86400,ident));self.db.commit()
            queue.prepare(self.db,'legacy',{'creators':[ident],'range':7,'auto_summary':False})
            collect=MagicMock();queue.run(self.db,'legacy',refresh=lambda *a:'checked',collect=collect)
            collect.assert_not_called();self.assertEqual(queue.state(self.db,'legacy')['items'][0]['status'],'超出范围')
        finally:self.db.execute('update latest_creator_slots set published_epoch=? where creator_id=?',(old,ident));self.db.commit()

    def test_14_unverified_draft_can_be_saved_with_its_flag(self):
        for v in self.api.library(self.db,'legacy'):
            for index,flags in enumerate(v['idea_checks']):
                if not flags:continue
                saved=self.api.mutate(self.db,'/topics/fav',{'id':f"evidence:{v['id']}:{index}",'fav':True})
                doc=self.api.workbench.get_topic(self.db,saved['id'])['document']
                self.assertIn(flags[0],doc['risks']);return
        self.skipTest('This snapshot has no numeric claims awaiting verification')


if __name__=='__main__':unittest.main()
