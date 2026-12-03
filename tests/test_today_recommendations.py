import importlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta
import base64
import subprocess
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
# Runtime captures BAOKUAN_DATA during import; isolate BEFORE importing any app module.
TEST_DATA = tempfile.TemporaryDirectory()
os.environ['BAOKUAN_DATA'] = TEST_DATA.name
import today_recommendations as feed


class Selection(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        self.v = dict(id='v1', published_at=self.now - 86400, title='原片', date='2027-01-14',
                      sample_count=10, comments=[dict(id='c1', text='真实评论', likes=0)],
                      like=20, play=None, evidence={})
        self.t = dict(id='c:v1:0', video_id='v1', title='怎么买车？', source='评论选题',
                      comment_count=3, quotes=[dict(id='c1', text='真实评论')])

    def test_done_normalization_and_source_identity(self):
        self.assertEqual(feed.select([self.t], [self.v], [dict(title='怎么 买车!', source_id='other')], self.now), [])
        self.assertEqual(feed.select([self.t], [self.v], [dict(title='改过的标题', source_id=self.t['id'])], self.now), [])

    def test_duplicates_future_stale_missing_and_boundary(self):
        duplicate = dict(self.t, id='second', title='怎么 买车！')
        self.assertEqual(len(feed.select([self.t, duplicate], [self.v], [], self.now)), 1)
        for epoch in (self.now + 1, self.now - 30 * 86400 - 1, None, float('nan')):
            self.assertEqual(feed.select([self.t], [dict(self.v, published_at=epoch)], [], self.now), [])
        self.assertEqual(len(feed.select([self.t], [dict(self.v, published_at=self.now - 30 * 86400)], [], self.now)), 1)

    def test_invalid_sample_counts_and_unverified_quotes(self):
        for n in (-1, True, 1, 11, 2.5):
            self.assertEqual(feed.select([dict(self.t, comment_count=n)], [self.v], [], self.now), [])
        t = dict(self.t, quotes=[dict(id='c1', text='被改写的评论'), dict(id='absent', text='虚构')])
        item = feed.select([t], [self.v], [], self.now)[0]
        self.assertEqual(item['verified_quotes'], [])
        self.assertEqual(feed.select([self.t], [self.v], [], self.now)[0]['verified_quotes'][0]['text'], '真实评论')

    def test_demand_sort_and_unknown_metrics_remain_unknown(self):
        extension = dict(self.t, id='e', title='拆解灵感', source='拆解延伸', comment_count=0)
        popular = dict(self.t, id='c2', title='买哪款车', comment_count=5)
        items = feed.select([extension, self.t, popular], [dict(self.v, like=float('inf'), play=-1)], [], self.now)
        self.assertEqual([t['id'] for t in items], ['c2', self.t['id'], 'e'])
        self.assertIsNone(items[0]['play']); self.assertIsNone(items[0]['like'])


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(TEST_DATA.name) / 'radar.sqlite3'
        with sqlite3.connect('file:/Users/m3air/Library/Application Support/BaokuanRadar/radar.sqlite3?mode=ro', uri=True) as source:
            with sqlite3.connect(cls.path) as target:
                source.backup(target)
        cls.radar = importlib.import_module('radar')
        assert cls.radar.DATA == Path(TEST_DATA.name).resolve(), 'Refuse tests against any other database'
        cls.api = importlib.import_module('studio_api')
        cls.db = cls.radar.connect()
        cls.api.init_schema(cls.db)
        cls.pid = cls.api.current(cls.db)
        p = cls.api.workbench.profile(cls.db,cls.pid)
        cls.api.mutate(cls.db, '/recommendations/setup', dict(field=p['field'], audience=p['audience'],
            keywords=p['keywords'], source_ids=[v['id'] for v in cls.api.library(cls.db,cls.pid)]))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_01_feed_refresh_does_not_touch_sources(self):
        before = self.db.execute('select count(*) from videos').fetchone()[0]
        data = self.api.read(self.db, '/recommendations', {}, {})
        self.assertGreater(len(data['items']), 0)
        self.assertEqual(data['extension_count'],0, 'Old personalized outlines must not survive reconfirmation')
        result = self.api.mutate(self.db, '/recommendations/refresh', {})
        self.assertTrue(result['refreshed_at'])
        self.assertEqual([x['id'] for x in result['items']], [x['id'] for x in data['items']])
        self.assertEqual(before, self.db.execute('select count(*) from videos').fetchone()[0])
        for t in data['items']:
            self.assertTrue(t['source_title']); self.assertTrue(t['source_date'])
            self.assertTrue(t['opening']); self.assertTrue(t['angle'])

    def test_06_setup_gate_source_scope_and_profile_change(self):
        key = 'recommendation_setup:' + self.pid
        saved = self.radar.setting(self.db, key)
        p = self.api.workbench.profile(self.db, self.pid)
        try:
            self.radar.put(self.db, key, {})
            self.assertEqual(self.api.read(self.db, '/recommendations', {}, {})['items'], [])
            self.api.mutate(self.db, '/recommendations/setup', dict(field='烹饪', audience='新手', keywords=['烹饪'], source_ids=[]))
            self.assertEqual(self.api.read(self.db, '/recommendations', {}, {})['items'], [])
            self.api.workbench.save_profile(self.db, dict(id=self.pid, field='另一个方向'))
            self.assertFalse(self.api.read(self.db, '/recommendations', {}, {})['setup']['ready'])
            with self.assertRaises(ValueError):
                self.api.mutate(self.db, '/recommendations/setup', dict(field='汽车', audience='选车', keywords=['汽车'], source_ids=['other-profile-video']))
        finally:
            self.api.workbench.save_profile(self.db, p)
            self.radar.put(self.db, key, saved)

    def test_02_favorite_and_refresh_persist_across_connection(self):
        t = self.api.read(self.db, '/recommendations', {}, {})['items'][0]
        first = self.api.mutate(self.db, '/topics/fav', dict(id=t['id'], fav=True))
        again = self.api.mutate(self.db, '/topics/fav', dict(id=t['id'], fav=True))
        self.assertEqual(first['id'], again['id'])
        reopened = self.radar.connect()
        data = self.api.read(reopened, '/recommendations', {}, {})
        self.assertTrue(data['refreshed_at'])
        self.assertTrue(next(x for x in data['items'] if x['id'] == t['id'])['fav'])
        self.assertIn(first['id'], [x['id'] for x in self.api.home(reopened, self.pid)['favs']])
        reopened.close()
        self.api.mutate(self.db, '/topics/fav', dict(id=t['id'], fav=False))

    def test_07_official_export_account_scope_dates_and_idempotence(self):
        own = self.api.own_account
        # The copied production account is never the synthetic test account.
        self.radar.put(self.db, 'own_account:' + self.pid, {})
        end = date.fromisoformat(self.radar.today()) - timedelta(days=1)
        script = '''from openpyxl import Workbook
from io import BytesIO
from datetime import date,timedelta
import sys
w=Workbook();s=w.active;s.append(['日期','总粉丝量','粉丝净增','吸粉量','脱粉量','回访粉丝量'])
end=date.fromisoformat(sys.argv[1])
for i,n in enumerate([101,101,100,99,99,99,99]):
 net=-1 if i in (2,3) else 0
 s.append([(end-timedelta(days=6-i)).isoformat(),n,net,0,-net,0])
b=BytesIO();w.save(b);sys.stdout.buffer.write(b.getvalue())
'''
        raw = subprocess.check_output([str(Path.home()/'Library/Application Support/TzFilmDouyin/venv/bin/python'), '-B','-c',script,end.isoformat()])
        own.bind(self.db,self.pid,dict(account_id='test-owned',name='隔离测试账号',track='汽车'))
        body=dict(account_id='test-owned',file_base64=base64.b64encode(raw).decode())
        preview=own.import_export(self.db,self.pid,body,preview=True)['preview']
        self.assertEqual((preview['count'],preview['fans'],preview['net']),(7,99,-2))
        with self.assertRaises(ValueError): own.import_export(self.db,self.pid,body)
        for _ in range(2): own.import_export(self.db,self.pid,dict(body,confirmed_account=True))
        m=own.metrics(self.db,self.pid)
        self.assertEqual((m['fans'],m['week'],m['count']),(99,-2,7));self.assertIsNone(m['today'])
        self.assertEqual(m['as_of'],end.isoformat())
        reopened=self.radar.connect();self.assertEqual(own.metrics(reopened,self.pid)['week'],-2);reopened.close()
        self.assertIsNone(own.metrics(self.db,'other-profile'))
        with self.assertRaises(ValueError): own.bind(self.db,self.pid,dict(account_id='other',name='不能混合'))
        with self.assertRaises(ValueError): own.import_export(self.db,self.pid,dict(body,account_id='wrong',confirmed_account=True))

    def test_08_export_invalid_values_missing_days_and_future_dates(self):
        own=self.api.own_account
        row=dict(day=self.radar.today(),fans=0,net=0,gained=0,lost=0,returning=0)
        self.assertEqual(own.validate([row])[0]['fans'],0)
        for changes in [dict(fans=None),dict(fans=True),dict(fans=-1),dict(net=1),dict(day='2099-01-01')]:
            with self.assertRaises(ValueError):own.validate([dict(row,**changes)])
        with self.assertRaises(ValueError):own.validate([row,row])
        with self.assertRaises(ValueError):own.parse(dict(file_base64='not-an-xlsx'))
        m=own.metrics(self.db,self.pid)
        self.db.execute('delete from studio_own_daily where profile_id=? and day=?',(self.pid,m['week_start']));self.db.commit()
        self.assertIsNone(own.metrics(self.db,self.pid)['week'])

    def test_03_done_exclusion_and_undo(self):
        t = self.api.read(self.db, '/recommendations', {}, {})['items'][0]
        self.api.mutate(self.db, '/topics/' + quote(t['id'], safe='') + '/mark_done', {})
        self.assertNotIn(t['id'], [x['id'] for x in self.api.read(self.db, '/recommendations', {}, {})['items']])
        record = self.db.execute('select id from studio_done where profile_id=? and source_id=?', (self.pid, t['id'])).fetchone()[0]
        self.api.mutate(self.db, '/done_topics/' + record, {}, 'DELETE')
        self.assertIn(t['id'], [x['id'] for x in self.api.read(self.db, '/recommendations', {}, {})['items']])

    def test_04_create_keeps_edited_name_source_and_opening(self):
        t = next(x for x in self.api.read(self.db, '/recommendations', {}, {})['items'] if not x['fav'])
        created = self.api.mutate(self.db, '/projects', dict(name='隔离验收：我自己的拍摄标题', ref_id=t['id']))['project']
        self.assertEqual(created['document']['title'], '隔离验收：我自己的拍摄标题')
        self.assertEqual(created['source_ids'], [t['video_id']])
        self.assertTrue(created['document']['opening'])
        self.assertEqual(created['stage'], 'ready')

    def test_05_profile_isolation_empty_and_refresh(self):
        pid = self.api.mutate(self.db, '/ips', {'IP名称': '隔离验收空方向', '一句话定位': '与正式资料隔离'})['id']
        try:
            self.api.mutate(self.db, '/ips/current', dict(id=pid))
            data = self.api.mutate(self.db, '/recommendations/refresh', {})
            self.assertEqual(data['items'], [])
            self.assertTrue(data['message']); self.assertEqual(data['source_count'], 0)
        finally:
            self.api.mutate(self.db, '/ips/current', dict(id=self.pid))


class CommentSignals(unittest.TestCase):
    def test_rank_deduplicate_unknown_and_original_text(self):
        comments = [dict(id='a',text='原句',likes=7,replies=1),dict(id='a',text='重复ID',likes=99),
                    dict(id='b',text='另一个问题',likes=6),dict(id='c',text='未知',likes=None),
                    dict(id='d',text='布尔值',likes=True),dict(id='e',text='负值',likes=-2)]
        video = dict(comments=comments,cmt=316,car_comments=dict(status='done',topics=[
            dict(question='共同问题',comment_ids=['a','a','b','absent'])]))
        insight=feed.comment_insights(video)
        self.assertEqual([x['id'] for x in insight['top_comments']],['a','b'])
        self.assertEqual(insight['top_comments'][0]['text'],'原句')
        self.assertEqual(insight['sample_count'],5)
        self.assertEqual(insight['missing_likes'],3)
        self.assertEqual(insight['repeated_questions'][0]['count'],2)
        self.assertEqual(insight['repeated_questions'][0]['likes'],13)
        self.assertEqual(feed.comment_insights(dict(video,car_comments=dict(status='stale',topics=video['car_comments']['topics'])))['repeated_questions'],[])

    def test_single_comment_requires_verified_positive_top_sample_rank(self):
        now=1800000000
        video=dict(id='v',published_at=now-100,sample_count=6,comments=[
            dict(id=str(i),text=f'原文{i}',likes=i) for i in range(6)])
        item=dict(id='q',video_id='v',title='车辆过弯如何',source='评论选题',comment_count=1,
                  quotes=[dict(id='5',text='原文5')])
        result=feed.select([item],[video],[],now)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['demand_signal'],'单条高赞线索')
        self.assertEqual(result[0]['max_comment_likes'],5)
        for q in [dict(id='0',text='原文0'),dict(id='5',text='篡改原文'),dict(id='absent',text='虚构')]:
            self.assertEqual(feed.select([dict(item,quotes=[q])],[video],[],now),[])

    def test_collector_preserves_unknown_instead_of_zero(self):
        import qovia
        def response(*args):
            return dict(items=[dict(cid='12345',text='缺指标'),dict(cid='12346',text='零指标',likes=0,reply_count=0)],has_more=False)
        result=qovia.comment_sample('7709121360047492394',requester=response,token='isolated-test')
        self.assertIsNone(result['comments'][0]['likes'])
        self.assertIsNone(result['comments'][0]['replies'])
        self.assertEqual(result['comments'][1]['likes'],0)
        for invalid in (True,1.2,-1,float('inf'),9007199254740992):
            self.assertIsNone(feed.comment_number(invalid))

    def test_zero_unknown_empty_and_whole_section_not_claimed(self):
        self.assertEqual(feed.comment_insights({})['top_comments'],[])
        data=feed.comment_insights(dict(comments=[dict(id='a',text='有效',likes=0),dict(id='b',text='未知')]))
        self.assertEqual(data['top_comments'],[])
        self.assertEqual(data['sample_count'],2)
        self.assertIsNone(data['platform_count'])


if __name__ == '__main__':
    unittest.main()
