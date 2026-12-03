"""Isolated unit & integration tests for 视频拆解 (video_breakdown)."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


class VideoBreakdownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix='baokuan_vb_test_'))
        # Set BAOKUAN_DATA BEFORE importing runtime modules to guarantee production isolation.
        os.environ['BAOKUAN_DATA'] = str(cls.tmp_dir)
        root = Path(__file__).resolve().parents[1]
        if str(root / 'runtime') not in sys.path:
            sys.path.insert(0, str(root / 'runtime'))
        import radar
        import studio_api
        import video_breakdown
        import workbench
        import evidence
        import latest
        import monitor
        import track_hot

        cls.radar = radar
        cls.studio_api = studio_api
        cls.vb = video_breakdown
        cls.workbench = workbench
        cls.evidence = evidence
        cls.latest = latest
        cls.monitor = monitor
        cls.track_hot = track_hot

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def _fresh_db(self):
        db_file = self.tmp_dir / 'radar.sqlite3'
        if db_file.exists():
            db_file.unlink()
        db = self.radar.connect()
        self.studio_api.init_schema(db)
        pid = self.studio_api.current(db)
        self.radar.put(db, 'latest_only', True)
        self.radar.put(db, 'qovia_connection_state', {'douyin': False, 'xingtu': False})
        self.radar.put(db, f'recommendation_setup:{pid}', {
            'profile': {
                'field': '汽车：品牌、人物与事件故事；普通人的选车与用车知识；实车试驾与车型评测',
                'audience': '对汽车品牌和行业故事感兴趣，以及有选车、用车需求的普通观众',
                'keywords': ['汽车', '品牌故事', '选车', '试驾'],
            },
            'source_ids': [],
            'confirmed_at': '2026-11-22T17:50:41+08:00',
        })
        return db, pid

    def _seed_tracked_video(self, db, pid, vid='7709365318379982122', with_old_report=True):
        now = self.workbench.stamp()
        db.execute(
            '''insert into monitored_creators(id,profile_id,url,display_name,added_epoch,enabled)
               values('c1',?,'https://www.douyin.com/user/MS4wLjABAAAA1234567890','说车的阿飞',1700000000,1)''',
            (pid,),
        )
        transcript = '很多人买豪华车先看标志，但老雷克萨斯最打动人的是长期可靠性。\n今天我们从创始人故事讲到二手车真实保养成本。'
        db.execute(
            '''insert into videos(aweme_id,day,keyword,url,desc,author,likes,comments,views,platform,status,transcript,transcript_source,published_at,created_at,updated_at)
               values(?,'2026-11-19','汽车',?,'老雷克萨斯为什么越开越顺手','说车的阿飞',5200,180,98000,'douyin','done',?,'qovia-xingtu','2026-11-19T10:00:00+08:00',?,?)''',
            (vid, f'https://www.douyin.com/video/{vid}', transcript, now, now),
        )
        db.execute(
            '''insert into latest_creator_slots(creator_id,video_id,published_epoch,checked_at,error)
               values('c1',?,1795000000,?,'')''',
            (vid, now),
        )
        db.execute(
            '''insert into monitored_videos(creator_id,video_id,first_seen,published_epoch,state,error)
               values('c1',?,1795000000,1795000000,'done','')''',
            (vid,),
        )
        db.execute(
            '''insert into research_refs(profile_id,video_id,role,judgement,selected,origin,added_at,updated_at)
               values(?,?,'unassigned','',0,'对标博主',?,?)''',
            (pid, vid, now, now),
        )
        comments = [
            {'text': '二手老雷克萨斯保养到底贵不贵？', 'likes': 320},
            {'text': '我开了十年还没大修过', 'likes': 15},
            {'text': '保养到底贵不贵，配件好买吗？', 'likes': 45},
        ]
        if with_old_report:
            old_report = {
                'summary': '旧女性车主视角的拆解总结。',
                'structure': [{'part': '开头', 'quote': '很多人买豪华车先看标志'}],
                'audience_questions': [{'point': '关心保养费用', 'quote': '二手老雷克萨斯保养到底贵不贵？'}],
                'takeaways': [{'point': '先讲反差观点', 'how': '开场抛反差', 'source': 'transcript', 'quote': '很多人买豪华车先看标志'}],
                'topics': [{'title': '老豪华车十年保养账单', 'angle': '普通人用车成本', 'opening': '很多人买豪华车先看标志，但十年后最关键的是保养账单。', 'outline': ['先看易损件', '再看工时费']}],
                'limitations': '仅基于3条评论样本，不能代表全部观众。',
            }
            mat = {'title': '老雷克萨斯为什么越开越顺手', 'transcript': transcript, 'comments': [c['text'] for c in comments]}
            db.execute(
                '''insert into reference_evidence(profile_id,video_id,status,requested_at,updated_at,comments,comments_status,comments_at,report,report_version,report_at,report_material)
                   values(?,?,'done',1795000000,?,?,'sample','2026-11-19T11:00:00+08:00',?,'oldver01','2026-11-19T11:05:00+08:00',?)''',
                (pid, vid, now, json.dumps(comments, ensure_ascii=False), json.dumps(old_report, ensure_ascii=False), json.dumps(mat, ensure_ascii=False)),
            )
        db.commit()
        return vid

    def test_01_import_links_dedup_limit_and_homepage_isolation(self):
        db, pid = self._fresh_db()
        tracked_vid = self._seed_tracked_video(db, pid)

        def fake_resolver(url):
            if 'shortA' in url:
                return '7711111111111111111'
            return '7722222222222222222'

        raw = (
            '9.82 看看这台纯电轿跑 https://v.douyin.com/shortA/ 复制此链接，打开Dou音搜索，直接观看视频！\n'
            'https://www.douyin.com/video/7711111111111111111\n'
            f'https://www.douyin.com/video/{tracked_vid}'
        )
        res = self.vb.import_links(db, pid, raw, resolver=fake_resolver)
        self.assertEqual(res['count'], 2)
        # Tracked video must stay tracked, not duplicated as standalone
        lib = self.studio_api.library(db, pid)
        self.assertEqual([v['id'] for v in lib], [tracked_vid])

        vb_state = self.vb.build(db, pid, lib)
        self.assertEqual(vb_state['counts']['total'], 2)
        self.assertEqual(vb_state['counts']['creator'], 1)
        self.assertEqual(vb_state['counts']['standalone'], 1)
        by_id = {x['id']: x for x in vb_state['items']}
        self.assertEqual(by_id['7711111111111111111']['source_kind'], 'manual_link')
        self.assertTrue(by_id['7711111111111111111']['removable'])
        self.assertFalse(by_id[tracked_vid]['removable'])

        # Max 10 links limit
        too_many = '\n'.join(f'https://www.douyin.com/video/77100000000000000{i:02d}' for i in range(11))
        with self.assertRaises(ValueError):
            self.vb.import_links(db, pid, too_many)
        db.close()

    def test_02_import_from_track_hot_reads_results_table_and_isolates_home(self):
        db, pid = self._fresh_db()
        now = self.workbench.stamp()
        hot_vid = '7733333333333333333'
        doc = {
            'aweme_id': hot_vid,
            'desc': '实测腾势N8冬天高速续航掉了多少？',
            'author': '实测车评人',
            'url': f'https://www.douyin.com/video/{hot_vid}',
            'likes': 12345,
            'comments': 432,
            'favorites': 999,
            'shares': 210,
            'views': None,
            'duration': 95.5,
            'published_at': '2026-11-21T12:00:00+08:00',
            'cover': '',
            'play_url': '',
            'author_sec_uid': '',
        }
        db.execute(
            '''insert into track_video_searches(profile_id,track,query,status,message,started_at,finished_at,last_success_at,last_success_query)
               values(?,'汽车','腾势 N8','done','ok',?,?,?,?)''',
            (pid, now, now, now, '腾势 N8'),
        )
        db.execute(
            '''insert into track_video_results(profile_id,track,video_id,position,observed_at,document)
               values(?,'汽车',?,1,?,?)''',
            (pid, hot_vid, now, json.dumps(doc, ensure_ascii=False)),
        )
        db.commit()

        out = self.studio_api.mutate(db, '/breakdown/import-track-hot', {'video_id': hot_vid})
        self.assertTrue(out['ok'])
        self.assertEqual(out['id'], hot_vid)
        # Must not appear in homepage creator library
        self.assertEqual(self.studio_api.library(db, pid), [])
        items = {x['id']: x for x in out['video_breakdown']['items']}
        self.assertIn(hot_vid, items)
        self.assertEqual(items[hot_vid]['source_kind'], 'track_hot')
        self.assertEqual(items[hot_vid]['title'], '实测腾势N8冬天高速续航掉了多少？')
        self.assertEqual(items[hot_vid]['like'], 12345)
        db.close()

    def test_03_local_video_profile_isolation_meta_and_remove_preserves_saved_topics(self):
        db, pid = self._fresh_db()
        other_pid = 'profile_other_test'
        other_doc = {
            'id': other_pid, 'name': '其他账号', 'field': '科技数码', 'audience': '数码用户',
            'format': '口播', 'keywords': ['手机'], 'creators': [], 'materials': [], 'constraints': '',
        }
        now = self.workbench.stamp()
        db.execute('insert into research_profiles values(?,?,?,?)', (other_pid, json.dumps(other_doc, ensure_ascii=False), now, now))
        db.commit()

        vid = self.vb.create_local_video(db, pid, 'test_drive.mp4', title='本地实拍底盘测试', author='阿祖草稿')
        # Owner profile can read ref; another profile cannot
        ref = self.workbench.get_ref(db, vid, pid)
        self.assertEqual(ref['platform'], 'local')
        self.assertIsNone(ref['benchmark'])
        with self.assertRaises(ValueError):
            self.workbench.get_ref(db, vid, other_pid)

        # Even if latest_only is False, local video must not enter Douyin library
        self.radar.put(db, 'latest_only', False)
        self.assertEqual(self.studio_api.library(db, pid), [])
        self.radar.put(db, 'latest_only', True)

        # Save transcript and meta via studio_api.mutate (verifies no duplicate 'ok' bug)
        ts_res = self.studio_api.mutate(db, '/breakdown/transcript', {
            'video_id': vid,
            'transcript': '[00:05] 今天试驾这台车最意外的是过减速带的底盘表现。\n[12:99] 这行不是合法时间戳，应原样保留，不能吞掉。',
        })
        self.assertTrue(ts_res['ok'])
        self.assertTrue(ts_res['has_timestamps'])
        item = next(x for x in ts_res['video_breakdown']['items'] if x['id'] == vid)
        self.assertEqual(item['transcript_segments'][0]['time'], '00:05')
        self.assertEqual(item['transcript_segments'][1]['time'], '')
        self.assertIn('[12:99]', item['transcript_segments'][1]['text'])

        meta_res = self.studio_api.mutate(db, '/breakdown/meta', {
            'video_id': vid, 'title': '底盘过坎实测素材', 'author': '阿祖实拍',
        })
        self.assertTrue(meta_res['ok'])
        self.assertEqual(meta_res['video_breakdown']['items'][0]['title'], '底盘过坎实测素材')

        # Analyze locally with mocked analyzer and save a report topic
        def fake_analyze(_db, _pid, _row, _comments):
            return {
                'summary': '先抛反差体验，再按场景拆底盘细节。',
                'structure': [{'part': '开头', 'quote': '今天试驾这台车最意外的是过减速带的底盘表现'}],
                'audience_questions': [],
                'takeaways': [{'point': '开场给具体场景', 'how': '用过减速带切入', 'source': 'transcript', 'quote': '今天试驾这台车最意外的是过减速带的底盘表现'}],
                'topics': [{'title': '底盘过减速带到底看哪三个点', 'angle': '普通人试驾方法', 'opening': '去4S店试驾，别光踩油门，过减速带看这三个点。', 'outline': ['听异响', '看余震', '坐后排']}],
                'limitations': '仅有本地口播逐字稿，无评论样本和画面信息。',
            }

        self.vb.analyze_video(db, pid, vid, analyzer=fake_analyze)
        data = self.studio_api.all_data(db, pid)
        vb_item = next(x for x in data['video_breakdown']['items'] if x['id'] == vid)
        idea = vb_item['ideas'][0]
        fav_res = self.studio_api.mutate(db, '/topics/fav', {'id': idea['id'], 'fav': True})
        self.assertTrue(fav_res['ok'])
        saved_topic_id = fav_res['id']

        # Remove standalone item from breakdown list; saved topic must remain readable!
        rm_res = self.studio_api.mutate(db, '/breakdown/remove', {'video_id': vid})
        self.assertTrue(rm_res['ok'])
        self.assertEqual(rm_res['video_breakdown']['counts']['total'], 0)
        topic = self.workbench.get_topic(db, saved_topic_id)
        self.assertEqual(topic['document']['title'], '底盘过减速带到底看哪三个点')
        db.close()

    def test_04_staleness_failed_analysis_preserves_old_report_and_rejects_stale_idea_id(self):
        db, pid = self._fresh_db()
        vid = self._seed_tracked_video(db, pid, with_old_report=True)

        # Legacy 11/19 report must be flagged stale (profile)
        vb1 = self.vb.build(db, pid, self.studio_api.library(db, pid))
        item1 = vb1['items'][0]
        self.assertTrue(item1['report_stale'])
        self.assertEqual(item1['report_stale_kind'], 'profile')
        self.assertEqual(item1['status_label'], '旧定位待重拆')
        old_idea_id = next(i['id'] for i in item1['ideas'] if i['kind'] == 'report')

        # Failed analysis must preserve old report and persist last_error
        def bad_analyzer(_db, _pid, _row, _comments):
            return {
                'summary': '瞎编总结',
                'structure': [{'part': '开头', 'quote': '逐字稿里根本不存在的句子'}],
                'audience_questions': [],
                'takeaways': [],
                'topics': [],
                'limitations': '测试失败',
            }

        with self.assertRaises(ValueError):
            self.vb.analyze_video(db, pid, vid, analyzer=bad_analyzer)
        vb_err = self.vb.build(db, pid, self.studio_api.library(db, pid))
        self.assertEqual(vb_err['items'][0]['report']['summary'], '旧女性车主视角的拆解总结。')
        self.assertTrue(bool(vb_err['items'][0]['last_error']))

        # Valid re-analysis clears staleness & error, and invalidates old versioned idea ID
        def good_analyzer(_db, _pid, _row, _comments):
            return {
                'summary': '按汽车三方向重拆：用品牌故事引出普通人保养账单。',
                'structure': [{'part': '开头', 'quote': '很多人买豪华车先看标志'}],
                'audience_questions': [{'point': '二手车保养成本', 'quote': '二手老雷克萨斯保养到底贵不贵？'}],
                'takeaways': [{'point': '故事转用车账单', 'how': '先品牌再算账', 'source': 'transcript', 'quote': '从创始人故事讲到二手车真实保养成本'}],
                'topics': [{'title': '普通人买老豪华车前必算的三笔账', 'angle': '普通人选车用车', 'opening': '买二手豪华车，车价便宜只是第一步，先算这三笔账。', 'outline': ['保养账', '配件账', '油耗账']}],
                'limitations': '评论仅为3条样本，不包含画面剪辑分析。',
            }

        self.vb.analyze_video(db, pid, vid, analyzer=good_analyzer)
        vb2 = self.vb.build(db, pid, self.studio_api.library(db, pid))
        item2 = vb2['items'][0]
        self.assertFalse(item2['report_stale'])
        self.assertEqual(item2['status_key'], 'ready')
        self.assertEqual(item2['last_error'], '')
        new_idea_id = next(i['id'] for i in item2['ideas'] if i['kind'] == 'report')
        self.assertNotEqual(old_idea_id, new_idea_id)

        # Stale versioned idea ID must be rejected by /topics/fav and store()
        with self.assertRaises(ValueError):
            self.studio_api.mutate(db, '/topics/fav', {'id': old_idea_id, 'fav': True})
        with self.assertRaises(ValueError):
            self.studio_api.store(db, pid, '旧建议', source_id=old_idea_id)
        ok_fav = self.studio_api.mutate(db, '/topics/fav', {'id': new_idea_id, 'fav': True})
        self.assertTrue(ok_fav['ok'])

        # Editing transcript afterwards must mark report stale_kind='material' while keeping old report
        self.vb.save_transcript(db, pid, vid, '新的完整逐字稿内容：今天我们来聊聊这台车十年后的真实维修记录。')
        vb3 = self.vb.build(db, pid, self.studio_api.library(db, pid))
        item3 = vb3['items'][0]
        self.assertTrue(item3['report_stale'])
        self.assertEqual(item3['report_stale_kind'], 'material')
        self.assertEqual(item3['status_label'], '资料已更新待重拆')
        self.assertTrue(item3['has_report'])
        db.close()

    def test_05_transcribe_media_file_cleanup_error_persistence_and_qovia_flag(self):
        db, pid = self._fresh_db()
        vid = self.vb.create_local_video(db, pid, 'clip.mp4', title='本地音频测试')

        # Failing runner must delete temp file AND persist last_error
        tmp1 = self.tmp_dir / 'temp_fail.mp4'
        tmp1.write_bytes(b'not real audio')
        def fail_runner(_path, _lang):
            raise ValueError('没有识别出人声')
        with self.assertRaises(ValueError):
            self.vb.transcribe_media_file(db, pid, vid, tmp1, runner=fail_runner)
        self.assertFalse(tmp1.exists())
        vb_fail = self.vb.build(db, pid, [])
        self.assertIn('没有识别出人声', vb_fail['items'][0]['last_error'])

        # Succeeding runner saves transcript/segments, deletes temp file, clears last_error
        tmp2 = self.tmp_dir / 'temp_ok.mp4'
        tmp2.write_bytes(b'fake wav')
        def ok_runner(_path, _lang):
            return {
                'text': '各位车友好，今天实测这台车高速风噪和底盘隔音表现。',
                'segments': [{'start': 0.0, 'end': 4.5, 'time': '00:00', 'text': '各位车友好，今天实测这台车高速风噪和底盘隔音表现。'}],
                'duration': 4.5,
            }
        msg = self.vb.transcribe_media_file(db, pid, vid, tmp2, runner=ok_runner)
        self.assertFalse(tmp2.exists())
        self.assertIn('转写完成', msg)
        vb_ok = self.vb.build(db, pid, [])
        self.assertEqual(vb_ok['items'][0]['last_error'], '')
        self.assertTrue(vb_ok['items'][0]['has_timestamps'])
        self.assertEqual(vb_ok['items'][0]['status_key'], 'needs_analyze')

        # Qovia flag requires both douyin and xingtu explicitly True
        self.radar.put(db, 'qovia_connection_state', {'douyin': True})
        self.assertFalse(self.vb._qovia_ready(db))
        self.radar.put(db, 'qovia_connection_state', {'douyin': True, 'xingtu': True})
        self.assertTrue(self.vb._qovia_ready(db))
        db.close()

    def test_06_midflight_profile_change_marks_stale_and_orphan_cleanup(self):
        db, pid = self._fresh_db()
        vid = self.vb.create_local_video(db, pid, 'race.mp4', title='并发测试视频')
        self.vb.save_transcript(db, pid, vid, '今天我们来拆解这台车的真实底盘与品牌故事，看看普通人值不值得买。')

        def racing_analyzer(conn, prof_id, _row, _comments):
            # Simulate user changing profile direction while model is running
            prof = self.workbench.profile(conn, prof_id)
            self.workbench.save_profile(conn, dict(prof, field='摩托车与性能车改装评测'))
            return {
                'summary': '在旧方向下生成的拆解。',
                'structure': [{'part': '开头', 'quote': '今天我们来拆解这台车的真实底盘与品牌故事'}],
                'audience_questions': [],
                'takeaways': [{'point': '先讲底盘', 'how': '开场点题', 'source': 'transcript', 'quote': '真实底盘与品牌故事'}],
                'topics': [],
                'limitations': '仅有本地逐字稿。',
            }

        self.vb.analyze_video(db, pid, vid, analyzer=racing_analyzer)
        vb_state = self.vb.build(db, pid, [])
        item = next(x for x in vb_state['items'] if x['id'] == vid)
        self.assertTrue(item['report_stale'])
        self.assertEqual(item['report_stale_kind'], 'profile')

        # Orphan empty local video cleanup deletes empty row, preserves non-empty row
        orphan = self.vb.create_local_video(db, pid, 'empty.mp4', title='空记录')
        self.vb.delete_orphan_local_video(db, pid, orphan)
        self.assertIsNone(db.execute('select 1 from videos where aweme_id=?', (orphan,)).fetchone())
        self.vb.delete_orphan_local_video(db, pid, vid)
        self.assertIsNotNone(db.execute('select 1 from videos where aweme_id=?', (vid,)).fetchone())
        db.close()

    def test_07_title_change_stale_repeated_question_quotes_and_bad_segments(self):
        db, pid = self._fresh_db()
        # 1. Local video: changing title after analysis marks report stale (material)
        vid = self.vb.create_local_video(db, pid, 'title_test.mp4', title='初始底盘试驾标题')
        self.vb.save_transcript(db, pid, vid, '这台车过减速带的底盘表现非常扎实，普通人家用也很省心。')

        def fake_analyze(_db, _pid, _row, _comments):
            return {
                'summary': '以场景切入讲解底盘表现。',
                'structure': [{'part': '开头', 'quote': '这台车过减速带的底盘表现非常扎实'}],
                'audience_questions': [],
                'takeaways': [{'point': '场景实测', 'how': '过减速带展示差异', 'source': 'transcript', 'quote': '过减速带的底盘表现非常扎实'}],
                'topics': [],
                'limitations': '仅有本地口播逐字稿。',
            }

        self.vb.analyze_video(db, pid, vid, analyzer=fake_analyze)
        vb_before = self.vb.build(db, pid, [])
        self.assertFalse(vb_before['items'][0]['report_stale'])
        self.vb.update_meta(db, pid, vid, title='改名后的底盘实测标题')
        vb_after = self.vb.build(db, pid, [])
        self.assertTrue(vb_after['items'][0]['report_stale'])
        self.assertEqual(vb_after['items'][0]['report_stale_kind'], 'material')

        # 2. Bad / non-finite / negative / bool timestamps from runner are safely sanitized
        tmp_media = self.tmp_dir / 'bad_ts.mp4'
        tmp_media.write_bytes(b'fake')
        def messy_runner(_path, _lang):
            return {
                'text': '今天实测这台车在雨天的刹车距离和胎噪表现如何。',
                'segments': [
                    {'start': -5.0, 'end': float('nan'), 'text': '第一句非法负时间戳。'},
                    {'start': True, 'end': float('inf'), 'text': '第二句布尔与无穷时间戳。'},
                    {'start': 12.4, 'end': 18.0, 'text': '第三句正常时间戳内容。'},
                ],
                'duration': float('nan'),
            }
        self.vb.transcribe_media_file(db, pid, vid, tmp_media, runner=messy_runner)
        vb_segs = self.vb.build(db, pid, [])['items'][0]['transcript_segments']
        self.assertIsNone(vb_segs[0]['start'])
        self.assertEqual(vb_segs[0]['time'], '')
        self.assertIsNone(vb_segs[1]['start'])
        self.assertEqual(vb_segs[2]['time'], '00:12')

        # 3. Repeated questions carry count AND verbatim quotes hydrated from car_comments
        tracked_vid = self._seed_tracked_video(db, pid, with_old_report=True)
        now = self.workbench.stamp()
        c_rows = [
            {'id': '7709000000000000001', 'text': '老雷克萨斯保养到底贵不贵？', 'likes': 120, 'replies': 5},
            {'id': '7709000000000000002', 'text': '配件是不是很难买，保养费高吗？', 'likes': 45, 'replies': 2},
        ]
        db.execute(
            'update reference_evidence set comments=?,updated_at=? where profile_id=? and video_id=?',
            (json.dumps(c_rows, ensure_ascii=False), now, pid, tracked_vid),
        )
        db.commit()
        import car_comments
        mat_hash = car_comments.material(db, tracked_vid)['hash']
        car_topics = [{
            'question': '老雷克萨斯后期保养和配件贵不贵？',
            'shoot': '对比常规保养单和常见易损件价格',
            'opening': '开十年老雷克萨斯，保养真比国产贵很多吗？',
            'comment_ids': ['7709000000000000001', '7709000000000000002'],
            'comment_count': 2,
            'likes': 165,
            'replies': 7,
            'quotes': c_rows,
        }]
        db.execute(
            '''insert or replace into car_comment_reports(video_id,status,source_hash,topics,sample_count,ignored_count,vehicle_context,updated_at,error,next_attempt)
               values(?,?,?,?,?,?,?,?,?,?)''',
            (tracked_vid, 'done', mat_hash, json.dumps(car_topics, ensure_ascii=False), 2, 0, '老雷克萨斯', now, '', 0.0),
        )
        db.commit()
        vb_ci = self.vb.build(db, pid, self.studio_api.library(db, pid))
        tracked_item = next(x for x in vb_ci['items'] if x['id'] == tracked_vid)
        rqs = tracked_item['comment_insights']['repeated_questions']
        self.assertEqual(len(rqs), 1)
        self.assertEqual(rqs[0]['count'], 2)
        self.assertEqual(len(rqs[0].get('quotes') or []), 2)
        self.assertIn('保养到底贵不贵', rqs[0]['quotes'][0]['text'])
        db.close()


if __name__ == '__main__':
    unittest.main()
