import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import ModuleType

ROOT=Path(os.environ.get('BAOKUAN_TEST_RUNTIME') or Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
import radar
import workbench
import monitor
import evidence
import dy_worker


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.old=radar.DATA
        radar.DATA=Path(self.temp.name)
        self.db=radar.connect()
        self.vid='7702391916532403519'
        self.item={'aweme_id':self.vid,'desc':'同样预算该怎么选','author':'测试博主','url':'https://www.douyin.com/video/'+self.vid,
                   'likes':2258,'views':None,'comments':120,'favorites':3,'shares':5,'followers':500,
                   'duration':60,'play_url':'https://example.com/video','published_at':'','cover':''}
        workbench.save_public_items(self.db,'legacy',[self.item],'测试')
        self.db.execute("update videos set note='原有笔记' where aweme_id=?",(self.vid,));self.db.commit()
        self.comment={'id':'123456789','text':'家用选车更看重空间和续航吗？','likes':12,'replies':2}
        self.transcript='同样的预算，家用选车需要先比较空间和续航，再考虑实际价格。'
        self.report={'summary':'这条内容比较家用选车需求。',
          'structure':[{'part':'先比较需求','quote':'先比较空间和续航'}],
          'audience_questions':[{'point':'关心空间与续航','quote':'更看重空间和续航吗'}],
          'takeaways':[{'point':'用需求作比较','how':'结合自己的实测说明。','source':'transcript','quote':'先比较空间和续航'}],
          'topics':[{'title':'家用选车怎么比较空间','angle':'从实际使用需求出发','opening':'买车先看哪些空间？','outline':['说明需求','比较空间']}],
          'limitations':'仅为部分评论，未看画面。'}

    def tearDown(self):
        self.db.close();radar.DATA=self.old;self.temp.cleanup()

    def response(self,comments=None,received=True):
        return {'ok':True,'items':[self.item], 'comments':[self.comment] if comments is None else comments,'comments_received':received}

    def run_complete(self):
        evidence.enqueue(self.db,'legacy',self.vid)
        return evidence.run_next(self.db,reader=lambda _:self.response(),transcriber=lambda _:self.transcript,
                                 analyzer=lambda *_:self.report,at=10000)

    def test_complete_keeps_data_and_saves_topic_once(self):
        self.assertIn('生成',self.run_complete())
        doc=evidence.get(self.db,'legacy',self.vid)
        row=self.db.execute('select * from videos where aweme_id=?',(self.vid,)).fetchone()
        self.assertEqual(doc['status'],'done');self.assertEqual(doc['comments'][0]['text'],self.comment['text'])
        self.assertIsNone(row['views']);self.assertEqual(row['likes'],2258)
        self.assertEqual(row['note'],'原有笔记');self.assertEqual(row['transcript'],self.transcript)
        self.assertTrue(radar.setting(self.db,'evidence_pipeline_verified'))
        topic1=evidence.save_suggestion(self.db,{'profile_id':'legacy','id':self.vid,'index':0})
        topic2=evidence.save_suggestion(self.db,{'profile_id':'legacy','id':self.vid,'index':0})
        self.assertEqual(topic1['id'],topic2['id'])
        material=json.loads(self.db.execute('select report_material from reference_evidence').fetchone()[0])
        self.assertEqual(material['comments'],[self.comment['text']])

    def test_cooldown_keeps_queue_and_does_not_fetch(self):
        radar.set_account(self.db,last_search_at=1000)
        evidence.enqueue(self.db,'legacy',self.vid)
        result=evidence.run_next(self.db,reader=lambda _:self.fail('must not read'),at=1100)
        self.assertIn('间隔',result)
        self.assertEqual(evidence.get(self.db,'legacy',self.vid)['status'],'queued')

    def test_no_comments_or_transcript_never_claims_complete(self):
        evidence.enqueue(self.db,'legacy',self.vid)
        def fail(_):raise ValueError('没有取得音频')
        result=evidence.run_next(self.db,reader=lambda _:self.response([],False),transcriber=fail,at=10000)
        doc=evidence.get(self.db,'legacy',self.vid)
        self.assertIn('没有',result);self.assertEqual(doc['status'],'partial')
        self.assertIsNone(doc['report']);self.assertFalse(radar.setting(self.db,'evidence_pipeline_verified'))
        self.assertEqual(self.db.execute('select note from videos').fetchone()[0],'原有笔记')

    def test_old_material_survives_failed_refresh(self):
        self.run_complete()
        before=evidence.get(self.db,'legacy',self.vid)
        evidence.enqueue(self.db,'legacy',self.vid)
        evidence.run_next(self.db,reader=lambda _:{'ok':False,'error':{'code':'TIMEOUT'}},at=15000)
        after=evidence.get(self.db,'legacy',self.vid)
        self.assertEqual(after['status'],'failed')
        self.assertEqual(after['report'],before['report']);self.assertEqual(after['comments'],before['comments'])
        self.assertEqual(self.db.execute('select transcript from videos').fetchone()[0],self.transcript)

    def test_fabricated_comment_quote_is_rejected(self):
        report=dict(self.report,audience_questions=[{'point':'虚构','quote':'没有出现过的评论内容'}])
        with self.assertRaises(ValueError):evidence.validate_report(report,self.item['desc'],self.transcript,[self.comment['text']])
        evidence.enqueue(self.db,'legacy',self.vid)
        result=evidence.run_next(self.db,reader=lambda _:self.response(),transcriber=lambda _:self.transcript,
                                 analyzer=lambda *_:report,at=10000)
        self.assertIn('分析未完成',result)
        self.assertIsNone(evidence.get(self.db,'legacy',self.vid)['report'])
        self.assertFalse(radar.setting(self.db,'evidence_pipeline_verified'))

    def test_existing_manual_transcript_is_not_replaced(self):
        self.db.execute('update videos set transcript=? where aweme_id=?',(self.transcript,self.vid));self.db.commit()
        evidence.enqueue(self.db,'legacy',self.vid)
        evidence.run_next(self.db,reader=lambda _:self.response(),transcriber=lambda _:self.fail('must preserve'),
                          analyzer=lambda *_:self.report,at=10000)
        self.assertEqual(self.db.execute('select transcript from videos').fetchone()[0],self.transcript)

    def test_account_challenge_is_paused(self):
        evidence.enqueue(self.db,'legacy',self.vid)
        evidence.run_next(self.db,reader=lambda _:{'ok':False,'error':{'code':'PLATFORM_BLOCKED'}},at=10000)
        self.assertEqual(radar.account(self.db)['status'],'PLATFORM_BLOCKED')
        self.assertEqual(evidence.get(self.db,'legacy',self.vid)['status'],'failed')

    def test_comments_are_bounded_identity_free_and_match_work(self):
        data={'status_code':0,'comments':[{'cid':'12345678','text':'一个真实评论','aweme_id':self.vid,
             'digg_count':3,'reply_comment_total':0,'user':{'nickname':'不应保存'}},
             {'cid':'22345678','text':'另一个作品','aweme_id':'11111111111'}]}
        result=dy_worker.clean_comments(data,self.vid)
        self.assertEqual(result,[{'id':'12345678','text':'一个真实评论','likes':3,'replies':0}])
        self.assertIsNone(dy_worker.clean_comments({'status_code':429,'comments':[]},self.vid))

    def test_zero_platform_comments_needs_explicit_empty_response(self):
        self.item['comments']=0
        evidence.enqueue(self.db,'legacy',self.vid)
        evidence.run_next(self.db,reader=lambda _:self.response([],True),transcriber=lambda _:self.transcript,
                          analyzer=lambda *_:dict(self.report,audience_questions=[]),at=10000)
        self.assertEqual(evidence.get(self.db,'legacy',self.vid)['comments_status'],'empty')
        self.assertEqual(evidence.get(self.db,'legacy',self.vid)['status'],'done')

    def test_empty_recommendations_do_not_verify_pipeline(self):
        report=dict(self.report,takeaways=[],topics=[])
        evidence.enqueue(self.db,'legacy',self.vid)
        evidence.run_next(self.db,reader=lambda _:self.response(),transcriber=lambda _:self.transcript,
                          analyzer=lambda *_:report,at=10000)
        self.assertEqual(evidence.get(self.db,'legacy',self.vid)['status'],'partial')
        self.assertFalse(radar.setting(self.db,'evidence_pipeline_verified'))

    def test_scheduler_gives_queued_reference_priority(self):
        import collection
        evidence.enqueue(self.db,'legacy',self.vid)
        with patch.object(collection,'run_next',return_value='等待资料补齐。'), \
             patch.object(monitor,'scan_creator',side_effect=AssertionError('must wait')):
            self.assertIn('等待',monitor.run_scheduled())

    def test_find_by_exact_video_id_for_direct_link(self):
        matches=workbench.list_refs(self.db,'legacy',self.vid,'all')
        self.assertEqual([item['id'] for item in matches['items']],[self.vid])

    def test_browser_observes_only_matching_platform_responses(self):
        vid=self.vid
        class Response:
            def __init__(self,url,body):self.url=url;self.body=body;self.status=200
            async def json(self):return self.body
        class Locator:
            async def count(self):return 0
        class Mouse:
            async def wheel(self,*_):pass
        class Page:
            mouse=Mouse()
            def on(self,event,callback):self.callback=callback
            async def goto(self,*_,**__):
                self.callback(Response('https://www.douyin.com/aweme/v1/web/aweme/detail/?aweme_id='+vid,
                                       {'status_code':0,'aweme_detail':{'aweme_id':vid,'statistics':{'play_count':0}}}))
                self.callback(Response('https://www.douyin.com/aweme/v1/web/comment/list/?aweme_id=99999999999',
                                       {'status_code':0,'comments':[{'cid':'12345678','text':'其他作品'}]}))
                self.callback(Response('https://evil.test/aweme/v1/web/comment/list/?aweme_id='+vid,
                                       {'status_code':0,'comments':[{'cid':'12345679','text':'其他来源'}]}))
                self.callback(Response('https://www.douyin.com/aweme/v1/web/comment/list/?aweme_id='+vid,
                                       {'status_code':0,'comments':[{'cid':'12345680','aweme_id':vid,'text':'真实来源评论','user':{'nickname':'不保存'}}]}))
            def locator(self,_):return Locator()
            async def wait_for_timeout(self,_):await asyncio.sleep(0)
        class Context:
            pages=[Page()]
            async def cookies(self):return []
            async def close(self):pass
        class Playwright:
            async def __aenter__(self):return object()
            async def __aexit__(self,*_):pass
        module=ModuleType('playwright.async_api');module.async_playwright=lambda:Playwright()
        async def open_fake(*_,**__):return Context()
        with patch.dict(sys.modules,{'playwright':ModuleType('playwright'),'playwright.async_api':module}), \
             patch.object(dy_worker,'open_profile',open_fake):
            rows,comments,state=dy_worker.browser_evidence(Path(self.temp.name),Path(self.temp.name)/'cookies.json',vid)
        self.assertEqual(len(rows),1)
        self.assertEqual([c['text'] for c in comments],['真实来源评论'])
        self.assertNotIn('user',comments[0]);self.assertTrue(state['comments_received'])

if __name__=='__main__':unittest.main()
