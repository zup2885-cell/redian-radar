"""Tests for viral probability formulas, track priority ranking, low-fan viral mining, and comment mining."""
import json
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


class ViralAndDiscoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        if str(cls.root / 'runtime') not in sys.path:
            sys.path.insert(0, str(cls.root / 'runtime'))
        cls.tmp_dir = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix='baokuan_v213_')))
        import radar
        import studio_api
        import track_hot
        import topic_survey
        import creator_feed
        import viral_prob
        import workbench
        import monitor
        import latest

        cls.enterClassContext(patch.multiple(radar, DATA=cls.tmp_dir, DY_STATE=cls.tmp_dir / 'dy'))
        cls.radar = radar
        cls.studio_api = studio_api
        cls.track_hot = track_hot
        cls.topic_survey = topic_survey
        cls.creator_feed = creator_feed
        cls.viral_prob = viral_prob
        cls.workbench = workbench
        cls.monitor = monitor
        cls.latest = latest

    def _fresh_db(self, field='AI 效率工具与自动化实测', keywords=None):
        db_file = self.tmp_dir / 'radar.sqlite3'
        if db_file.exists():
            db_file.unlink()
        db = self.radar.connect()
        self.studio_api.init_schema(db)
        self.topic_survey.init_schema(db)
        pid = self.studio_api.current(db)
        self.workbench.save_profile(db, {
            'id': pid,
            'name': '极客测试号',
            'field': field,
            'audience': '职场人与创作者',
            'keywords': keywords or ['AI工具', '自动化', '工作流'],
            'pillars': ['AI工具实测', '效率工作流', '避坑指南'],
        })
        return db, pid

    def test_01_hot_event_priority_and_viral_prob(self):
        db, pid = self._fresh_db()
        try:
            now_iso = self.radar.now().isoformat()
            dy_rows = [
                {'rank': 1, 'word': '某顶流明星恋情官宣大瓜', 'hot_value': 15000000},
                {'rank': 5, 'word': 'AI工具自动化工作流新版本实测发布', 'hot_value': 3200000},
            ]
            res = self.track_hot.refresh_events(db, pid, fetchers={
                'douyin_hot': lambda: dy_rows,
                'ithome_rss': lambda _u: b'<rss><channel></channel></rss>',
                'mydrivers_rss': lambda _u: b'<rss><channel></channel></rss>',
                'ifanr_rss': lambda _u: b'<rss><channel></channel></rss>',
                'bili_hot': lambda: [],
            })
            events = res['events']
            self.assertGreaterEqual(len(events), 2)
            first = events[0]
            self.assertIn('AI工具', first['title'])
            self.assertTrue(first['track_match'])
            self.assertGreater(first['viral_prob'], 60)
            self.assertIn('爆款概率', first['viral_formula'])
            self.assertEqual(len(first['viral_factors']), 4)

            gossip = next(e for e in events if '明星' in e['title'])
            self.assertFalse(gossip['track_match'])
            self.assertLessEqual(gossip['viral_prob'], 49)
            self.assertGreater(first['priority_score'], gossip['priority_score'])
        finally:
            db.close()

    def test_02_lowfan_mining_preserves_followers_and_ratio(self):
        db, pid = self._fresh_db()
        try:
            now_iso = (self.radar.now() - timedelta(hours=10)).isoformat()
            mock_rows = [
                {
                    'aweme_id': '7800000000000000001',
                    'url': 'https://www.douyin.com/video/7800000000000000001',
                    'desc': 'AI工具新手3分钟做出自动剪辑工作流',
                    'author': '小透明极客',
                    'followers': 3200,
                    'likes': 19200,
                    'comments': 1400,
                    'favorites': 3100,
                    'shares': 850,
                    'duration': 65,
                    'published_at': now_iso,
                },
                {
                    'aweme_id': '7800000000000000002',
                    'url': 'https://www.douyin.com/video/7800000000000000002',
                    'desc': '普通账号随便聊聊今天见闻',
                    'author': '大V账号',
                    'followers': 1200000,
                    'likes': 1200,
                    'comments': 30,
                    'favorites': 40,
                    'shares': 10,
                    'duration': 50,
                    'published_at': now_iso,
                },
            ]
            res = self.topic_survey.search_lowfan(
                db, pid, {'query': 'AI工具', 'days': 7},
                reader=lambda action, q, limit, days: {'ok': True, 'items': mock_rows},
            )
            self.assertTrue(res['ok'])
            self.assertEqual(res['low_fan_count'], 1)
            items = res['state']['items']
            self.assertEqual(items[0]['id'], '7800000000000000001')
            self.assertTrue(items[0]['is_low_fan_viral'])
            self.assertEqual(items[0]['followers'], 3200)
            self.assertEqual(items[0]['like_follower_ratio'], 6.0)
            self.assertGreater(items[0]['viral_prob'], items[1]['viral_prob'])
        finally:
            db.close()

    def test_03_comment_mining_and_project_prob_persistence(self):
        db, pid = self._fresh_db()
        try:
            manual = '\n'.join([
                'Mac 电脑能用吗？怎么安装配置？',
                'Windows 上总是报错找不到路径怎么解决？',
                '试了下太慢了，感觉有点卡顿不如以前',
                '求一套零基础入门工作流教程，看懵了',
                '太厉害了',
                '[比心][比心]',
            ])
            res = self.topic_survey.mine_comments(
                db, pid,
                {'title': '自动化工具实测', 'manual_comments': manual, 'use_ai': False},
            )
            self.assertTrue(res['ok'])
            rep = res['report']
            self.assertIn('评论挖题', rep['title'])
            cluster_blk = next(b for b in rep['blocks'] if b['type'] == 'pain_clusters')
            self.assertGreaterEqual(len(cluster_blk['items']), 2)
            top_cluster = cluster_blk['items'][0]
            self.assertGreaterEqual(top_cluster['viral_prob'], 24)
            self.assertLessEqual(top_cluster['viral_prob'], 95)

            st = self.topic_survey.comments_state(db, pid)
            self.assertEqual(len(st['reports']), 1)

            # Save mined topic into production_topics with viral_prob and note
            created = self.studio_api.mutate(db, '/projects', {
                'name': top_cluster['title'],
                'opening': top_cluster['opening'],
                'angle': top_cluster['angle'],
                'note': '周末优先实拍这条',
                'viral_prob': top_cluster['viral_prob'],
                'viral_formula': top_cluster['viral_formula'],
            })
            self.assertTrue(created['ok'])
            data_after = self.studio_api.all_data(db, pid)
            card = next(c for c in data_after['pool'] if c['id'] == created['project']['id'])
            self.assertEqual(card['viral_prob'], top_cluster['viral_prob'])
            self.assertEqual(card['note'], '周末优先实拍这条')
        finally:
            db.close()

    def test_04_comments_schema_is_strict_without_floats(self):
        schema_path = self.root / 'runtime/schemas/survey_comments.json'
        doc = json.loads(schema_path.read_text(encoding='utf-8'))
        self.assertNotIn('"number"', json.dumps(doc))
        sample = {
            'conclusion': '评论集中在配置门槛与报错排查',
            'pain_points': [
                {'topic': '安装报错', 'kind': '追问', 'want': '一键配置方案', 'quote': 'Windows上总是报错'}
            ],
            'topics': [
                {
                    'title': '3步解决自动化安装报错',
                    'pain_point': '报错排查',
                    'quote': 'Windows上总是报错',
                    'opening': '好多朋友在评论区问报错怎么修',
                    'angle': '现场演示最常见的3个报错',
                    'outline': ['复现报错', '改配置', '验证跑通'],
                }
            ],
        }
        validated = self.radar.validate_result(sample, 'survey_comments.json')
        self.assertEqual(validated['topics'][0]['title'], '3步解决自动化安装报错')

    def test_05_creator_input_resolution_and_short_url(self):
        db, pid = self._fresh_db()
        try:
            sec = 'MS4wLjABAAAAZwr8jX4xwZqPkdc-cJ2MVWvwh3d_rHxluq1ArMrcsBjZ32WONVrcLkvpNN7-Od99'
            ies = f'https://www.iesdouyin.com/share/user/{sec}?from_ssr=1'
            self.assertEqual(
                self.monitor.normalize_creator_url(ies),
                f'https://www.douyin.com/user/{sec}',
            )
            res_short = self.monitor.resolve_creator_input(
                db, pid, '8.25 复制打开抖音 https://v.douyin.com/SZsVaW4JRHU/ 主页',
                redirect_resolver=lambda _: ies,
            )
            self.assertEqual(res_short['url'], f'https://www.douyin.com/user/{sec}')

            res_fallback = self.monitor.resolve_creator_input(
                db, pid, 'https://v.douyin.com/JqHGZAlSSUg/',
                redirect_resolver=lambda _: (_ for _ in ()).throw(OSError('SSL EOF')),
            )
            self.assertEqual(res_fallback['url'], 'https://v.douyin.com/JqHGZAlSSUg/')

            sec_vid = 'MS4wLjABAAAAVidAuthor1234567890'
            with patch.object(self.radar, 'dy', return_value={
                'ok': True,
                'items': [{'aweme_id': '7400000000000000001', 'author': '视频作者甲', 'author_sec_uid': sec_vid}],
            }):
                created = self.studio_api.mutate(
                    db, '/accounts', {'url': 'https://www.douyin.com/video/7400000000000000001'}, 'POST',
                )
            self.assertTrue(created['ok'])
            row = self.monitor.creator(db, created['id'], pid)
            self.assertEqual(row['url'], f'https://www.douyin.com/user/{sec_vid}')
            self.assertEqual(row['display_name'], '视频作者甲')
        finally:
            db.close()

    def test_06_latest_short_url_and_manual_cooldown(self):
        db, pid = self._fresh_db()
        try:
            self.radar.put(db, 'latest_only', True)
            row = self.monitor.add_creator(db, {'profile_id': pid, 'url': 'https://v.douyin.com/Short999/'})
            sec = 'MS4wLjABAAAAShortResolved123456'
            fake_resp = {
                'ok': True,
                'resolved_url': f'https://www.iesdouyin.com/share/user/{sec}?sec_uid={sec}',
                'complete': True,
                'profile': {'name': '短链解析博主', 'followers': 54321, 'signature': '测试签名'},
                'items': [{
                    'aweme_id': '7400111222333444555',
                    'desc': '短链博主的最新实测视频',
                    'author': '短链解析博主',
                    'author_sec_uid': sec,
                    'followers': 54321,
                    'likes': 980,
                    'comments': 42,
                    'shares': 30,
                    'published_epoch': 999900,
                    'duration': 45,
                }],
            }
            msg1 = self.monitor.scan_creator(db, row['id'], pid, reader=lambda u, c: fake_resp, at=1000000, manual=True)
            self.assertIn('新增 1 条', msg1)
            updated = self.monitor.creator(db, row['id'], pid)
            self.assertEqual(updated['url'], f'https://www.douyin.com/user/{sec}')
            self.assertEqual(updated['display_name'], '短链解析博主')

            msg2 = self.monitor.scan_creator(db, row['id'], pid, reader=lambda u, c: fake_resp, at=1000010, manual=True)
            self.assertIn('本次读到 1 条作品', msg2)

            msg3 = self.monitor.scan_creator(db, row['id'], pid, reader=lambda u, c: fake_resp, at=1000020, manual=False)
            self.assertIn('距离上次抖音读取太近', msg3)
        finally:
            db.close()

    def test_07_fake_ip_avatar_and_creator_module_isolation(self):
        with patch.object(self.monitor.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('198.18.0.219', 443))]):
            self.assertTrue(self.monitor.avatar_url_allowed('https://p3-pc-sign.douyinpic.com/avatar.jpeg'))
        with patch.object(self.monitor.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('127.0.0.1', 443))]):
            self.assertFalse(self.monitor.avatar_url_allowed('https://p3-pc-sign.douyinpic.com/avatar.jpeg'))

        db, pid = self._fresh_db()
        try:
            self.radar.put(db, 'latest_only', True)
            row = self.monitor.add_creator(db, {'profile_id': pid, 'url': 'https://www.douyin.com/user/MS4wLjABAAAAIsolatedCreator01'})
            sec = 'MS4wLjABAAAAIsolatedCreator01'
            fake_resp = {
                'ok': True,
                'resolved_url': f'https://www.douyin.com/user/{sec}',
                'complete': True,
                'profile': {'name': '独立展示博主', 'followers': 98000, 'signature': '专注深度实测'},
                'items': [{
                    'aweme_id': '7400999888777666555',
                    'desc': '独立博主的最新实测视频',
                    'author': '独立展示博主',
                    'author_sec_uid': sec,
                    'followers': 98000,
                    'likes': 12500,
                    'comments': 310,
                    'shares': 80,
                    'cover': 'https://p3-pc-sign.douyinpic.com/tos-cn-i-dy/testcover.jpeg',
                    'published_epoch': 999900,
                    'duration': 52,
                }],
            }
            self.monitor.scan_creator(db, row['id'], pid, reader=lambda u, c: fake_resp, at=1000000, manual=True)
            data = self.studio_api.all_data(db, pid)
            cf = data['creator_feed']
            self.assertTrue(cf['items'][0]['cover_url'])
            self.assertFalse(cf['items'][0]['has_cached_cover'])
            self.assertEqual(cf['creators'][0]['followers'], 98000)
            self.assertEqual(cf['creators'][0]['signature'], '专注深度实测')

            lf = self.topic_survey.lowfan_state(db, pid)
            lf_ids = {it['id'] for it in lf['items']}
            self.assertNotIn('7400999888777666555', lf_ids)
        finally:
            db.close()

    def test_08_video_comments_drawer_and_dy_subdomain(self):
        import dy_worker
        self.assertTrue(dy_worker.is_douyin_host('www-hj.douyin.com'))
        self.assertTrue(dy_worker.is_douyin_host('.douyin.com'))
        self.assertFalse(dy_worker.is_douyin_host('evil-douyin.com'))

        html = (self.root / 'runtime/ui/studio.html').read_text(encoding='utf-8')
        self.assertNotIn('data-nav="comments"', html)
        self.assertIn('id="commentDrawer"', html)

        db, pid = self._fresh_db()
        try:
            vid = '7400555666777888999'
            stamp = self.workbench.stamp()
            db.execute(
                """insert into videos(aweme_id,day,keyword,url,desc,author,likes,comments,cover,status,created_at,updated_at)
                   values(?,?,?,?,?,?,?,?,?,'imported',?,?)""",
                (vid, self.radar.today(), '测试', f'https://www.douyin.com/video/{vid}', '实测视频标题', '测试博主', 3200, 88, 'https://p3-pc-sign.douyinpic.com/c.jpeg', stamp, stamp),
            )
            fake_comments = [
                {'cid': '100001', 'text': '这个工具 Windows 上也能一键装吗？', 'digg_count': 45},
                {'cid': '100002', 'text': '步骤有点快了，没看懂怎么配置环境变量', 'digg_count': 28},
                {'cid': '100003', 'text': '[赞]', 'digg_count': 3},
            ]
            fake_reader = lambda *a: {
                'ok': True,
                'items': [{'aweme_id': vid, 'desc': '实测视频标题', 'author': '测试博主', 'likes': 3200}],
                'comments': fake_comments,
            }
            self.topic_survey.mine_comments(db, pid, {'video_id': vid, 'use_ai': False}, reader=fake_reader)
            panel = self.topic_survey.video_comments_panel(db, pid, vid)
            self.assertTrue(panel['has_comments'])
            self.assertEqual(panel['valid_count'], 2)
            self.assertEqual(panel['video']['id'], vid)
            self.assertGreaterEqual(len(panel['pain_clusters']), 1)
            self.assertGreaterEqual(panel['pain_clusters'][0]['viral_prob'], 1)
        finally:
            db.close()

    def test_09_explicit_breakdown_selection_only(self):
        import video_breakdown
        import video_tools
        db, pid = self._fresh_db()
        try:
            self.radar.put(db, 'latest_only', True)
            row = self.monitor.add_creator(db, {'profile_id': pid, 'url': 'https://www.douyin.com/user/MS4wLjABAAAASelCreator99'})
            sec = 'MS4wLjABAAAASelCreator99'
            fake_resp = {
                'ok': True,
                'resolved_url': f'https://www.douyin.com/user/{sec}',
                'complete': True,
                'profile': {'name': '测试博主九', 'followers': 80000, 'signature': ''},
                'items': [
                    {
                        'aweme_id': '7400888000000000001',
                        'desc': '视频一',
                        'author': '测试博主九',
                        'author_sec_uid': sec,
                        'followers': 80000,
                        'likes': 4500,
                        'comments': 80,
                        'shares': 10,
                        'published_epoch': 999910,
                        'duration': 42,
                    },
                    {
                        'aweme_id': '7400888000000000002',
                        'desc': '视频二',
                        'author': '测试博主九',
                        'author_sec_uid': sec,
                        'followers': 80000,
                        'likes': 1200,
                        'comments': 15,
                        'shares': 2,
                        'published_epoch': 999800,
                        'duration': 35,
                    },
                ],
            }
            self.monitor.scan_creator(db, row['id'], pid, reader=lambda u, c: fake_resp, at=1000000, manual=True)
            video_tools.queue_all(db)
            self.assertEqual(db.execute('select count(*) from video_tool_jobs').fetchone()[0], 0)

            vb_before = video_breakdown.build(db, pid, self.studio_api.library(db, pid))
            self.assertEqual(vb_before['counts']['total'], 2)
            self.assertEqual(vb_before['counts']['picked'], 0)
            self.assertEqual(vb_before['picked_ids'], [])

            video_breakdown.pick_videos(db, pid, ['7400888000000000002'])
            video_tools.queue_all(db)
            jobs = [r['video_id'] for r in db.execute('select video_id from video_tool_jobs where status=?', ('queued',))]
            self.assertEqual(jobs, ['7400888000000000002'])

            vb_picked = video_breakdown.build(db, pid, self.studio_api.library(db, pid))
            self.assertEqual(vb_picked['counts']['picked'], 1)
            self.assertEqual(vb_picked['picked_ids'], ['7400888000000000002'])

            video_breakdown.unpick_video(db, pid, '7400888000000000002')
            vb_after = video_breakdown.build(db, pid, self.studio_api.library(db, pid))
            self.assertEqual(vb_after['counts']['picked'], 0)
            self.assertEqual(len(self.creator_feed.tracked_video_ids(db, pid)), 2)
        finally:
            db.close()


if __name__ == '__main__':
    unittest.main()
