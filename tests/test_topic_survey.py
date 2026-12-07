"""Offline regression tests for integrated Topic Survey (Radar / Pulse / Multi-Video Bench)."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))


class TopicSurveyTests(unittest.TestCase):
    def setUp(self):
        import radar
        import server
        import studio_api
        import topic_survey
        import track_hot
        import workbench

        self.radar = radar
        self.server = server
        self.api = studio_api
        self.survey = topic_survey
        self.hot = track_hot
        self.workbench = workbench
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(radar, DATA=self.root, DY_STATE=self.root / 'dy-account', MEDIA=self.root / 'media'))
        self.db = self.enterContext(closing(radar.connect()))
        studio_api.init_schema(self.db)
        track_hot.init_schema(self.db)
        topic_survey.init_schema(self.db)

        self.pid = self.api.mutate(self.db, '/ips', {
            'IP名称': '阿祖AI工具',
            '一句话定位': '大白话拆解实用AI效率工具',
            '雷达关键词': 'AI工具, 剪辑神器, 自动化',
            '目标受众': '自媒体创作者',
            '禁区': '不吹虚高收益',
        })['id']
        self.api.mutate(self.db, '/ips/current', {'id': self.pid})

    def _seed_video(self, idx, title, author, likes, transcript='', comments=None):
        vid = str(7715000000000000000 + idx)
        now_iso = self.radar.now().isoformat(timespec='seconds')
        stamp = self.workbench.stamp()
        self.db.execute('''
            insert or replace into videos(aweme_id,platform,desc,url,author,likes,comments,duration,published_at,transcript)
            values(?,?,?,?,?,?,?,?,?,?)
        ''', (vid, 'douyin', title, f'https://www.douyin.com/video/{vid}', author, likes, len(comments or []), 65, now_iso, transcript))
        self.db.execute(
            'insert or replace into research_refs(profile_id,video_id,added_at,updated_at) values(?,?,?,?)',
            (self.pid, vid, stamp, stamp),
        )
        if comments is not None:
            self.db.execute(
                '''insert or replace into reference_evidence(profile_id,video_id,status,comments,comments_status,comments_at,updated_at,requested_at)
                   values(?,?,?,?,?,?,?,?)''',
                (self.pid, vid, 'materials', json.dumps(comments, ensure_ascii=False), 'sample', stamp, stamp, 0),
            )
        self.db.commit()
        return vid

    def test_schemas_and_comment_cleaning(self):
        self.radar.validate_result({
            'summary': '赛道集中讨论剪辑提效。',
            'clusters': [{'name': '剪辑提效', 'what': '自动字幕与粗剪', 'video_indices': [1, 2]}],
            'fresh': [{'topic': '本地隐私工具', 'why': '人少但关注度高', 'video_indices': [3], 'is_new': True}],
            'audience_focus': ['是否免费'],
            'audience_questions': ['Windows 能用吗？'],
            'suggestions': [{'title': '本地免费方案', 'opening': '别再充会员了', 'angle': '实测对比', 'why_now': '热点刚起', 'why_you': '定位匹配'}],
        }, 'survey_radar.json')

        self.radar.validate_result({
            'summary': '今天焦点在开源工具。',
            'hot_topics': [{'topic': '开源工作台', 'why': '创作者提效', 'item_indices': [1]}],
            'shifts': ['从云端转向本地'],
            'ideas': [{'title': '本地工作台避坑', 'opening': '先别急着装', 'angle': '真实兼容度', 'why': '贴合定位'}],
        }, 'survey_pulse.json')

        self.radar.validate_result({
            'videos': [{'video_index': 1, 'hook': '开头反问', 'structure': ['痛点', '演示'], 'claims': ['免费'], 'asks': ['怎么下'], 'objections': []}],
            'common': ['都强调省时间'],
            'differences': ['节奏快慢不同'],
            'gaps': [{'title': 'Mac 本地部署实操', 'opening': '三步直接装好', 'angle': '零基础步骤', 'why': '两条都没讲安装'}],
        }, 'survey_bench.json')

        pool = self.survey.clean_comments_pool([
            {'id': '1', 'text': '[捂脸][捂脸]', 'likes': 10, 'user': '路人A'},
            {'id': '2', 'text': '作者回复一下', 'likes': 20, 'user': '阿祖'},
            {'id': '3', 'text': '刷屏广告词', 'likes': 1, 'user': '水军1'},
            {'id': '4', 'text': '刷屏广告词', 'likes': 1, 'user': '水军2'},
            {'id': '5', 'text': '刷屏广告词', 'likes': 1, 'user': '水军3'},
            {'id': '6', 'text': '请问 Mac M3 可以本地跑吗？', 'likes': 55, 'user': '真观众'},
        ], author_name='阿祖')
        self.assertEqual(pool['total_valid'], 1)
        self.assertEqual(pool['questions'][0]['text'], '请问 Mac M3 可以本地跑吗？')

    def test_radar_local_fallback_and_mock_ai_verification(self):
        self._seed_video(1, 'AI工具自动剪辑实测', '作者A', 1200, transcript='今天实测剪辑工具', comments=[
            {'id': 'c1', 'text': '请问电脑配置要求高吗？', 'likes': 88, 'user': '用户1'},
            {'id': 'c2', 'text': '[赞]', 'likes': 5, 'user': '用户2'},
        ])
        self._seed_video(2, 'AI工具做口播字幕', '作者B', 800)
        self._seed_video(3, 'AI工具避坑指南', '作者C', 400)
        self._seed_video(4, '冷门本地自动化脚本', '作者D', 900)

        # 1) Pure local mode (no AI key)
        with patch.object(self.survey, '_engine_status', return_value=(False, '纯本机统计模式')):
            rep_local = self.survey.run_radar(self.db, self.pid, {'keywords': 'AI工具', 'days': 7})
        self.assertFalse(rep_local['meta']['ai_used'])
        plain = self.survey.to_plain_report(rep_local)
        self.assertIn('赛道雷达：AI工具', plain)
        self.assertNotIn('###', plain)
        self.assertNotIn('**', plain)

        # 2) Mock AI mode: checks deduplication, out-of-range filtering, done_topics filtering, and 6h cache
        self.api.mutate(self.db, '/done_topics', {'title': '已经拍过的选题'})
        mock_ai = {
            'summary': '当前赛道扎堆剪辑提效，但本地隐私部署仍很空。',
            'clusters': [
                {'name': '剪辑与字幕', 'what': '讲自动化剪辑', 'video_indices': [1, 2, 3, 999]},
                {'name': '重复尝试抓第一条', 'what': '应该被去重剔除', 'video_indices': [1]},
            ],
            'fresh': [{'topic': '本地隐私脚本', 'why': '高赞低竞争', 'video_indices': [4], 'is_new': True}],
            'audience_focus': ['配置门槛'],
            'audience_questions': ['请问电脑配置要求高吗？', 'AI自己编造的问题'],
            'suggestions': [
                {'title': '已经拍过的选题', 'opening': '跳过', 'angle': '跳过', 'why_now': '跳过', 'why_you': '跳过'},
                {'title': '普通人电脑本地跑通工作流', 'opening': '不用买云端会员', 'angle': '实测 M3 流程', 'why_now': '需求旺', 'why_you': '贴合定位'},
            ],
        }

        search_calls = []
        def fake_reader(action, kw, limit, days):
            search_calls.append((action, kw, limit, days))
            return {'ok': True, 'items': [
                {'aweme_id': '7715000000000000001', 'desc': 'AI工具自动剪辑实测', 'author': '作者A', 'likes': 1200, 'comments': 2},
                {'aweme_id': '7715000000000000002', 'desc': 'AI工具做口播字幕', 'author': '作者B', 'likes': 800, 'comments': 0},
                {'aweme_id': '7715000000000000003', 'desc': 'AI工具避坑指南', 'author': '作者C', 'likes': 400, 'comments': 0},
                {'aweme_id': '7715000000000000004', 'desc': '冷门本地自动化脚本', 'author': '作者D', 'likes': 900, 'comments': 0},
            ]}

        with patch.object(self.survey, '_call_model_safe', return_value=(mock_ai, '千问（mock）', '')):
            rep1 = self.survey.run_radar(self.db, self.pid, {'keywords': 'AI工具', 'days': 7}, reader=fake_reader)
            rep2 = self.survey.run_radar(self.db, self.pid, {'keywords': 'AI工具', 'days': 7}, reader=fake_reader)

        self.assertEqual(len(search_calls), 1)  # 6h cache hit on second run
        clusters_blk = next(b for b in rep1['blocks'] if b['type'] == 'clusters')
        self.assertEqual(len(clusters_blk['rows']), 1)  # second cluster dropped because video #1 already assigned
        self.assertEqual(clusters_blk['rows'][0]['count'], 3)
        self.assertEqual(clusters_blk['rows'][0]['authors'], 3)
        self.assertTrue(clusters_blk['rows'][0]['is_red'])

        aud_blk = next(b for b in rep1['blocks'] if b['type'] == 'audience')
        q_verify = {q['text']: q['verified'] for q in aud_blk['ai_questions']}
        self.assertTrue(q_verify['请问电脑配置要求高吗？'])
        self.assertFalse(q_verify['AI自己编造的问题'])

        sug_blk = next(b for b in rep1['blocks'] if b['type'] == 'suggestions')
        self.assertEqual(len(sug_blk['items']), 1)
        self.assertEqual(sug_blk['items'][0]['title'], '普通人电脑本地跑通工作流')

        # Verify saving suggestion with opening & angle into production_topics
        proj = self.api.mutate(self.db, '/projects', {
            'name': sug_blk['items'][0]['title'],
            'opening': sug_blk['items'][0]['opening'],
            'angle': sug_blk['items'][0]['angle'],
        })
        self.assertEqual(proj['project']['document']['opening'], '不用买云端会员')
        self.assertEqual(proj['project']['document']['angle'], '实测 M3 流程')

    def test_pulse_bench_and_http_routes(self):
        v1 = self._seed_video(10, '对标片一', '博主甲', 500, transcript='开场直接甩结论', comments=[
            {'id': 'x1', 'text': '安装包在哪里下载？', 'likes': 30, 'user': '粉丝A'},
        ])
        v2 = self._seed_video(11, '对标片二', '博主乙', 900, transcript='对比三款方案', comments=[
            {'id': 'x2', 'text': '价格多少？', 'likes': 20, 'user': '粉丝B'},
        ])
        now_iso = self.radar.now().isoformat(timespec='seconds')
        self.db.execute('''
            insert into track_hot_events(id,profile_id,title,summary,primary_source,source_count,hot_rank,hot_value,published_at,collected_at,directions_json,day,updated_at)
            values(?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', ('ev1', self.pid, '开源工作台热度上升', '创作者关注本地化', '抖音热榜', 2, 1, 98000, now_iso, now_iso, json.dumps([{'id': 'efficiency', 'short': '效率工具', 'label': '效率工具'}], ensure_ascii=False), now_iso[:10], now_iso))
        self.db.commit()

        with patch.object(self.survey, '_engine_status', return_value=(False, '纯本机统计模式')):
            pulse_rep = self.survey.run_pulse(self.db, self.pid, {})
            bench_rep = self.survey.run_bench(self.db, self.pid, {'video_ids': [v1, v2]})
        self.assertEqual(pulse_rep['kind'], 'pulse')
        self.assertEqual(bench_rep['kind'], 'bench')

        http = self.enterContext(self.server.ThreadingHTTPServer(('127.0.0.1', 0), self.server.Handler))
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(http.shutdown)

        def req(method, path, body=None):
            with closing(HTTPConnection('127.0.0.1', http.server_port, timeout=5)) as conn:
                conn.request(method, path, body=json.dumps(body) if body is not None else None)
                resp = conn.getresponse()
                return resp.status, json.loads(resp.read())

        st, state_doc = req('GET', '/api/studio/survey/state')
        self.assertEqual(st, 200)
        self.assertTrue(state_doc['ok'])
        self.assertEqual(len(state_doc['reports']['bench']), 1)

        st, est_doc = req('POST', '/api/studio/survey/estimate', {'kind': 'radar', 'keywords': 'AI工具'})
        self.assertEqual(st, 200)
        self.assertIn('estimate_text', est_doc)

        st, rep_doc = req('GET', f"/api/studio/survey/report?id={bench_rep['id']}")
        self.assertEqual(st, 200)
        self.assertIn('多片对照', rep_doc['plain_text'])

        with patch.object(self.server, 'start_job', side_effect=[True, False, True, True]):
            self.assertEqual(req('POST', '/api/studio/survey/radar/run', {'keywords': 'AI'})[0], 202)
            self.assertEqual(req('POST', '/api/studio/survey/radar/run', {'keywords': 'AI'})[0], 409)
            self.assertEqual(req('POST', '/api/studio/survey/pulse/run', {})[0], 202)
            self.assertEqual(req('POST', '/api/studio/survey/bench/run', {'video_ids': [v1]})[0], 202)

        st, del_doc = req('POST', '/api/studio/survey/report/delete', {'id': bench_rep['id']})
        self.assertEqual(st, 200)
        self.assertEqual(len(del_doc['reports']['bench']), 0)


if __name__ == '__main__':
    unittest.main()
