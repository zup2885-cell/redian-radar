import importlib
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
os.environ['BAOKUAN_DISABLE_COVER_FETCH'] = '1'


def _tiny_png():
    """Build a valid 2x2 solid PNG without external dependencies."""
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    ihdr = struct.pack('>IIBBBBB', 2, 2, 8, 2, 0, 0, 0)
    raw = b'\x00' + b'\x30\x60\xd0' * 2 + b'\x00' + b'\x30\x60\xd0' * 2
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')


class CreatorFeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.radar = importlib.import_module('radar')
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.enterClassContext(mock.patch.object(cls.radar,'DATA',root))
        cls.path = root / 'radar.sqlite3'
        assert 'Application Support/BaokuanRadar' not in str(cls.path), 'Tests must never touch production DB'
        prod_db = Path.home() / 'Library/Application Support/BaokuanRadar/radar.sqlite3'
        if not prod_db.is_file():
            raise unittest.SkipTest('未找到本机快照库')
        with sqlite3.connect(prod_db.as_uri() + '?mode=ro', uri=True) as source:
            with sqlite3.connect(cls.path) as target:
                source.backup(target)
        cls.latest = importlib.import_module('latest')
        cls.creator_feed = importlib.import_module('creator_feed')
        cls.collection = importlib.import_module('collection')
        cls.studio_api = importlib.import_module('studio_api')
        cls.monitor = importlib.import_module('monitor')
        cls.db = cls.radar.connect()
        cls.addClassCleanup(cls.db.close)
        cls.studio_api.init_schema(cls.db)
        cls.pid = cls.studio_api.current(cls.db)
        # The copied production snapshot may already contain viewed markers.
        # These tests exercise a fresh reader state in the isolated copy only.
        cls.db.execute('delete from studio_video_views where profile_id=?', (cls.pid,))
        cls.db.commit()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_01_select_videos_robust_and_sorted(self):
        uid = 'MS4wLjABAAAA_TEST_UID_001'
        now = 1800000000
        rows = [
            'not-a-dict',
            {'extra': 'bad-type', 'author': 'bad-type', 'aweme_id': '1234567890123456789'},
            # Wrong author
            {'extra': {'source_id': '7700000000000000001', 'content_type': 'video', 'published_at': '2027-01-14T10:00:00+00:00', 'video_dur_s': 60},
             'author': {'sec_uid': 'MS4wLjABAAAA_OTHER', 'nickname': '别人'}},
            # Photo/note excluded
            {'extra': {'source_id': '7700000000000000002', 'content_type': 'photo', 'published_at': '2027-01-14T10:00:00+00:00'},
             'author': {'sec_uid': uid, 'nickname': '测试博主'}},
            # Future timestamp excluded
            {'aweme_id': '7700000000000000003', 'author_sec_uid': uid, 'duration': 30, 'published_epoch': now + 600},
            # Valid older video
            {'aweme_id': '7700000000000000010', 'author_sec_uid': uid, 'author': '测试博主', 'duration': 45,
             'published_epoch': now - 7200, 'desc': '旧视频'},
            # Duplicate ID with newer epoch wins
            {'aweme_id': '7700000000000000010', 'author_sec_uid': uid, 'author': '测试博主', 'duration': 45,
             'published_epoch': now - 3600, 'desc': '旧视频更新'},
            # Valid newer Qovia video with malformed metrics (non-dict)
            {'extra': {'source_id': '7700000000000000020', 'content_type': 'video', 'published_at': '2027-01-15T07:00:00+00:00', 'video_dur_s': 80},
             'author': {'sec_uid': uid, 'nickname': '测试博主'}, 'metrics': 'broken', 'text': '新视频'},
            # Flat image aweme_type=68 excluded
            {'aweme_id': '7700000000000000030', 'author_sec_uid': uid, 'aweme_type': 68, 'duration': 10, 'published_epoch': now - 100},
        ]
        picked = self.latest.select_videos(rows, uid, at=now, limit=20)
        self.assertEqual([x['aweme_id'] for x in picked], ['7700000000000000020', '7700000000000000010'])
        self.assertEqual(picked[1]['desc'], '旧视频更新')
        self.assertEqual(self.latest.select_latest(rows, uid, at=now)['aweme_id'], '7700000000000000020')
        self.assertIsNone(self.latest.parse_epoch(float('nan')))
        self.assertIsNone(self.latest.parse_epoch(float('inf')))

    def test_02_recovers_afei_history_preserves_paused_and_isolates_profiles(self):
        data = self.studio_api.read(self.db, '/creator-feed', {}, {})
        self.assertEqual(data['total_creators'], 3)
        self.assertEqual(data['enabled_creators'], 2)
        self.assertEqual(data['paused_creators'], 1)
        self.assertEqual(data['total_videos'], 4)
        self.assertEqual(data['unread_videos'], 4)
        # Strictly sorted newest publication first
        self.assertEqual(
            [item['id'] for item in data['items']],
            ['7710477724636253455', '7709365318379982122', '7709121360047492394', '7697491683952735817'],
        )
        # Wu Pei stays paused; never auto-enabled
        wupei = next(c for c in data['creators'] if c['id'] == '31dabe5a46624bb1aedbce86562c8f99')
        self.assertFalse(wupei['enabled'])
        self.assertEqual(wupei['status'], '已暂停')
        # Recovered Afei historical video mapped via exact sec_uid
        afei_old = next(i for i in data['items'] if i['id'] == '7709365318379982122')
        self.assertEqual(afei_old['creator_id'], '6438736d85be418aac62eeba6a750f24')
        self.assertEqual(afei_old['sample_count'], 83)
        self.assertEqual([c['likes'] for c in afei_old['comment_insights']['top_comments'][:3]], [44, 36, 16])
        self.assertGreaterEqual(len(afei_old['topics']), 3)
        # Unknown metrics on Nov 21 video stay None, not 0
        afei_new = next(i for i in data['items'] if i['id'] == '7710477724636253455')
        self.assertIsNone(afei_new['views'])
        self.assertEqual(afei_new['sample_count'], 0)
        self.assertEqual(afei_new['comment_insights']['top_comments'], [])
        # Recommendation setup source_ids gate remains unchanged (only Wu Pei approved)
        rec = self.studio_api.read(self.db, '/recommendations', {}, {})
        self.assertEqual({item['video_id'] for item in rec['items']}, {'7709121360047492394'})

        # Profile isolation: a new empty profile sees nothing and cannot view or read cover from legacy
        other_pid = self.studio_api.mutate(self.db, '/ips', {'IP名称': '隔离测试方向', '一句话定位': '独立方向'})['id']
        try:
            self.studio_api.mutate(self.db, '/ips/current', {'id': other_pid})
            empty = self.studio_api.read(self.db, '/creator-feed', {}, {})
            self.assertEqual(empty['total_creators'], 0)
            self.assertEqual(empty['total_videos'], 0)
            with self.assertRaises(ValueError):
                self.studio_api.mutate(self.db, '/creator-feed/view', {'video_id': '7709365318379982122', 'viewed': True})
            with self.assertRaises(ValueError):
                self.creator_feed.get_cover(self.db, other_pid, '7709365318379982122', fetch=False)
        finally:
            self.studio_api.mutate(self.db, '/ips/current', {'id': self.pid})

    def test_03_nickname_without_sec_uid_never_falsely_links(self):
        fake_vid = '7799000000000000001'
        self.db.execute('''insert or replace into videos(aweme_id,day,keyword,url,desc,author,platform,status,created_at,updated_at)
          values(?,'2026-11-21','test','https://www.douyin.com/video/'||?,'同昵称陌生视频','说车的阿飞','douyin','imported','2026-11-21T00:00:00+08:00','2026-11-21T00:00:00+08:00')''', (fake_vid, fake_vid))
        self.db.execute('''insert or replace into research_refs values(?,?,'unassigned','',0,'test','2026-11-21T00:00:00+08:00','2026-11-21T00:00:00+08:00')''', (self.pid, fake_vid))
        self.db.commit()
        try:
            self.assertNotIn(fake_vid, self.creator_feed.tracked_video_ids(self.db, self.pid))
        finally:
            self.db.execute('delete from research_refs where video_id=?', (fake_vid,))
            self.db.execute('delete from videos where aweme_id=?', (fake_vid,))
            self.db.commit()

    def test_04_viewed_state_persists_across_reopen_and_mark_all(self):
        vid = '7710477724636253455'
        res = self.studio_api.mutate(self.db, '/creator-feed/view', {'video_id': vid, 'viewed': True})
        self.assertTrue(res['viewed'])
        self.assertEqual(res['unread_videos'], 3)
        # Reopen fresh DB connection to prove persistence
        fresh = self.radar.connect()
        try:
            feed = self.studio_api.read(fresh, '/creator-feed', {}, {})
            item = next(i for i in feed['items'] if i['id'] == vid)
            self.assertTrue(item['viewed'])
            afei = next(c for c in feed['creators'] if c['id'] == '6438736d85be418aac62eeba6a750f24')
            self.assertEqual(afei['unread_count'], 1)
            # Toggle back to unread
            res2 = self.studio_api.mutate(fresh, '/creator-feed/view', {'video_id': vid, 'viewed': False})
            self.assertFalse(res2['viewed'])
            self.assertEqual(res2['unread_videos'], 4)
            # Mark single creator all viewed
            res3 = self.studio_api.mutate(fresh, '/creator-feed/view-all', {'creator_id': '6438736d85be418aac62eeba6a750f24'})
            self.assertEqual(res3['marked'], 2)
            self.assertEqual(res3['unread_videos'], 2)
            # Invalid inputs rejected
            with self.assertRaises(ValueError):
                self.studio_api.mutate(fresh, '/creator-feed/view', {'video_id': vid, 'viewed': 'yes'})
            # Clean up views for subsequent tests
            fresh.execute('delete from studio_video_views where profile_id=?', (self.pid,))
            fresh.commit()
        finally:
            fresh.close()

    def test_05_topic_actions_on_recovered_video_and_custom_video_project(self):
        feed = self.studio_api.read(self.db, '/creator-feed', {}, {})
        afei_old = next(i for i in feed['items'] if i['id'] == '7709365318379982122')
        topic = afei_old['topics'][0]
        # Fav topic from recovered historical video
        fav = self.studio_api.mutate(self.db, '/topics/fav', {'id': topic['id'], 'fav': True})
        self.assertTrue(fav['ok'])
        feed2 = self.studio_api.read(self.db, '/creator-feed', {}, {})
        topic2 = next(t for t in next(i for i in feed2['items'] if i['id'] == '7709365318379982122')['topics'] if t['id'] == topic['id'])
        self.assertTrue(topic2['fav'])
        # Create project keeping edited title and source video
        proj = self.studio_api.mutate(self.db, '/projects', {'name': '自改标题：金葵花车机中文问题', 'ref_id': topic['id']})['project']
        self.assertEqual(proj['document']['title'], '自改标题：金葵花车机中文问题')
        self.assertEqual(proj['source_ids'], ['7709365318379982122'])
        # Create custom project linked directly to commentless video
        custom = self.studio_api.mutate(self.db, '/projects', {'name': '老雷克萨斯情怀选题', 'ref_video_id': '7710477724636253455'})['project']
        self.assertEqual(custom['source_ids'], ['7710477724636253455'])
        # Mark done reflects in creator_feed
        self.studio_api.mutate(self.db, f"/topics/{topic['id']}/mark_done", {})
        feed3 = self.studio_api.read(self.db, '/creator-feed', {}, {})
        topic3 = next(t for t in next(i for i in feed3['items'] if i['id'] == '7709365318379982122')['topics'] if t['id'] == topic['id'])
        self.assertTrue(topic3['done'])
        # Cleanup
        self.studio_api.mutate(self.db, '/topics/fav', {'id': topic['id'], 'fav': False})
        done_id = self.db.execute('select id from studio_done where source_id=?', (topic['id'],)).fetchone()[0]
        self.studio_api.mutate(self.db, '/done_topics/' + done_id, {}, 'DELETE')

    def test_06_accept_many_keeps_history_slot_monotonic_and_bounds_queue(self):
        uid = 'MS4wLjABAAAA_CONT_HISTORY_01'
        creator = self.monitor.add_creator(self.db, {'profile_id': self.pid, 'url': 'https://www.douyin.com/user/' + uid})
        cid = creator['id']
        now = 1800000000
        try:
            batch1 = [
                {'aweme_id': f'77500000000000000{i:02d}', 'author_sec_uid': uid, 'author': '连续记录博主',
                 'desc': f'视频 {i}', 'duration': 40,
                 'published_epoch': now - (i * 86400 if i < 4 else (40 + i) * 86400)}
                for i in range(6)
            ]
            # Add duplicate of video 0 to verify deduplication
            batch1.append(dict(batch1[0]))
            saved = self.latest.accept_many(self.db, cid, batch1, '测试批量', checked_at=now)
            self.assertEqual(saved['total'], 6)
            self.assertEqual(saved['added'], 6)
            self.assertEqual(saved['latest_id'], '7750000000000000000')
            # Bounded queue: only <=30d recent works (max 3) enqueued, NOT the 40+ day backfill works
            queued = {r[0] for r in self.db.execute("select video_id from collection_jobs where video_id like '77500000000000000%'")}
            self.assertEqual(queued, {'7750000000000000000', '7750000000000000001', '7750000000000000002'})
            # Subsequent older batch does NOT delete previous works or move latest slot backward
            older = [{'aweme_id': '7750000000000000099', 'author_sec_uid': uid, 'author': '连续记录博主',
                      'desc': '更早视频', 'duration': 40, 'published_epoch': now - 90 * 86400}]
            saved2 = self.latest.accept_many(self.db, cid, older, '测试旧批', checked_at=now + 60)
            self.assertEqual(saved2['latest_id'], '7750000000000000000')
            stored_count = self.db.execute('select count(*) from monitored_videos where creator_id=?', (cid,)).fetchone()[0]
            self.assertEqual(stored_count, 7)
            # queue_all keeps historical jobs unarchived and does not auto-enqueue old backfill works
            self.collection.queue_all(self.db)
            queued_after = {r[0] for r in self.db.execute("select video_id from collection_jobs where video_id like '77500000000000000%' and status!='archived'")}
            self.assertEqual(queued_after, queued)
            # Manual enqueue works on any historical tracked work
            self.collection.enqueue(self.db, '7750000000000000099')
            self.assertIsNotNone(self.db.execute("select 1 from collection_jobs where video_id='7750000000000000099'").fetchone())
        finally:
            self.db.execute("delete from collection_jobs where video_id like '77500000000000000%'")
            self.db.execute('delete from monitored_videos where creator_id=?', (cid,))
            self.db.execute('delete from latest_creator_slots where creator_id=?', (cid,))
            self.db.execute('delete from monitored_creators where id=?', (cid,))
            self.db.execute("delete from research_refs where video_id like '77500000000000000%'")
            self.db.execute("delete from video_author_ids where video_id like '77500000000000000%'")
            self.db.execute("delete from videos where aweme_id like '77500000000000000%'")
            self.db.commit()

    def test_07_cover_cache_security_and_heic_conversion(self):
        vid = '7709121360047492394'
        # Rejects non-allowlisted hosts / private IPs without calling network
        self.assertFalse(self.creator_feed.cache_cover(self.db, vid, 'http://127.0.0.1/secret.jpg'))
        self.assertFalse(self.creator_feed.cache_cover(self.db, vid, 'https://example.com/a.jpg'))
        # Rejects HTML error page even from mock fetcher
        self.assertFalse(self.creator_feed.cache_cover(self.db, vid, 'https://p3-sign.douyinpic.com/a.jpg', fetcher=lambda u: b'<html>403</html>'))
        # Caches valid PNG via mock fetcher
        png = _tiny_png()
        self.assertTrue(self.creator_feed.cache_cover(self.db, vid, 'https://p3-sign.douyinpic.com/a.png', fetcher=lambda u: png))
        got = self.creator_feed.get_cover(self.db, self.pid, vid, fetch=False)
        self.assertEqual(got['mime'], 'image/png')
        self.assertEqual(got['image'], png)
        # HEIC -> JPEG conversion using /usr/bin/sips when available
        if os.path.isfile('/usr/bin/sips'):
            with tempfile.TemporaryDirectory() as tmp:
                p_in = Path(tmp) / 'in.png'
                p_heic = Path(tmp) / 'in.heic'
                p_in.write_bytes(png)
                res = subprocess.run(['/usr/bin/sips', '-s', 'format', 'heic', str(p_in), '--out', str(p_heic)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
                if res.returncode == 0 and p_heic.is_file():
                    heic_bytes = p_heic.read_bytes()
                    self.assertEqual(self.creator_feed.sniff_image(heic_bytes), 'image/heic')
                    self.assertTrue(self.creator_feed.cache_cover(self.db, vid, 'https://p3-sign.douyinpic.com/a.heic', fetcher=lambda u: heic_bytes))
                    got_jpg = self.creator_feed.get_cover(self.db, self.pid, vid, fetch=False)
                    self.assertEqual(got_jpg['mime'], 'image/jpeg')
                    self.assertTrue(got_jpg['image'].startswith(b'\xff\xd8\xff'))

    def test_08_cover_url_dns_and_fake_ip_boundaries(self):
        def fake_dns(ip):
            return [(2, 1, 6, '', (ip, 443))]

        with mock.patch('creator_feed.socket.getaddrinfo', return_value=fake_dns('203.0.113.10')):
            self.assertFalse(self.creator_feed.cover_url_allowed('https://p3-sign.douyinpic.com/a.jpg'))
        with mock.patch('creator_feed.socket.getaddrinfo', return_value=fake_dns('1.1.1.1')):
            self.assertTrue(self.creator_feed.cover_url_allowed('https://p3-sign.douyinpic.com/a.jpg'))
            self.assertFalse(self.creator_feed.cover_url_allowed('http://p3-sign.douyinpic.com/a.jpg'))
            self.assertFalse(self.creator_feed.cover_url_allowed('https://p3-sign.douyinpic.com:8443/a.jpg'))
            self.assertFalse(self.creator_feed.cover_url_allowed('https://user@p3-sign.douyinpic.com/a.jpg'))
            self.assertFalse(self.creator_feed.cover_url_allowed('https://evil.example.com/a.jpg'))
        with mock.patch('creator_feed.socket.getaddrinfo', return_value=fake_dns('198.18.0.42')):
            self.assertTrue(self.creator_feed.cover_url_allowed('https://p3-sign.douyinpic.com/a.jpg'))
            self.assertFalse(self.creator_feed.cover_url_allowed('https://evil.example.com/a.jpg'))
        for blocked_ip in ('127.0.0.1', '10.0.0.5', '192.168.1.10', '169.254.169.254', '::1'):
            with mock.patch('creator_feed.socket.getaddrinfo', return_value=fake_dns(blocked_ip)):
                self.assertFalse(self.creator_feed.cover_url_allowed('https://p3-sign.douyinpic.com/a.jpg'),
                                 f'Expected {blocked_ip} to be rejected')


if __name__ == '__main__':
    unittest.main()
