"""Three-tool workflow contracts; isolated DB and injected sources, never production."""
import importlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNTIME=Path(os.environ.get('RADAR_TEST_RUNTIME') or Path(__file__).resolve().parents[1]/'runtime')
sys.path.insert(0,str(RUNTIME))

VID='7709121360047492394'
TEXT='今天试驾这台纯电汽车，先检查后排空间，再看看日常充电和真实续航。'


def report(db,pid,row,comments):
    quote=(row['transcript'] or '')[:15]
    return {'summary':'从实际口播提炼检查步骤。','structure':[{'part':'开头','quote':quote}],
      'audience_questions':[],'takeaways':[],'topics':[], 'limitations':'隔离测试，只核对文字材料。'}


class ToolsFlow(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        os.environ['BAOKUAN_DATA']=self.temp.name
        self.radar=importlib.import_module('radar');self.radar.DATA=Path(self.temp.name)
        self.api=importlib.import_module('studio_api');self.vb=importlib.import_module('video_breakdown')
        self.tools=importlib.import_module('video_tools');self.ev=importlib.import_module('evidence')
        self.db=self.radar.connect();self.api.init_schema(self.db)
        self.vb.import_links(self.db,'legacy','https://www.douyin.com/video/'+VID)
        self.radar.set_account(self.db,status='PLATFORM_BLOCKED',message='测试：本人完成验证')

    def tearDown(self):self.db.close();self.temp.cleanup()

    def job(self):return dict(self.db.execute('select * from video_tool_jobs where video_id=?',(VID,)).fetchone())
    def row(self):return dict(self.db.execute('select * from videos where aweme_id=?',(VID,)).fetchone())
    def doc(self,**stats):
        return {'platform':'douyin','kind':'video','title':'实际车评标题','author':'测试作者',
          'text':'这段简介不是逐字稿，不能拿来转成文字稿。','extraction_method':'first_party_public_jingxuan_ssr_json',
          'metadata':{'video_id':VID,'stats':stats,'duration_seconds':120},'retrieved_at':'2026-11-23T00:00:00Z'}

    def test_import_enqueues_once_and_survives_reconnect(self):
        self.tools.queue_all(self.db);self.tools.queue_all(self.db)
        self.assertEqual(self.db.execute('select count(*) from video_tool_jobs').fetchone()[0],1)
        reopened=self.radar.connect();self.assertEqual(reopened.execute('select status from video_tool_jobs').fetchone()[0],'queued');reopened.close()

    def test_blocked_network_never_becomes_transcript_or_success(self):
        def fail(url):raise ValueError('DNS 地址检查拦截')
        self.tools.run_next(self.db,extractor=fail)
        self.assertEqual(self.job()['status'],'waiting_login')
        self.assertFalse(self.row()['transcript'])
        stages=json.loads(self.job()['stages']);self.assertEqual(stages['sharextract']['status'],'failed')
        self.assertEqual(stages['mediacrawler']['status'],'purpose_required')
        self.assertFalse(self.ev.get(self.db,'legacy',VID))

    def test_metadata_import_is_not_transcript(self):
        self.tools.run_next(self.db,extractor=lambda url:self.doc(play_count=100,digg_count=5))
        row=self.row();self.assertEqual(row['views'],100);self.assertEqual(row['likes'],5)
        self.assertEqual(row['desc'],'实际车评标题');self.assertFalse(row['transcript'])
        self.assertEqual(self.job()['status'],'waiting_login')

    def test_unknown_invalid_numbers_and_zero_views(self):
        self.tools.apply_share(self.db,'legacy',VID,self.doc(play_count=0,digg_count=12))
        self.assertIsNone(self.row()['views']);self.assertEqual(self.row()['likes'],12)
        for value in [True,-1,float('nan'),float('inf'),'5万',9007199254740992]:
            self.assertIsNone(self.tools.number(value,True))
        self.assertEqual(self.tools.number(0,True),0)

    def test_other_work_cannot_overwrite_data(self):
        doc=self.doc(play_count=100);doc['metadata']['video_id']='7709121360047492395'
        with self.assertRaises(ValueError):self.tools.apply_share(self.db,'legacy',VID,doc)
        self.assertIsNone(self.row()['views'])

    def test_existing_verified_metrics_and_manual_title_are_kept(self):
        self.db.execute('update videos set views=1000,likes=88,desc=? where aweme_id=?',('我的标题',VID));self.db.commit()
        self.tools.apply_share(self.db,'legacy',VID,self.doc(play_count=500,digg_count=2))
        self.assertEqual(self.row()['views'],1000);self.assertEqual(self.row()['desc'],'我的标题')

    def test_transcript_to_validated_analysis_and_no_duplicate_model_call(self):
        self.vb.save_transcript(self.db,'legacy',VID,TEXT)
        self.tools.run_next(self.db,extractor=lambda url:self.fail('must reuse transcript'),analyzer=report)
        self.assertEqual(self.job()['status'],'done');self.assertTrue(self.ev.get(self.db,'legacy',VID)['report'])
        self.tools.enqueue(self.db,'legacy',VID,retry=True)
        self.tools.run_next(self.db,analyzer=lambda *a:self.fail('must reuse report'))
        self.assertEqual(self.job()['status'],'done')

    def test_source_then_media_then_analysis_automatic(self):
        self.db.execute('update videos set play_url=? where aweme_id=?',('https://v.douyinvod.com/media.mp4',VID));self.db.commit()
        with patch.object(self.ev,'_valid_url',return_value=True):
            self.tools.run_next(self.db,extractor=lambda url:self.doc(play_count=100),
                collector=lambda *a:{'status':'obtained','reason':'测试资料'},transcriber=lambda row:(TEXT,'whisper'),analyzer=report)
        self.assertEqual(self.job()['status'],'done');self.assertEqual(self.row()['transcript_source'],'whisper')
        self.assertEqual(json.loads(self.job()['stages'])['whisper']['status'],'obtained')

    def test_retry_is_bounded_even_after_queue_scans(self):
        self.vb.save_transcript(self.db,'legacy',VID,TEXT)
        def fail(*a):raise ValueError('模型未连接')
        for t in [1000,10000,100000]:self.tools.run_next(self.db,at=t,analyzer=fail)
        self.assertEqual(self.job()['status'],'failed');self.assertEqual(self.job()['attempts'],3)
        self.tools.queue_all(self.db)
        self.assertEqual(self.job()['status'],'failed');self.assertFalse(self.tools.pending(self.db,200000))

    def test_media_failure_keeps_specific_reason_for_retry(self):
        self.db.execute('update videos set play_url=? where aweme_id=?',('https://v.douyinvod.com/media.mp4',VID));self.db.commit()
        def fail(row):raise ValueError('公网域名解析暂时不可用。')
        self.tools.run_next(self.db,extractor=lambda url:self.doc(),collector=lambda *a:{'status':'reused'},transcriber=fail)
        self.assertEqual(self.job()['status'],'retry')
        self.assertEqual(self.job()['error'],'公网域名解析暂时不可用。')
        self.assertFalse(self.row()['transcript'])

    def test_remote_whisper_preserves_real_time_segments(self):
        doc={'text':TEXT,'duration':15.5,'segments':[{'start':0,'end':8,'text':TEXT[:15]},
             {'start':8,'end':15.5,'text':TEXT[15:]},{'start':-1,'end':4,'text':'invalid'}]}
        with patch.object(self.ev,'local_transcribe',return_value=doc):
            text,source=self.tools.transcribe_whisper(self.db,self.row())
        saved=self.db.execute('select * from breakdown_transcripts where video_id=?',(VID,)).fetchone()
        self.assertEqual((text,source),(TEXT,'whisper'))
        self.assertEqual(saved['duration'],15.5)
        self.assertEqual(len(json.loads(saved['segments'])),2)

    def test_manual_material_resumes_waiting_job(self):
        self.tools.run_next(self.db,extractor=lambda url:self.doc())
        self.vb.save_transcript(self.db,'legacy',VID,TEXT);self.tools.queue_all(self.db)
        self.assertEqual(self.job()['status'],'queued')
        self.tools.run_next(self.db,analyzer=report);self.assertEqual(self.job()['status'],'done')

    def test_recover_and_pause(self):
        self.db.execute("update video_tool_jobs set status='running'");self.db.commit()
        self.tools.recover(self.db);self.assertEqual(self.job()['status'],'queued')
        self.radar.put(self.db,'video_tools_auto',False)
        self.assertFalse(self.tools.pending(self.db));self.assertIsNone(self.tools.run_next(self.db))

    def test_removed_item_is_cancelled(self):
        self.vb.remove_item(self.db,'legacy',VID)
        self.tools.run_next(self.db);self.assertEqual(self.job()['status'],'cancelled')

    def test_crawler_export_validates_identity_and_merges_comments(self):
        records=[{'aweme_id':VID,'desc':'汽车讲解','liked_count':'12'},
            {'aweme_id':VID,'comment_id':'12345678','content':'这台车后排空间够吗？','digg_count':'3','sub_comment_count':'2'}]
        result=self.tools.import_crawler_export(self.db,'legacy',VID,records)
        self.assertEqual(result['comments_imported'],1);self.assertEqual(self.row()['likes'],12)
        self.assertEqual(self.ev.get(self.db,'legacy',VID)['comments'][0]['replies'],2)
        records[1]['aweme_id']='7709121360047492395'
        with self.assertRaises(ValueError):self.tools.import_crawler_export(self.db,'legacy',VID,records)

    def test_scope_is_checked_for_retry(self):
        with self.assertRaises(ValueError):self.tools.enqueue(self.db,'other-profile',VID,retry=True)

    def test_scheduler_uses_pipeline_before_latest_refresh(self):
        with patch.object(self.tools,'run_next',return_value='自动流程测试') as execute:
            self.assertEqual(self.radar.run_tick(self.db),'自动流程测试');execute.assert_called_once()

    def test_public_tool_invocation_is_shell_free(self):
        from unittest.mock import MagicMock
        process=MagicMock();process.communicate.return_value=('{}','');process.returncode=0
        process.__enter__.return_value=process
        with patch.object(self.tools.subprocess,'Popen',return_value=process) as popen:
            self.tools.run(['python','-m','sharextract','https://www.douyin.com/video/'+VID])
            self.assertIsInstance(popen.call_args.args[0],list);self.assertNotIn('shell',popen.call_args.kwargs)

    def test_confirmed_personal_learning_is_accepted(self):
        import mediacrawler_adapter as adapter
        self.assertFalse(adapter.permitted(self.db))
        self.radar.put(self.db,'video_tools_mediacrawler_authorization',{'kind':'noncommercial-learning','reference':'用户明确确认个人学习研究'})
        self.assertTrue(adapter.permitted(self.db))
        with patch.object(adapter,'collect',return_value='隔离采集测试') as collect:
            self.tools.run_next(self.db,extractor=lambda url:self.doc(),interactive=False)
            collect.assert_not_called()  # Timers never pop a login browser.
        self.tools.enqueue(self.db,'legacy',VID,retry=True)
        with patch.object(adapter,'collect',return_value='隔离采集测试') as collect:
            self.tools.run_next(self.db,extractor=lambda url:self.doc(),interactive=True)
            collect.assert_called_once_with(self.db,'legacy',VID)

    def test_crawler_cannot_execute_without_confirmed_use(self):
        import mediacrawler_adapter as adapter
        with self.assertRaises(ValueError):adapter.collect(self.db,'legacy',VID)


if __name__=='__main__':unittest.main()
