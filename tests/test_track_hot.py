"""Isolated unit & integration tests for 赛道热点 (track_hot)."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


class TrackHotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix='baokuan_track_hot_test_'))
        # Set BAOKUAN_DATA BEFORE importing runtime modules to guarantee production isolation.
        os.environ['BAOKUAN_DATA'] = str(cls.tmp_dir)
        root = Path(__file__).resolve().parents[1]
        if str(root / 'runtime') not in sys.path:
            sys.path.insert(0, str(root / 'runtime'))
        import radar
        import studio_api
        import track_hot
        import dy_worker
        import workbench

        cls.radar = radar
        cls.studio_api = studio_api
        cls.track_hot = track_hot
        cls.dy_worker = dy_worker
        cls.workbench = workbench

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
        # Write confirmed 3-direction profile & legacy stale global field
        self.radar.put(db, 'field', '女性车主视角的新能源与家用车选购、场景试驾及用车知识')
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

    def test_01_automotive_filter_rejects_electronics_and_games(self):
        th = self.track_hot
        positives = [
            '比亚迪腾势 N8 预计交付周期公布：纯电旗舰型 11 月优先交付',
            '国内成品油价将迎调整',
            '理想造了一颗登上台积电讲台的芯片，却希望你在开车时彻底忘掉它',
            '维斯塔潘夺冠后嘲讽拉塞尔',
            '雷克萨斯全新ES纯电版上市！33.99万元起 最高续航707公里',
            '德国TUV年度车辆检测报告出炉 特斯拉Model Y连续两年可靠性垫底',
        ]
        negatives = [
            '贝尔金推出新款 40W 单 USB-C 充电头：支持 PD 3.2/PPS 协议',
            'Nomadic 无人机停高压电线上就能充电',
            '赛车游戏《神力科莎: 拉力》迎 0.7 更新',
            'QQ飞车谁是车王总决赛',
            '华为星芒O1 Pro为何选择麒麟9030S芯片',
            '早报｜苹果招人打造AI智能体/华为官宣Mate 90 Air',
            '火车顶着火球冲了1公里！印尼列车撞上载满汽油小巴',
            '她的理想生活很简单',
        ]
        for title in positives:
            self.assertTrue(th.is_automotive_text(title), f'Should match: {title}')
        for title in negatives:
            self.assertFalse(th.is_automotive_text(title), f'Should reject: {title}')

    def test_02_active_hot_context_uses_confirmed_car_directions(self):
        db, _ = self._fresh_db()
        try:
            field, tracks, _ = self.radar.hot_context(db)
            self.assertIn('品牌、人物与事件故事', field)
            self.assertIn('选车与用车知识', field)
            self.assertIn('实车试驾与车型评测', field)
            self.assertNotIn('女性车主', field)
            self.assertIn('汽车', tracks)
        finally:
            db.close()

    def test_03_multi_source_merge_no_comment_pollution_and_partial_failure(self):
        db, pid = self._fresh_db()
        try:
            ithome_xml = '''<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
                <item><title>比亚迪腾势 N8 预计交付周期公布：纯电旗舰型 11 月优先交付</title>
                <link>https://www.ithome.com/1/030/685.htm</link>
                <pubDate>Sun, 22 Nov 2026 10:24:32 GMT</pubDate>
                <description>IT之家 11 月 22 日消息，腾势公布 N8 交付计划。</description></item>
                <item><title>贝尔金推出新款 40W 单 USB-C 充电头</title>
                <link>https://www.ithome.com/1/030/700.htm</link>
                <pubDate>Sun, 22 Nov 2026 11:27:34 GMT</pubDate>
                <description>充电头新品。</description></item>
            </channel></rss>'''.encode('utf-8')
            mydrivers_xml = '''<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
                <item><title>腾势N8爆单！比亚迪公布交付计划：插混版要到明年2月</title>
                <link>https://news.mydrivers.com/1/1167/1167651.htm</link>
                <pubDate>2026-11-22 18:41:33</pubDate>
                <description>快科技11月22日消息，腾势N8插混版交付排到明年2月。</description></item>
            </channel></rss>'''.encode('utf-8')
            ifanr_xml = '''<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
                <item><title>奔驰新 E 级车机上手！响应速度超越新势力</title>
                <link>https://www.ifanr.com/1690546</link>
                <pubDate>Wed, 18 Nov 2026 14:30:52 +0000</pubDate>
                <description>对比奔驰过往产品是一次跨越。#欢迎关注爱范儿官方微信公众号</description></item>
            </channel></rss>'''.encode('utf-8')
            dy_rows = [
                {'rank': 4, 'word': '国内成品油价将迎调整', 'hot_value': 11187248},
                {'rank': 1, 'word': '今日小雪', 'hot_value': 12000000},
            ]

            res = self.track_hot.refresh_events(db, pid, fetchers={
                'douyin_hot': lambda: dy_rows,
                'ithome_rss': lambda url: ithome_xml,
                'mydrivers_rss': lambda url: mydrivers_xml,
                'ifanr_rss': lambda url: ifanr_xml,
            })
            self.assertEqual(res['event_run']['status'], 'ok')
            # 2 腾势N8 合并成 1 条 + 1 奔驰 + 1 油价 = 3 件
            self.assertEqual(len(res['events']), 3)
            n8 = next(e for e in res['events'] if '腾势' in e['title'])
            self.assertEqual(n8['source_count'], 2)
            self.assertEqual(set(n8['source_names']), {'IT之家', '快科技'})
            self.assertEqual(len(n8['sources']), 2)
            self.assertTrue(n8['published_at'].startswith('2026-11-22T18:24:32'))
            self.assertTrue(all(a['kind'] == '创作建议' for a in n8['angles']))

            oil = next(e for e in res['events'] if '油价' in e['title'])
            self.assertEqual(oil['hot_rank'], 4)
            self.assertEqual(oil['published_at'], '')  # 抖音热榜不编造发布时间
            self.assertTrue(bool(oil['collected_at']))

            benz = next(e for e in res['events'] if '奔驰' in e['title'])
            self.assertNotIn('欢迎关注爱范儿', benz['summary'])

            # Favorite N8 event and verify ID + favorite survive re-refresh and total failure!
            fav_res = self.studio_api.mutate(db, '/topics/fav', {'id': n8['id'], 'fav': True})
            self.assertTrue(fav_res['ok'])
            built_after_fav = self.track_hot.build(db, pid)
            n8_fav = next(e for e in built_after_fav['events'] if e['id'] == n8['id'])
            self.assertTrue(n8_fav['fav'])

            # Total failure must keep existing events & previous last_success_at!
            prev_success = res['event_run']['last_success_at']
            def boom(*_args, **_kwargs):
                raise RuntimeError('network down')
            fail_res = self.track_hot.refresh_events(db, pid, fetchers={
                'douyin_hot': boom,
                'ithome_rss': boom,
                'mydrivers_rss': boom,
                'ifanr_rss': boom,
            })
            self.assertEqual(fail_res['event_run']['status'], 'failed')
            self.assertEqual(fail_res['event_run']['last_success_at'], prev_success)
            self.assertEqual(len(fail_res['events']), 3)
            self.assertTrue(next(e for e in fail_res['events'] if e['id'] == n8['id'])['fav'])

            # studio_api.hot_items must never inject comment-hot:...
            legacy_hots = self.studio_api.hot_items(db, pid, self.radar.today())
            self.assertFalse(any(h['id'].startswith('comment-hot:') for h in legacy_hots))
        finally:
            db.close()

    def test_04_video_search_persistence_blocked_handling_and_topic_create(self):
        db, pid = self._fresh_db()
        try:
            # Simulate logged-in cookie file in isolated temp BAOKUAN_DATA
            cookie_file = self.radar.DY_STATE / 'cookies/default.json'
            cookie_file.parent.mkdir(parents=True, exist_ok=True)
            cookie_file.write_text(json.dumps({'cookies': [{'name': 'sessionid', 'value': 'dummy'}]}))
            self.radar.set_account(db, status='ready', blocked_at=0, message='已登录')

            mock_items = [
                {
                    'aweme_id': '7711000000000000001',
                    'url': 'https://www.douyin.com/video/7711000000000000001',
                    'desc': '比亚迪腾势N8实车静态体验，这配置值不值得等？',
                    'author': '懂车老王',
                    'likes': 5200,
                    'comments': 310,
                    'favorites': 420,
                    'shares': 180,
                    'views': None,
                    'published_at': '2026-11-22T06:00:00+00:00',
                },
                {
                    'aweme_id': '7711000000000000002',
                    'url': 'https://www.douyin.com/video/7711000000000000002',
                    'desc': '国内成品油价又要调了，老司机加油省钱小技巧',
                    'author': '养车大叔',
                    'likes': 18600,
                    'comments': 940,
                    'favorites': 1200,
                    'shares': 650,
                    'views': None,
                    'published_at': '2026-11-22T04:00:00+00:00',
                },
            ]
            msg = self.track_hot.search_videos(
                db, pid, '腾势N8',
                reader=lambda action, q, limit, days: {'ok': True, 'items': mock_items},
            )
            self.assertIn('2 条', msg)
            vp = self.track_hot.videos_payload(db, pid)
            # Sorted by likes desc: 18600 first, 5200 second
            self.assertEqual([v['aweme_id'] for v in vp['items']], ['7711000000000000002', '7711000000000000001'])
            self.assertIsNone(vp['items'][0]['views'])
            self.assertEqual(vp['search']['last_success_query'], '腾势N8')

            # Create a production topic directly from a hot video
            created = self.studio_api.mutate(db, '/projects', {
                'name': '油价调整前普通车主该注意什么',
                'ref_id': vp['items'][0]['id'],
            })
            self.assertTrue(created['ok'])
            self.assertEqual(created['project']['stage'], 'ready')

            # Blocked search must preserve previous saved videos and set account status PLATFORM_BLOCKED
            self.radar.set_account(db, last_search_at=0)
            with self.assertRaises(ValueError) as ctx:
                self.track_hot.search_videos(
                    db, pid, '比亚迪汉',
                    reader=lambda action, q, limit, days: {'ok': False, 'error': {'code': 'PLATFORM_BLOCKED'}},
                )
            self.assertIn('验证', str(ctx.exception))
            vp_after = self.track_hot.videos_payload(db, pid)
            self.assertEqual(len(vp_after['items']), 2)
            self.assertEqual(vp_after['account']['status'], 'PLATFORM_BLOCKED')
        finally:
            db.close()

    def test_05_dy_worker_detects_verification_page_title(self):
        class FakeLocator:
            async def count(self):
                return 0

        class FakePage:
            def __init__(self, title):
                self._title = title

            def locator(self, _sel):
                return FakeLocator()

            async def title(self):
                return self._title

        self.assertTrue(asyncio.run(self.dy_worker.is_captcha(FakePage('验证码中间页'))))
        self.assertTrue(asyncio.run(self.dy_worker.is_captcha(FakePage('抖音安全验证'))))
        self.assertFalse(asyncio.run(self.dy_worker.is_captcha(FakePage('比亚迪 - 抖音搜索'))))


if __name__ == '__main__':
    unittest.main()
