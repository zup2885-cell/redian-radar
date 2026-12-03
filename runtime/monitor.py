"""Follow Douyin creators and queue evidence-based analysis without changing old notes."""
from contextlib import closing
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
import urllib.request
import uuid

import radar
import workbench

DAY=24*60*60
ERRORS={
    'NEED_LOGIN':'需要登录抖音，请打开采集与设置完成登录。',
    'PLATFORM_BLOCKED':'抖音要求本人验证，已暂停本次检查。',
    'RATE_LIMITED':'抖音暂时限制读取，已暂停本次检查。',
    'TIMEOUT':'读取博主主页超时，已保存的作品仍可查看。',
    'NEED_SETUP':'缺少原有的浏览器运行环境。',
    'BAD_CREATOR':'这不是可以打开的抖音博主主页链接。',
    'UPSTREAM_BROKEN':'暂时无法读取博主主页，可能是网络或页面发生变化。',
}
SCHEDULE_LABEL='local.azu.baokuan-radar.monitor'


def scheduler_enabled():
    """Only report the background job enabled when macOS currently lists it."""
    try:
        return subprocess.run(['launchctl','print',f'gui/{os.getuid()}/{SCHEDULE_LABEL}'],
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=3).returncode==0
    except (OSError,subprocess.TimeoutExpired):return False


def init_schema(db):
    db.executescript('''
    create table if not exists monitored_creators(
        id text primary key, profile_id text not null, url text not null,
        display_name text not null default '', added_epoch real not null,
        last_attempt real, last_complete real, last_error text not null default '',
        enabled integer not null default 1, unique(profile_id,url));
    create table if not exists monitored_videos(
        creator_id text not null, video_id text not null, first_seen real not null,
        published_epoch real, state text not null, error text not null default '',
        last_attempt real, segments text, primary key(creator_id,video_id));
    create table if not exists monitored_topic_links(
        profile_id text not null, video_id text not null, suggestion_index integer not null,
        topic_id text not null, primary key(profile_id,video_id,suggestion_index));
    create table if not exists monitored_portraits(
        creator_id text primary key, mime text not null, image blob not null,
        observed_at text not null);
    ''')
    with db:
        db.execute('begin immediate')
        columns = {row[1] for row in db.execute('pragma table_info(monitored_creators)')}
        if 'followers' not in columns:
            db.execute('alter table monitored_creators add column followers integer')
        if 'signature' not in columns:
            db.execute("alter table monitored_creators add column signature text not null default ''")


def normalize_creator_url(value):
    if not isinstance(value,str) or len(value)>4000:raise ValueError('请粘贴抖音博主主页链接。')
    match=re.search(r'https://[^\s<>"\']+',value)
    if not match:raise ValueError('请粘贴抖音博主主页链接。')
    url=match.group(0).rstrip('.,，。;；!！?？)]）')
    parsed=urlsplit(url)
    try:port=parsed.port
    except ValueError:raise ValueError('博主链接格式不正确。') from None
    if parsed.username or parsed.password or port is not None:
        raise ValueError('博主链接格式不正确。')
    if parsed.hostname in ('douyin.com','www.douyin.com'):
        match=re.fullmatch(r'/user/(MS4wLjAB[A-Za-z0-9_-]{5,200})/?',parsed.path)
        if match:return 'https://www.douyin.com/user/'+match.group(1)
    if parsed.hostname=='v.douyin.com' and re.fullmatch(r'/[A-Za-z0-9_-]{3,100}/?',parsed.path):
        return 'https://v.douyin.com/'+parsed.path.strip('/')+'/'
    raise ValueError('请使用抖音博主主页链接或分享短链接。')


def add_creator(db,request):
    pid=request.get('profile_id');workbench.profile(db,pid)
    url=normalize_creator_url(request.get('url',''))
    existing=db.execute('select id,enabled from monitored_creators where profile_id=? and url=?',(pid,url)).fetchone()
    if existing:
        if not existing['enabled']:return set_enabled(db,existing['id'],pid,True)
        return creator(db,existing['id'],pid)
    if db.execute('select count(*) from monitored_creators where profile_id=? and enabled=1',(pid,)).fetchone()[0]>=20:
        raise ValueError('同时最多跟踪 20 个博主，请先暂停一个账号。')
    ident=uuid.uuid4().hex
    db.execute('insert into monitored_creators(id,profile_id,url,added_epoch) values(?,?,?,?)',
               (ident,pid,url,time.time()))
    db.commit()
    return creator(db,ident,pid)


def creator(db,ident,pid):
    row=db.execute('select * from monitored_creators where id=? and profile_id=?',(ident,pid)).fetchone()
    if not row:raise ValueError('找不到这个博主。')
    return dict(row)


def delete_creator(db, ident, pid):
    with db:
        deleted = db.execute('delete from monitored_creators where id=? and profile_id=?', (ident, pid))
        if not deleted.rowcount:
            raise ValueError('找不到这个博主。')
        for table in ('monitored_portraits', 'latest_creator_slots', 'monitored_videos'):
            db.execute(f'delete from {table} where creator_id=?', (ident,))


def update_public_profile(db, ident, profile):
    if not isinstance(profile, dict):
        return
    followers = profile.get('followers')
    if type(followers) is int and 0 <= followers <= 9007199254740991:
        db.execute('update monitored_creators set followers=? where id=?', (followers, ident))
    signature = profile.get('signature')
    if isinstance(signature, str):
        db.execute('update monitored_creators set signature=? where id=?', (signature.strip()[:300], ident))


def creators(db,pid):
    workbench.profile(db,pid)
    missing = db.execute('''select c.id,max(v.followers) from monitored_creators c
        join monitored_videos m on m.creator_id=c.id join videos v on v.aweme_id=m.video_id
        where c.profile_id=? and c.followers is null and v.followers>0 and typeof(v.followers)='integer' group by c.id''', (pid,)).fetchall()
    if missing:
        with db:
            db.executemany('update monitored_creators set followers=? where id=? and followers is null',
                           [(fans, ident) for ident, fans in missing])
    rows=db.execute('select * from monitored_creators where profile_id=? order by added_epoch desc',(pid,)).fetchall()
    import focus
    return [dict(r,avatar_at=(db.execute('select observed_at from monitored_portraits where creator_id=?',(r['id'],)).fetchone() or [''])[0],
                 video_count=db.execute('select count(*) from monitored_videos where creator_id=?',(r['id'],)).fetchone()[0],
                 new_count=db.execute("select count(*) from monitored_videos where creator_id=? and state in ('queued','running','done','failed')",(r['id'],)).fetchone()[0],
                 benchmark=focus.creator_baseline(db,pid,r['id']),top_video=focus.creator_top(db,pid,r['id'])) for r in rows]


AVATAR_HOSTS=('douyinpic.com','byteimg.com','pstatp.com','snssdk.com')


def avatar_url_allowed(value):
    try:
        parsed=urlsplit(value)
        host=(parsed.hostname or '').lower()
        if len(value)>4096 or parsed.scheme!='https' or parsed.username or parsed.password or parsed.port not in (None,443):return False
        if not any(host==suffix or host.endswith('.'+suffix) for suffix in AVATAR_HOSTS):return False
        addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
        return bool(addresses) and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses)
    except (OSError,ValueError,TypeError):return False


class AvatarRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not avatar_url_allowed(newurl):raise ValueError('头像地址不受支持')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def save_avatar(db,ident,url):
    """Cache a small actual public avatar locally; never keep cookies or remote URLs."""
    if not avatar_url_allowed(url):return False
    try:
        request=urllib.request.Request(url,headers={'User-Agent':radar.UA,'Referer':'https://www.douyin.com/'})
        with urllib.request.build_opener(AvatarRedirect()).open(request,timeout=15) as response:
            data=response.read(1024*1024+1)
        if not data or len(data)>1024*1024:return False
        if data.startswith(b'\xff\xd8\xff'):mime='image/jpeg'
        elif data.startswith(b'\x89PNG\r\n\x1a\n'):mime='image/png'
        elif data.startswith((b'GIF87a',b'GIF89a')):mime='image/gif'
        elif data.startswith(b'RIFF') and data[8:12]==b'WEBP':mime='image/webp'
        else:return False
        db.execute('''insert into monitored_portraits values(?,?,?,?) on conflict(creator_id)
                   do update set mime=excluded.mime,image=excluded.image,observed_at=excluded.observed_at''',
                   (ident,mime,data,workbench.stamp()));db.commit();return True
    except (OSError,ValueError):return False


def avatar(db,pid,ident):
    creator(db,ident,pid)
    return db.execute('select mime,image from monitored_portraits where creator_id=?',(ident,)).fetchone()


def set_enabled(db,ident,pid,enabled,commit=True):
    current=creator(db,ident,pid)
    if type(enabled) is not bool:raise ValueError('跟踪状态不正确。')
    if enabled and not current['enabled'] and db.execute('select count(*) from monitored_creators where profile_id=? and enabled=1',(pid,)).fetchone()[0]>=20:
        raise ValueError('同时最多跟踪 20 个博主，请先暂停一个账号。')
    db.execute('update monitored_creators set enabled=? where id=?',(int(enabled),ident))
    if commit:db.commit()
    return creator(db,ident,pid)


def _read_creator(url,since):
    return radar.dy('creator',url,1,int(since),timeout=150)


def scan_creator(db,ident,pid,reader=None,at=None):
    row=creator(db,ident,pid)
    if not row['enabled']:return '该博主已暂停跟踪。'
    started=at if at is not None else time.time()
    cutoff=row['last_complete'] or row['added_epoch']
    account=radar.account(db)
    if account.get('status')=='RATE_LIMITED' and started-(account.get('blocked_at') or 0)>=DAY:
        radar.account_ready(db,'限流暂停期结束，按原间隔继续检查。');account=radar.account(db)
    if account.get('status') in ('NEED_LOGIN','PLATFORM_BLOCKED','RATE_LIMITED'):
        message=account.get('message') or ERRORS[account['status']]
        db.execute('update monitored_creators set last_error=? where id=?',(message,ident));db.commit()
        return message
    last=account.get('last_search_at') or 0
    gap=max(20,radar.setting(db,'search_gap_minutes'))*60
    if last and started-last<gap:
        minutes=max(1,int((gap-(started-last))/60)+1)
        message=f'距离上次抖音读取太近，约 {minutes} 分钟后可继续。'
        db.execute('update monitored_creators set last_error=? where id=?',(message,ident));db.commit()
        return message
    radar.set_account(db,last_search_at=started,last_read_kind='creator')
    db.execute('update monitored_creators set last_attempt=?,last_error=? where id=?',(started,'',ident));db.commit()
    response=(reader or _read_creator)(row['url'],cutoff)
    if not isinstance(response,dict) or not response.get('ok'):
        code=((response or {}).get('error') or {}).get('code','UPSTREAM_BROKEN') if isinstance(response,dict) else 'UPSTREAM_BROKEN'
        message=ERRORS.get(code,ERRORS['UPSTREAM_BROKEN'])
        if code in ('NEED_LOGIN','PLATFORM_BLOCKED','RATE_LIMITED'):
            radar.set_account(db,status=code,blocked_at=started,message=message)
        db.execute('update monitored_creators set last_error=? where id=?',(message,ident));db.commit()
        return message
    raw=response.get('items')
    if not isinstance(raw,list):raise ValueError('博主作品返回格式不正确。')
    profile=response.get('profile') if isinstance(response.get('profile'),dict) else {}
    import latest
    if latest.enabled(db):
        canonical=normalize_creator_url(response.get('resolved_url') or row['url'])
        uid=canonical.rsplit('/',1)[-1]
        items=latest.select_videos(raw,uid,started)
        if not items:
            update_public_profile(db, ident, profile)
            message='没有读到可核对发布时间的视频；图文和生活照不会导入。'
            db.execute('update monitored_creators set last_error=? where id=?',(message,ident));db.commit()
            return message
        saved=latest.accept_many(db,ident,items,'抖音博主主页',started,profile=profile)
        if isinstance(profile,dict) and profile.get('avatar_url'):save_avatar(db,ident,profile['avatar_url'])
        radar.account_ready(db,'已检查对标博主更新。')
        return f"已检查这位博主，本次读到 {saved['total']} 条作品，新增 {saved['added']} 条，连续记录已保留。"
    canonical=normalize_creator_url(response.get('resolved_url') or row['url'])
    duplicate=db.execute('select id from monitored_creators where profile_id=? and url=? and id!=?',(pid,canonical,ident)).fetchone()
    if duplicate:
        message='这个账号已经在跟踪列表中，请使用已有的博主记录。'
        db.execute('update monitored_creators set last_error=? where id=?',(message,ident));db.commit()
        return message
    workbench.save_public_items(db,pid,raw,'关注博主')
    update_public_profile(db, ident, profile)
    avatar_url=profile.get('avatar_url') if isinstance(profile.get('avatar_url'),str) else ''
    if avatar_url:save_avatar(db,ident,avatar_url)
    new_count=0
    for item in raw:
        clean=radar.search_item(item)
        if not clean:continue
        vid=clean['aweme_id']
        import author_baselines
        author_baselines.note_identity(db,vid,canonical.rsplit('/',1)[-1])
        published=item.get('published_epoch')
        if type(published) is not int or not 0<published<=started+DAY:published=None
        if published is None:state='unknown_time'
        elif published>=row['added_epoch']-60:state='queued'
        else:state='history'
        result=db.execute('''insert or ignore into monitored_videos
           (creator_id,video_id,first_seen,published_epoch,state) values(?,?,?,?,?)''',
                          (ident,vid,started,published,state))
        if result.rowcount and state=='queued':new_count+=1
    profile_name=profile.get('name') if isinstance(profile.get('name'),str) else ''
    name=profile_name.strip()[:150] or next((str(x.get('author') or '').strip()[:150] for x in raw if isinstance(x,dict) and x.get('author')),row['display_name'])
    complete=response.get('complete') is True
    message='' if complete else ('主页资料已读取，作品暂时没有读取到。' if not raw and profile else '主页结果可能不完整，下次会继续检查；已读取的作品仍保留。')
    db.execute('''update monitored_creators set url=?,display_name=?,last_complete=?,last_error=? where id=?''',
               (canonical,name or row['display_name'],started if complete else row['last_complete'],message,ident))
    import author_baselines
    author_baselines._promote(db,pid,canonical.rsplit('/',1)[-1],started)
    radar.account_ready(db,'已读取关注博主的公开作品。' if raw else '已读取博主主页资料，作品暂未读取到。')
    db.commit()
    return f'发现 {new_count} 条新增作品。'+message


def local_transcribe(row):
    if not row['play_url']:raise ValueError('缺少可用视频地址，请重新读取或粘贴逐字稿。')
    parsed=urlsplit(row['play_url'])
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('视频地址不可用，请重新读取公开信息。')
    if not radar.WHISPER_PYTHON.is_file() or not radar.WHISPER_MODEL.is_dir():
        raise ValueError('找不到本机语音识别模型。')
    radar.MEDIA.mkdir(parents=True,exist_ok=True,mode=0o700)
    handle=tempfile.NamedTemporaryFile(prefix='monitor-',suffix='.mp4',dir=radar.MEDIA,delete=False)
    target=Path(handle.name);handle.close()
    try:
        radar.download(row['play_url'],target)
        result=subprocess.run([str(radar.WHISPER_PYTHON),str(radar.HERE/'transcribe.py'),str(radar.WHISPER_MODEL),str(target)],
                              capture_output=True,text=True,timeout=900)
        doc=json.loads(result.stdout.strip().splitlines()[-1])
        if result.returncode or not doc.get('ok') or not isinstance(doc.get('text'),str):
            raise ValueError('本机语音转写未完成。')
        text=radar.simplified(doc['text'].strip())
        if len(re.sub(r'\W','',text))<20:raise ValueError('没有得到足够的口播文字，可手动补充逐字稿。')
        segments=doc.get('segments') if isinstance(doc.get('segments'),list) else []
        return text,segments
    except (OSError,ValueError,IndexError,subprocess.TimeoutExpired,json.JSONDecodeError):
        raise ValueError('本机转写未完成，请检查视频地址或手动补充逐字稿。') from None
    finally:
        try:target.unlink()
        except OSError:pass


def analyze_queued(db,ident,pid,force=False,transcriber=None,analyzer=None,at=None,only_video=None):
    creator(db,ident,pid)
    now=at if at is not None else time.time()
    rows=db.execute("select * from monitored_videos where creator_id=? and state in ('queued','failed') order by first_seen,video_id",(ident,)).fetchall()
    done=failed=0
    for item in rows:
        if only_video and item['video_id']!=only_video:continue
        if not force and item['last_attempt'] and now-item['last_attempt']<DAY:continue
        vid=item['video_id']
        db.execute("update monitored_videos set state='running',last_attempt=?,error='' where creator_id=? and video_id=?",(now,ident,vid));db.commit()
        try:
            row=db.execute('select * from videos where aweme_id=?',(vid,)).fetchone()
            if not row:raise ValueError('原视频记录不存在。')
            if not (row['transcript'] or '').strip():
                transcript,segments=(transcriber or local_transcribe)(row)
                db.execute("update videos set transcript=?,transcript_source='whisper',updated_at=? where aweme_id=? and (transcript is null or trim(transcript)='')",
                           (transcript,workbench.stamp(),vid))
                db.execute('update monitored_videos set segments=? where creator_id=? and video_id=?',
                           (json.dumps(segments,ensure_ascii=False),ident,vid));db.commit()
                row=db.execute('select * from videos where aweme_id=?',(vid,)).fetchone()
            # Existing user analyses remain intact; a new one is generated only when absent.
            if not row['analysis']:
                if row['status']=='irrelevant':raise ValueError('这条旧记录曾被标为不相关，原判断已保留。')
                import focus
                relevance=focus.screen(db,pid,vid)
                if relevance['status']!='related':
                    message='领域相关性待确认。' if relevance['status']=='review' else '与当前领域无关，已跳过拆解。'
                    db.execute('update monitored_videos set state=?,error=? where creator_id=? and video_id=?',
                               (relevance['status'],message,ident,vid));db.commit();continue
                run=analyzer or radar.process
                if not run(db,vid,force=True,field=workbench.profile(db,pid)['field']):
                    raise ValueError('逐字稿已保存，但自动拆解未完成，可稍后重试。')
            db.execute("update monitored_videos set state='done',error='' where creator_id=? and video_id=?",(ident,vid));db.commit();done+=1
        except Exception as exc:
            message=str(exc)[:180] if isinstance(exc,ValueError) else '分析未完成，原资料已保留。'
            db.execute("update monitored_videos set state='failed',error=? where creator_id=? and video_id=?",(message,ident,vid));db.commit();failed+=1
    return done,failed


def video_status(db,pid,vid):
    rows=db.execute('''select mv.creator_id,mv.state,mv.error,mv.segments,mc.display_name from monitored_videos mv
       join monitored_creators mc on mc.id=mv.creator_id where mc.profile_id=? and mv.video_id=?
       order by mv.first_seen desc''',(pid,vid)).fetchall()
    if not rows:return None
    row=dict(rows[0]);row['has_timestamps']=bool(row.pop('segments'))
    return row


def save_suggestion(db,request):
    pid=request.get('profile_id');vid=request.get('id');index=request.get('index')
    ref=workbench.get_ref(db,vid,pid)
    analysis=ref.get('old_analysis') or {}
    ideas=analysis.get('adapted_topics') or []
    if type(index) is not int or not 0<=index<len(ideas):raise ValueError('找不到这条选题建议。')
    old=db.execute('select topic_id from monitored_topic_links where profile_id=? and video_id=? and suggestion_index=?',(pid,vid,index)).fetchone()
    if old:return workbench.get_topic(db,old['topic_id'])
    idea=ideas[index]
    document={'title':str(idea['title'])[:200],'angle':str(idea.get('source_mechanism',''))[:1000],
              'audience':str(analysis.get('audience',''))[:500],'reason':str(analysis.get('summary',''))[:2000],
              'opening':str(idea.get('opening',''))[:2000],
              'outline':[str(x)[:1000] for x in idea.get('outline',[])[:20]],
              'materials':[],'validation':'','risks':str(analysis.get('gaps',''))[:2000]}
    topic=workbench.save_topic(db,{'profile_id':pid,'document':document,'source_ids':[vid]})
    db.execute('insert into monitored_topic_links values(?,?,?,?)',(pid,vid,index,topic['id']));db.commit()
    return topic


def run_scheduled():
    with radar.single('tick') as available:
        if not available:return '其他任务正在运行，稍后自动重试。'
        with closing(radar.connect()) as db:
            import video_tools
            video_tools.recover(db)
            video_tools.queue_all(db)
            tool_result=video_tools.run_next(db)
            if tool_result:return tool_result
            import evidence
            import weekly
            import author_baselines
            db.execute("update weekly_reports set status=case when report is null then 'failed' else 'done' end,error='上次汇总中断，原有结果已保留。' where status='running'");db.commit()
            db.execute("update monitored_videos set state='queued',error='上次任务中断，等待重试。' where state='running'");db.commit()
            db.execute("update reference_evidence set status='queued',error='上次任务中断，等待重试。' where status='running'");db.commit()
            db.execute("update track_video_searches set status='queued',message='上次任务中断，等待重试。' where status='running'");db.commit()
            db.execute("update author_baseline_jobs set status='queued',error='上次读取中断，等待重试。' where status='running'");db.commit()
            # Weekly work must not starve behind an evidence job waiting for its read interval.
            try:
                weekly_result=weekly.maybe_generate(db)
                if weekly_result:return weekly_result
            except Exception:
                radar.log(db,'每周汇总未完成，保留已有报告。','warn')
            import collection
            collection.recover(db)
            collection.queue_all(db)
            result=collection.run_next(db)
            if result is not None:return result
            import latest
            if latest.enabled(db):
                import car_comments
                return car_comments.run_next(db) or evidence.analyze_collected(db) or latest.refresh_due(db) or '最新视频暂时没有新任务。'
            result=evidence.analyze_collected(db)
            if result is not None:return result
            track=db.execute("select * from track_video_searches where status='queued' order by started_at limit 1").fetchone()
            if track:
                try:workbench.track_read_guard(db)
                except ValueError as error:return '赛道作品等待读取：'+str(error)
                claimed=db.execute("""update track_video_searches set status='running',message='正在读取抖音搜索结果'
                    where profile_id=? and track=? and query=? and status='queued'""",
                    (track['profile_id'],track['track'],track['query'])).rowcount;db.commit()
                if not claimed:return '赛道作品等待任务已取消或更新。'
                try:return workbench.discover_track_videos(db,track['profile_id'],track['track'],track['query'])
                except ValueError as error:
                    db.execute("""update track_video_searches set status='queued',message='等待下次可读取时间。'
                        where profile_id=? and track=? and status='running'""",(track['profile_id'],track['track']));db.commit()
                    return '赛道作品读取未完成：'+str(error)
            result=author_baselines.read_next(db)
            collection.queue_all(db)
            return result or '没有到期的抖音读取任务。'
