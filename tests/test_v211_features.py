"""Offline regression coverage for v2.11.0 Studio contracts."""
import base64
from contextlib import closing
from datetime import date, datetime, timedelta
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))


def xlsx_fixture(rows, shared=False, alternate_sheet=False, inflated=0):
    sheet = []
    strings = []
    for index, row in enumerate(rows, 1):
        cells = []
        for column, value in enumerate(row):
            address = f'{chr(65+column)}{index}'
            if value is None:
                continue
            if isinstance(value, str) and shared and index == 1:
                cells.append(f'<c r="{address}" t="s"><v>{len(strings)}</v></c>')
                strings.append(f'<si><r><t>{escape(value)}</t></r></si>')
            elif isinstance(value, str) and index == 1:
                cells.append(f'<c r="{address}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
            else:
                kind = 'str' if isinstance(value, str) else 'n'
                cells.append(f'<c r="{address}" t="{kind}"><v>{escape(str(value))}</v></c>')
        sheet.append(f'<row r="{index}">{"".join(cells)}</row>')
    namespace = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    result = BytesIO()
    with ZipFile(result, 'w', ZIP_DEFLATED) as archive:
        target = 'sheet2.xml' if alternate_sheet else 'sheet1.xml'
        archive.writestr('xl/worksheets/'+target, f'<worksheet xmlns="{namespace}"><sheetData>{"".join(sheet)}</sheetData></worksheet>')
        if strings:
            archive.writestr('xl/sharedStrings.xml', f'<sst xmlns="{namespace}">{"".join(strings)}</sst>')
        if alternate_sheet:
            ns = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
            archive.writestr('xl/workbook.xml', f'<workbook xmlns="{namespace}" xmlns:r="{ns}"><sheets><sheet r:id="rId2"/></sheets></workbook>')
            archive.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>')
        if inflated:
            archive.writestr('padding', b'x'*inflated)
    return result.getvalue()


class V211Features(unittest.TestCase):
    def setUp(self):
        import car_comments
        import dy_worker
        import monitor
        import own_account
        import radar
        import server
        import studio_api
        import today_recommendations
        import track_hot
        import video_breakdown
        import workbench
        self.radar, self.api, self.server = radar, studio_api, server
        self.account, self.monitor, self.dy = own_account, monitor, dy_worker
        self.comments, self.feed, self.hot = car_comments, today_recommendations, track_hot
        self.workbench, self.breakdown = workbench, video_breakdown
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(radar, DATA=self.root, DY_STATE=self.root/'dy-account', MEDIA=self.root/'media'))
        self.db = self.enterContext(closing(radar.connect()))
        studio_api.init_schema(self.db)

    def new_persona(self):
        data = {'IP名称':'AI工具测评', '一句话定位':'AI效率工具', '目标受众':'刚入职的剪辑师',
                '内容支柱':'AI工作流、手机剪辑、MacBook测评', '雷达关键词':'AI、MacBook、手机',
                '表达风格':'直接简短', '身份背景':'独立剪辑师', '视频形式':'录屏口播',
                '时长偏好':'一分钟', '口吻样本':'咱们直接看效果', '常用标题句式':'新手怎么选',
                '禁区':'不声称工具已经试过', '变现方式':'工具课程', '适合的选题':'手机字幕',
                '主页链接':'https://www.douyin.com/user/MS4wLjABTestUser'}
        pid = self.api.mutate(self.db, '/ips', data)['id']
        self.api.mutate(self.db, '/ips/current', {'id':pid})
        return pid, data

    def save_video(self, pid, index=1, title='AI 工具教程', likes=100, epoch=None, duration=90, followers=None):
        vid = str(7712000000000000000+index)
        stamp = datetime.fromtimestamp(epoch, self.radar.CST).isoformat() if epoch else ''
        self.db.execute('''insert into videos(aweme_id,platform,desc,url,author,likes,comments,followers,duration,published_at)
            values(?,'douyin',?,?, '对标博主',?,12,?,?,?)''',
            (vid,title,'https://www.douyin.com/video/'+vid,likes,followers,duration,stamp))
        self.db.execute('insert into research_refs(profile_id,video_id,added_at,updated_at) values(?,?,?,?)',
                        (pid,vid,self.workbench.stamp(),self.workbench.stamp()))
        self.db.commit()
        return vid

    def save_comments(self, pid, vid):
        comments = [dict(id=str(10001+i),text=text,likes=i,replies=0) for i,text in enumerate(
            ['MacBook 上字幕工具怎么安装？','手机模板下载链接在哪里？','这个工具真好用','太贵了，订阅有点贵'])]
        self.db.execute('''insert into reference_evidence(profile_id,video_id,status,comments,comments_status,comments_at,updated_at,requested_at)
            values(?,?,'materials',?,'sample',?,?,0)''',
            (pid,vid,json.dumps(comments),self.workbench.stamp(),self.workbench.stamp()))
        self.db.commit()
        return comments

    def test_xlsx_stdlib_shared_inline_direct_and_excel_dates(self):
        day = date.fromisoformat(self.radar.today()) - timedelta(days=2)
        serial = (day - date(1899,12,30)).days
        rows = [self.account.HEADERS, [serial,10,1,1,0,0], [(day+timedelta(days=1)).isoformat(),11,1,1,0,1]]
        for shared, alternate in [(True, True), (False, False)]:
            raw = xlsx_fixture(rows, shared=shared, alternate_sheet=alternate)
            with patch('subprocess.run', side_effect=AssertionError('Excel import launched a subprocess')):
                saved, parsed = self.account.parse(dict(file_base64=base64.b64encode(raw).decode()))
            self.assertEqual(saved,raw)
            self.assertEqual([row['fans'] for row in parsed],[10,11])
            self.assertEqual(parsed[0]['day'], day.isoformat())

        for bad in ([['作品标题', *rows[0][1:]], *rows[1:]], [['日期 ', *rows[0][1:]], *rows[1:]],
                    [rows[0]+['额外列'], *rows[1:]], [rows[0]], [rows[0]]+[rows[1]]*367):
            with self.assertRaisesRegex(ValueError,'粉丝数据'):
                self.account.parse(dict(file_base64=base64.b64encode(xlsx_fixture(bad)).decode()))
        with self.assertRaisesRegex(ValueError,'解压'):
            self.account.parse(dict(file_base64=base64.b64encode(xlsx_fixture(rows,inflated=5_000_001)).decode()))
        with self.assertRaisesRegex(ValueError,'文件内容'):
            self.account.parse(dict(file_base64='!'))

    def test_universal_track_switch_and_search(self):
        pid, persona = self.new_persona()
        identity = self.api.identity(self.db,pid)
        for label in persona:
            self.assertEqual(identity[label],persona[label])
        self.assertFalse(identity['is_auto_track'])
        self.assertTrue(self.hot.is_auto_profile(self.db,'legacy'))
        self.workbench.save_profile(self.db,dict(id='legacy',pillars=['手机测评']))
        self.assertFalse(self.hot.is_auto_profile(self.db,'legacy'))
        self.radar.save_hot(self.db,self.radar.today(),[dict(rank=1,word='旧榜 MacBook 推出新款',hot_value=9)],'bilibili')
        rss = b'<rss><channel><item><title>MacBook update</title><link>https://example.com/news</link></item></channel></rss>'
        doc = self.hot.refresh_events(self.db,pid,{
            'douyin_hot':lambda:[dict(rank=1,word='手机剪辑用 AI',hot_value=10)],
            'ithome_rss':lambda _:rss,'mydrivers_rss':lambda _:rss,'ifanr_rss':lambda _:rss,
            'bili_hot':lambda:[dict(rank=1,word='短剧花絮',hot_value=11)],
        })
        self.assertEqual([d['id'] for d in doc['directions']],['pillar_0','pillar_1','pillar_2'])
        self.assertEqual(doc['track_name'],'AI效率工具')
        self.assertTrue(any('旧榜' in event['title'] and event['track_match'] for event in doc['events']))
        self.assertTrue(any('短剧' in event['title'] and not event['track_match'] for event in doc['events']))
        raw = dict(aweme_id='7712000000000000001',desc='AI手机 MacBook 剪辑',
                   likes=10,published_at=(self.radar.now()-timedelta(hours=1)).isoformat())
        for query in ('AI','手机','MacBook'):
            self.radar.put(self.db,'dy_account',{})
            with patch.object(self.radar,'account',return_value=dict(logged_in=True)):
                self.hot.search_videos(self.db,pid,query,reader=lambda *args:dict(ok=True,items=[raw]))
        self.assertEqual(self.hot.videos_payload(self.db,pid)['items'][0]['title'],raw['desc'])
        self.assertEqual(self.db.execute('select track from track_video_results where profile_id=?',(pid,)).fetchone()[0],'general')
        self.assertIn('手机剪辑',self.api.available_categories(self.db,pid))
        vid = self.save_video(pid)
        self.api.mutate(self.db,'/videos/category',dict(id=vid,category='工具实操'))
        self.assertIn('工具实操',self.api.available_categories(self.db,pid))
        with self.assertRaises(ValueError):
            self.api.mutate(self.db,'/videos/category',dict(id=vid,category='工具\x00实操'))

    def test_comment_and_persona_prompt_and_signature(self):
        pid, persona = self.new_persona()
        vid = self.save_video(pid)
        comments = self.save_comments(pid,vid)
        self.assertTrue(self.comments.candidate(comments[0]))
        def model(prompt):
            self.assertIn(persona['目标受众'],prompt)
            self.assertIn(persona['一句话定位'],prompt)
            return dict(vehicle_context='字幕工具',topics=[dict(question='字幕工具如何安装', comment_ids=['10001'],
                                                                shoot='录屏展示操作步骤', opening='我们先看安装方式')])
        report = self.comments.generate(self.db,vid,classifier=model)
        self.assertEqual(report['topics'][0]['comment_ids'],['10001'])
        insight = self.feed.comment_insights(dict(comments=comments))
        self.assertEqual(insight['intent_breakdown'],dict(question=2,praise=1,critique=1,other=0,total=4,
                                                          question_pct=50.0,praise_pct=25.0,critique_pct=25.0))
        self.assertIn('resource_tool',[f['facet'] for f in insight['facet_counts']])
        before = self.breakdown.profile_signature(self.db,pid)['hash']
        self.api.mutate(self.db,'/ips/'+pid,{'口吻样本':'先给你看前后对比'})
        self.assertNotEqual(self.breakdown.profile_signature(self.db,pid)['hash'],before)
        self.assertEqual(self.api.identity(self.db,pid)['身份背景'],persona['身份背景'])

    def test_research_analytics_range_baseline_and_unknown(self):
        pid, _ = self.new_persona()
        public = self.dy.creator_profile(dict(nickname='剪辑师',mplatform_followers_count=1920,signature=' 公开签名 '),
                                         'uid','uid')
        self.assertEqual((public['followers'], public['signature']), (1920,'公开签名'))
        cid = self.monitor.add_creator(self.db,dict(profile_id=pid,url='https://www.douyin.com/user/MS4wLjABArchive'))['id']
        empty = self.monitor.add_creator(self.db,dict(profile_id=pid,url='https://www.douyin.com/user/MS4wLjABUnknown'))['id']
        self.api.mutate(self.db,'/accounts/'+empty,dict(enabled=False),'PATCH')
        self.api.mutate(self.db,'/accounts/'+cid,dict(signature='公开签名'),'PATCH')
        now = self.radar.now().replace(hour=13,minute=15)
        data = [(1,400,'AI 怎么操作？',59),(4,100,'3 个字幕工具',180),(16,50,'MacBook 对比',480),(50,None,'#剪辑',None)]
        ids = []
        for i,(ago,likes,title,duration) in enumerate(data,1):
            epoch = int((now-timedelta(days=ago)).timestamp())
            vid = self.save_video(pid,i,title,likes,epoch,duration,followers=2100+i)
            ids.append(vid)
            self.db.execute('''insert into monitored_videos(creator_id,video_id,first_seen,published_epoch,state)
                values(?,?,?,?,'done')''',(cid,vid,epoch,epoch))
        self.save_comments(pid,ids[0])
        self.api.mutate(self.db,'/videos/category',dict(id=ids[1],category='手动分类'))
        result = self.api.read(self.db,'/research',{'range':'7'},{})
        accounts = {row['id']:row for row in result['accounts']}
        acct = accounts[cid]
        self.assertEqual((acct['fans'],acct['signature'],acct['median_likes'],acct['viral_rate'],acct['works_in_range']),
                         (2104,'公开签名',100,33.3,2))
        self.assertEqual(self.monitor.creator(self.db,cid,pid)['followers'],2104)
        self.assertEqual(acct['creator_videos'][1]['category_source'],'manual')
        self.assertIsNone(acct['creator_videos'][-1]['ratio'])
        for key in ('fans','median_likes','avg_likes','viral_rate','weekly_freq'):
            self.assertIsNone(accounts[empty][key])
        report = result['creator_reports'][cid]
        self.assertEqual(report['period_compare']['likes_diff_pct'],300.0)
        self.assertEqual(report['high_low_pair']['low']['id'],ids[2])
        self.assertEqual(report['high_low_pair']['metric_ratios']['like'],8.0)
        self.assertIsNone(report['high_low_pair']['metric_ratios']['play'])
        self.assertEqual(report['audience_portrait']['total_samples'],4)
        overview = result['summary_analytics']
        self.assertEqual(overview['overview'],dict(creator_count=1,video_count=2,comment_count=4,
                                                  overall_median_likes=250,viral_count=1,range_days=7))
        self.assertEqual([x['count'] for x in overview['duration_buckets']],[1,0,1,0,0])
        self.assertEqual(overview['title_patterns'][0]['examples'],['AI 怎么操作？'])
        self.assertEqual(overview['publish_timing']['by_hour_bucket'][1]['count'],2)
        trends = self.api.read(self.db,'/research',{'range':'0'}, {})['summary_analytics']['topic_trends']
        self.assertEqual(sum(month['count'] for month in trends),4)
        self.assertIn('weekly_previous',result)
        with self.assertRaises(ValueError):
            self.api.read(self.db,'/research',{'range':'180'}, {})

    def test_deletion_and_notifications(self):
        pid, _ = self.new_persona()
        cid = self.monitor.add_creator(self.db,dict(profile_id=pid,url='https://www.douyin.com/user/MS4wLjABDelete'))['id']
        vid = self.save_video(pid)
        self.db.execute('insert into monitored_videos(creator_id,video_id,first_seen,state) values(?,?,0,\'done\')',(cid,vid))
        self.db.execute('insert into latest_creator_slots(creator_id,video_id) values(?,?)',(cid,vid))
        self.db.execute("insert into monitored_portraits values(?,'image/png',x'00','')",(cid,))
        self.db.commit()
        with self.assertRaises(ValueError):
            self.monitor.delete_creator(self.db,cid,'legacy')
        self.api.mutate(self.db,'/accounts/'+cid,{},'DELETE')
        for table in ('monitored_creators','monitored_videos','monitored_portraits','latest_creator_slots'):
            self.assertEqual(self.db.execute(f'select count(*) from {table}').fetchone()[0],0)
        self.assertIsNotNone(self.db.execute('select aweme_id from videos where aweme_id=?',(vid,)).fetchone())

        day = self.radar.today()
        notes = self.api.mutate(self.db,'/home',dict(action='add',day=day,text='默认提醒'))['notes']
        note_id = notes[0]['id']
        self.api.mutate(self.db,'/home',dict(action='add',day=day,text='上午十一点',publish_time='11:00'))
        self.api.mutate(self.db,'/ips/current',dict(id='legacy'))
        self.api.mutate(self.db,'/home',dict(action='add',day=day,text='另一人设提醒'))
        with self.assertRaisesRegex(ValueError,'找不到这条待办'):
            self.api.mutate(self.db,'/home',dict(action='delete',id=note_id))
        notify = Mock()
        for clock, count in [('08:59',0),('09:00',2),('09:30',0),('11:00',1),('11:01',0)]:
            self.assertEqual(self.server.check_due_notifications(self.db,datetime.fromisoformat(day+'T'+clock),notify),count)
        self.assertEqual(sorted(call.args[0] for call in notify.call_args_list),sorted(['默认提醒','上午十一点','另一人设提醒']))
        self.api.mutate(self.db,'/ips/current',dict(id=pid))
        self.assertNotIn(note_id,[n['id'] for n in self.api.mutate(self.db,'/home',dict(action='delete',id=note_id))['notes']])

    def test_recommendations_cache_and_edit_invalidation(self):
        pid, persona = self.new_persona()
        epoch = int(self.radar.now().timestamp())-3600
        vid = self.save_video(pid,epoch=epoch)
        cid = self.monitor.add_creator(self.db,dict(profile_id=pid,url='https://www.douyin.com/user/MS4wLjABCached'))['id']
        self.db.execute('insert into monitored_videos(creator_id,video_id,first_seen,published_epoch,state) values(?,?,?,?,?)',
                        (cid,vid,epoch,epoch,'done'))
        self.db.commit()
        self.save_comments(pid,vid)
        self.comments.generate(self.db,vid,classifier=lambda _:dict(vehicle_context='字幕工具',topics=[
            dict(question='字幕工具怎么用',comment_ids=['10001','10002'],shoot='录屏介绍字幕工具',opening='选好字幕工具')]))
        self.feed.configure(self.db,pid,dict(field='AI效率工具',audience=persona['目标受众'],keywords=['AI'],source_ids=[vid]),
                            self.api.library(self.db,pid))
        before = self.api.read(self.db,'/recommendations',{}, {})
        item = before['items'][0]
        self.assertFalse(before['regenerated'])
        self.assertIn('尚未按新受众重新生成拍法',before['message'])
        def model(prompt):
            self.assertIn(persona['口吻样本'],prompt)
            self.assertIn(persona['禁区'],prompt)
            return dict(items=[dict(id=item['id'],opening='剪辑师，来看字幕怎么装',angle='录屏演示与提问对应的操作')])
        self.feed.regenerate_for_profile(self.db,pid,model)
        after = self.api.read(self.db,'/recommendations',{}, {})
        self.assertTrue(after['regenerated'])
        self.assertTrue(after['regenerated_at'])
        self.assertEqual(after['items'][0]['title'],item['title'])
        self.assertEqual(after['items'][0]['opening'],'剪辑师，来看字幕怎么装')
        saved = self.api.mutate(self.db,'/topics/fav',dict(id=item['id'],fav=True))
        self.assertEqual(self.workbench.get_topic(self.db,saved['id'])['document']['opening'],'剪辑师，来看字幕怎么装')
        with self.assertRaisesRegex(ValueError,'没有的数字'):
            self.feed.regenerate_for_profile(self.db,pid,lambda _: dict(items=[dict(id=item['id'],opening='省 99 分钟',angle='演示效果')]))
        self.api.mutate(self.db,'/ips/'+pid,{'表达风格':'严谨'})
        self.assertFalse(self.api.read(self.db,'/recommendations',{}, {})['regenerated'])

    def test_public_sync_updates_public_snapshot_and_respects_read_gap(self):
        pid,_ = self.new_persona()
        url = 'https://www.douyin.com/user/MS4wLjABTestUser'
        self.account.bind(self.db,pid,dict(account_id='mine',name='本人',homepage_url=url))
        account = self.radar.account
        with patch.object(self.radar,'account',side_effect=lambda db:dict(account(db),logged_in=True)):
            epoch = int(self.radar.now().timestamp())-3600
            reader = Mock(return_value=dict(ok=True,profile=dict(followers=0),items=[
                dict(aweme_id='1',published_epoch=epoch),dict(aweme_id='1',published_epoch=epoch),
                dict(aweme_id='2',published_epoch=epoch-8*86400)]))
            self.assertIn('作品 1 条',self.account.sync_public_profile(self.db,pid,reader))
            self.assertEqual(reader.call_args.args[:3],('creator',url,1))
            self.assertEqual(reader.call_args.kwargs,{'timeout':150})
            with self.assertRaisesRegex(ValueError,'太近'):
                self.account.sync_public_profile(self.db,pid,reader)
            self.assertEqual(reader.call_count,1)
        self.assertEqual(self.account.binding(self.db,pid)['followers'],0)
        self.assertEqual(self.api.mutate(self.db,'/monitor/refresh',{})['monitor']['fans'],0)

    def test_http_static_traversal_jobs_and_method(self):
        ui = self.root/'ui'
        (ui/'nested').mkdir(parents=True)
        (ui/'studio.html').write_text('studio')
        (ui/'workbench.html').write_text('legacy')
        (ui/'nested/asset.js').write_text('asset')
        (self.root/'private.js').write_text('private')
        (ui/'alias.js').symlink_to(self.root/'private.js')
        note = self.api.mutate(self.db,'/home',dict(action='add',text='待删除',day=self.radar.today()))['notes'][0]
        http = self.enterContext(self.server.ThreadingHTTPServer(('127.0.0.1',0),self.server.Handler))
        self.enterContext(patch.object(self.server,'UI',ui))
        thread = Thread(target=http.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(thread.join,5)
        self.addCleanup(http.shutdown)
        def request(method,path,data=None):
            with closing(HTTPConnection('127.0.0.1',http.server_port,timeout=5)) as connection:
                connection.request(method,path,body=json.dumps(data) if data is not None else None)
                response = connection.getresponse()
                return response.status, response.read(), response.getheader('Cache-Control')
        self.assertEqual(request('GET','/index.html'),(200,b'studio','no-store'))
        self.assertEqual(request('GET','/legacy'),(200,b'legacy','no-store'))
        self.assertEqual(request('GET','/nested/asset.js'),(200,b'asset','no-store'))
        for path in ('/../private.js','/%2e%2e/private.js','/alias.js','/nested'):
            self.assertEqual(request('GET',path)[0],404)
        self.assertEqual(json.loads(request('GET','/api/health')[1])['version'],'2.14.0')
        jobs = ['/api/studio/recommendations/regenerate','/api/studio/own-account/sync-public']
        with patch.object(self.server,'start_job',side_effect=[True,False,True,False]):
            for route in jobs:
                self.assertEqual(request('POST',route,{})[0],202)
                self.assertEqual(request('POST',route,{})[0],409)
        cid = self.monitor.add_creator(self.db,dict(profile_id='legacy',url='https://www.douyin.com/user/MS4wLjABDelete'))['id']
        self.assertEqual(request('DELETE','/api/studio/accounts/'+cid)[0],200)
        self.assertEqual(request('POST','/api/studio/home',dict(action='delete',id=note['id']))[0],200)

    def test_native_notification_passes_text_as_an_argument(self):
        text = '提醒「今天」\n第二行'
        with patch.object(self.server.subprocess,'run',return_value=Mock(returncode=0)) as run:
            self.assertTrue(self.server._send_macos_notification(text))
        args = run.call_args.args[0]
        self.assertEqual(args[:2],['/usr/bin/osascript','-e'])
        self.assertEqual(args[-1],text)
        self.assertNotIn(text,args[2])

    def test_frontend_contract_fields_and_ui_assets(self):
        pid, _ = self.new_persona()
        epoch = int(self.radar.now().timestamp()) - 3600
        vid = self.save_video(pid, index=1, title='AI 剪辑对比', likes=300, epoch=epoch, duration=95)
        cid = self.monitor.add_creator(self.db, dict(profile_id=pid, url='https://www.douyin.com/user/MS4wLjABContract'))['id']
        self.db.execute(
            'insert into monitored_videos(creator_id,video_id,first_seen,published_epoch,state) values(?,?,?,?,\'done\')',
            (cid, vid, epoch, epoch),
        )
        self.save_comments(pid, vid)

        all_payload = self.api.all_data(self.db, pid)
        self.assertIn('persona', all_payload)
        self.assertFalse(all_payload['persona']['is_auto_track'])
        for key in ('IP名称', '一句话定位', '目标受众', '内容支柱', '雷达关键词', '口吻样本', '禁区', '主页链接'):
            self.assertIn(key, all_payload['persona'])

        res_payload = self.api.read(self.db, '/research', {'range': '30'}, {})
        self.assertEqual(res_payload['range_days'], 30)
        cvids = res_payload['accounts'][0]['creator_videos']
        self.assertIn('author', cvids[0])
        self.assertEqual(res_payload['creator_reports'][cid]['period_compare']['curr_title'], 'AI 剪辑对比')

        vb_payload = self.breakdown.build(self.db, pid, self.api.library(self.db, pid))
        ci = vb_payload['items'][0]['comment_insights']
        self.assertIn('intent_breakdown', ci)
        self.assertIn('facet_counts', ci)
        self.assertGreaterEqual(len(ci.get('all_samples') or []), 1)

        real_ui = Path(__file__).resolve().parents[1] / 'runtime' / 'ui'
        http = self.enterContext(self.server.ThreadingHTTPServer(('127.0.0.1', 0), self.server.Handler))
        self.enterContext(patch.object(self.server, 'UI', real_ui))
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(http.shutdown)
        for asset in ('/', '/studio-design.css', '/studio-core.js', '/studio-hot.js', '/studio-breakdown.js', '/studio-home.js', '/studio-research.js'):
            with closing(HTTPConnection('127.0.0.1', http.server_port, timeout=5)) as conn:
                conn.request('GET', asset)
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 200, asset)
                self.assertEqual(resp.getheader('Cache-Control'), 'no-store', asset)

    def test_reviewer_p0_p1_regressions(self):
        import subprocess
        import studio_analytics

        # 1. P0 osascript '--' option termination (mocked notification + real osascript arg probe)
        with patch.object(self.server.subprocess, 'run', return_value=Mock(returncode=0)) as run:
            self.assertTrue(self.server._send_macos_notification('-probe'))
        args = run.call_args.args[0]
        self.assertEqual(args[-2:], ['--', '-probe'])
        real_osa = subprocess.run(
            ['/usr/bin/osascript', '-e', 'on run argv\nreturn item 1 of argv\nend run', '--', '-probe'],
            capture_output=True, text=True, timeout=5, check=False,
        )
        self.assertEqual(real_osa.returncode, 0)
        self.assertEqual(real_osa.stdout.strip(), '-probe')

        # 2. P1 background JOB error propagation into /api/studio/grab (including empty message)
        def fail_work():
            raise ValueError('背景搜索测试异常')

        def silent_fail_work():
            raise ValueError()

        with patch.object(self.server.radar, 'single') as single_ctx:
            single_ctx.return_value.__enter__.return_value = True
            for fn, expected_err in ((fail_work, '背景搜索测试异常'), (silent_fail_work, 'ValueError')):
                self.assertTrue(self.server.start_job('失败测试', fn, lock=True))
                import time
                for _ in range(50):
                    with self.server.JOB_LOCK:
                        if self.server.JOB['name'] is None:
                            snap = dict(self.server.JOB)
                            break
                    time.sleep(0.02)
                grab = self.api.read(self.db, '/grab', {}, snap)
                self.assertIn(expected_err, grab['error'])

        # 3. P1 own_account homepage rebind cleanup + incomplete public sync guard
        pid, persona = self.new_persona()
        self.account.bind(self.db, pid, dict(account_id='mine', name='本人', homepage_url='https://www.douyin.com/user/MS4wLjABOldHost'))
        with patch.object(self.radar, 'account', return_value=dict(logged_in=True, status='ready')):
            reader = Mock(return_value=dict(ok=True, complete=True, profile=dict(followers=8800), items=[
                dict(aweme_id='11', published_epoch=int(self.radar.now().timestamp()) - 300),
            ]))
            self.account.sync_public_profile(self.db, pid, reader)
        self.assertEqual(self.account.binding(self.db, pid)['followers'], 8800)
        self.account.bind(self.db, pid, dict(account_id='mine', name='本人', homepage_url='https://www.douyin.com/user/MS4wLjABNewHost'))
        rebound = self.account.binding(self.db, pid)
        self.assertNotIn('followers', rebound)
        self.assertNotIn('recent_7d_posts', rebound)
        for partial_payload in (
            dict(ok=True, complete=False, profile=dict(followers=5200), items=[]),
            dict(ok=True, profile=dict(followers=5200), items=[]),
        ):
            with patch.object(self.radar, 'account', return_value=dict(logged_in=True, status='ready')):
                self.account.sync_public_profile(self.db, pid, Mock(return_value=partial_payload))
            partial_bound = self.account.binding(self.db, pid)
            self.assertEqual(partial_bound['followers'], 5200)
            self.assertNotIn('recent_7d_posts', partial_bound)

        # 4. P1 regenerate_for_profile unit/metric guard ('2 步' / '2 万点赞' + '播放' -> cannot mint '2 万播放')
        epoch = int(self.radar.now().timestamp()) - 3600
        vid = self.save_video(pid, index=9, title='2 步搞定 MacBook 字幕，已获 2 万点赞，实测播放体验', likes=100, epoch=epoch, duration=90)
        cid = self.monitor.add_creator(self.db, dict(profile_id=pid, url='https://www.douyin.com/user/MS4wLjABShared'))['id']
        self.db.execute('insert into monitored_videos(creator_id,video_id,first_seen,published_epoch,state) values(?,?,?,?,?)',
                        (cid, vid, epoch, epoch, 'done'))
        # 5. P1 shared video between legacy & non-auto IP keeps both reports isolated and valid simultaneously
        self.db.execute('insert or ignore into research_refs(profile_id,video_id,added_at,updated_at) values(?,?,?,?)',
                        ('legacy', vid, self.workbench.stamp(), self.workbench.stamp()))
        legacy_cmts = [dict(id='20001', text='后排空间和续航怎么样？', likes=10, replies=0)]
        self.db.execute('''insert into reference_evidence(profile_id,video_id,status,comments,comments_status,comments_at,updated_at,requested_at)
            values('legacy',?,'materials',?,'sample',?,?,0)''',
            (vid, json.dumps(legacy_cmts), self.workbench.stamp(), self.workbench.stamp()))
        self.db.commit()
        self.save_comments(pid, vid)
        legacy_rep = self.comments.generate(self.db, vid, classifier=lambda _: dict(vehicle_context='空间续航', topics=[
            dict(question='后排空间和续航怎么样', comment_ids=['20001'], shoot='展示后排空间与续航测试', opening='看看后排空间和续航')
        ]), pid='legacy')
        self.assertEqual(legacy_rep['status'], 'done')
        # Switch current back to legacy, then generate specifically for non-auto pid
        self.api.mutate(self.db, '/ips/current', {'id': 'legacy'})
        rep = self.comments.generate(self.db, vid, classifier=lambda _: dict(vehicle_context='字幕与模板工具', topics=[
            dict(question='MacBook上字幕工具与模板资源怎么安装下载', comment_ids=['10001', '10002'], shoot='录屏演示安装与模板使用', opening='2步教你搞定字幕与模板工具')
        ]), pid=pid)
        self.assertEqual(rep['status'], 'done')
        self.assertEqual(self.comments.get(self.db, vid, pid='legacy')['status'], 'done')
        self.assertEqual(self.comments.get(self.db, vid, pid=pid)['status'], 'done')
        self.api.mutate(self.db, '/ips/current', {'id': pid})
        self.feed.configure(self.db, pid, dict(field='AI效率工具', audience=persona['目标受众'], keywords=['MacBook'], source_ids=[vid]),
                            self.api.library(self.db, pid))
        rec_item = self.api.read(self.db, '/recommendations', {}, {})['items'][0]
        with self.assertRaisesRegex(ValueError, '没有的数字'):
            self.feed.regenerate_for_profile(
                self.db, pid,
                lambda _: dict(items=[dict(id=rec_item['id'], opening='这条带来 2 万播放', angle='按字幕工具步骤拍')]),
            )

        # 6. P1 studio_analytics _likelihood does not force 1.0x videos into >=1.5x or <=0.7x
        even_videos = []
        for idx in (21, 22, 23):
            ev_id = self.save_video(pid, index=idx, title=f'普通测试 {idx}', likes=100, epoch=epoch - idx * 60, duration=70)
            self.db.execute('insert into monitored_videos(creator_id,video_id,first_seen,published_epoch,state) values(?,?,?,?,?)',
                            (cid, ev_id, epoch - idx * 60, epoch - idx * 60, 'done'))
            even_videos.append(ev_id)
        self.db.execute('delete from monitored_videos where creator_id=? and video_id=?', (cid, vid))
        self.db.commit()
        an = studio_analytics.build(self.db, pid, self.api.accounts(self.db, pid), self.api.library(self.db, pid), '0')
        self.assertEqual(an['summary_analytics']['likely_hit']['videos'], [])
        self.assertEqual(an['summary_analytics']['likely_flop']['videos'], [])
