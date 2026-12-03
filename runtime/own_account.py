"""Account-scoped official daily exports. No invented current-day or weekly data."""
import base64
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
import subprocess

import radar
import workbench


def init_schema(db):
    db.execute('''create table if not exists studio_own_daily(
        profile_id text not null,account_id text not null,day text not null,
        fans integer not null,net integer not null,gained integer not null,lost integer not null,
        returning_fans integer not null,source_hash text not null,imported_at text not null,
        primary key(profile_id,account_id,day))''')
    db.commit()


def binding(db, pid):
    return radar.setting(db, 'own_account:' + pid) or {}


def bind(db, pid, body):
    ident = workbench.text(body.get('account_id'), '抖音号', 32, True)
    name = workbench.text(body.get('name'), '抖音昵称', 80, True)
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,32}', ident):
        raise ValueError('抖音号格式不正确')
    old = binding(db, pid)
    if old and old['account_id'] != ident:
        raise ValueError('当前方向已绑定其他账号，请先新建创作方向，避免混合账号数据')
    track = workbench.text(body.get('track', old.get('track', '')), '计划赛道', 100)
    result = dict(old, account_id=ident, name=name, bound_at=old.get('bound_at') or workbench.stamp(),
                  mode='官方 Excel 导入', track=track)
    radar.put(db, 'own_account:' + pid, result)
    return result


def save_avatar(db, pid, account_id, raw):
    """Save an explicitly verified account portrait locally, independent of CDN expiry."""
    account = binding(db, pid)
    if not account or account.get('account_id') != account_id:
        raise ValueError('头像与当前绑定账号不匹配')
    if not isinstance(raw, bytes) or not 20 <= len(raw) <= 120000:
        raise ValueError('头像文件大小不正确')
    if not raw.startswith(b'\xff\xd8\xff') or not raw.endswith(b'\xff\xd9'):
        raise ValueError('请使用已核对的 JPEG 头像')
    account.update(avatar_data='data:image/jpeg;base64,' + base64.b64encode(raw).decode('ascii'),
                   avatar_source='抖音创作者中心', avatar_saved_at=workbench.stamp())
    radar.put(db, 'own_account:' + pid, account)
    return account


def validate(rows, today=None):
    today = today or radar.today()
    if not isinstance(rows, list) or not 1 <= len(rows) <= 366:
        raise ValueError('表格需要 1–366 天的数据')
    result = []
    seen = set()
    for row in rows:
        try:
            day = date.fromisoformat(row['day'])
        except (ValueError, TypeError, KeyError):
            raise ValueError('表格日期不正确') from None
        if not '2000-01-01' <= day.isoformat() <= today or row['day'] in seen:
            raise ValueError('日期重复、超出范围或晚于今天')
        seen.add(row['day'])
        for key in ('fans', 'net', 'gained', 'lost', 'returning'):
            n = row.get(key)
            if type(n) is not int or not (-10_000_000_000 if key == 'net' else 0) <= n <= 10_000_000_000:
                raise ValueError('粉丝指标必须是有效整数，空值不能视为零')
        if row['net'] != row['gained'] - row['lost']:
            raise ValueError('粉丝净增不等于吸粉量减脱粉量')
        result.append(row)
    result.sort(key=lambda x: x['day'])
    for previous, current in zip(result, result[1:]):
        if date.fromisoformat(current['day']) - date.fromisoformat(previous['day']) == timedelta(days=1):
            if current['fans'] - previous['fans'] != current['net']:
                raise ValueError('相邻两天的总粉丝变化与净增不一致，请核对原表')
    return result


def parse(body):
    encoded = body.get('file_base64')
    if not isinstance(encoded, str) or len(encoded) > 160000:
        raise ValueError('Excel 文件不能超过 120 KB')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise ValueError('文件内容不正确') from None
    if not raw or len(raw) > 120000:
        raise ValueError('Excel 文件为空或超过 120 KB')
    python = Path.home() / 'Library/Application Support/TzFilmDouyin/venv/bin/python'
    if not python.is_file():
        raise ValueError('本机缺少已安装的 TzFilm Excel 读取环境')
    try:
        result = subprocess.run([str(python), '-B', str(Path(__file__).with_name('account_import_worker.py'))],
                                input=raw, capture_output=True, timeout=20)
        parsed = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise ValueError('Excel 读取失败，请重新导出粉丝数据') from None
    if not parsed.get('ok'):
        raise ValueError(parsed.get('error') or 'Excel 读取失败')
    rows = validate(parsed['rows'])
    return raw, rows


def import_export(db, pid, body, preview=False):
    account = binding(db, pid)
    if not account or body.get('account_id') != account['account_id']:
        raise ValueError('请先核对并绑定抖音号')
    raw, rows = parse(body)
    digest = hashlib.sha256(raw).hexdigest()
    summary = dict(count=len(rows), start=rows[0]['day'], end=rows[-1]['day'],
                   fans=rows[-1]['fans'], net=sum(r['net'] for r in rows), account=account)
    if preview:
        return dict(ok=True, preview=summary)
    if body.get('confirmed_account') is not True:
        raise ValueError('导出表不含账号身份，请确认此文件来自当前绑定的抖音号')
    directory = radar.DATA / 'account-imports'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination = directory / (digest + '.xlsx')
    if not destination.exists():
        destination.write_bytes(raw)
        destination.chmod(0o600)
    stamp = workbench.stamp()
    with db:
        for r in rows:
            db.execute('''insert into studio_own_daily values(?,?,?,?,?,?,?,?,?,?)
                on conflict(profile_id,account_id,day) do update set fans=excluded.fans,
                net=excluded.net,gained=excluded.gained,lost=excluded.lost,returning_fans=excluded.returning_fans,
                source_hash=excluded.source_hash,imported_at=excluded.imported_at''',
                (pid, account['account_id'], r['day'], r['fans'], r['net'], r['gained'], r['lost'], r['returning'], digest, stamp))
    return dict(ok=True, imported=summary, metrics=metrics(db,pid))


def metrics(db, pid):
    account = binding(db,pid)
    if not account:
        return None
    rows = {r['day']:dict(r) for r in db.execute('select * from studio_own_daily where profile_id=? and account_id=? order by day',
                                              (pid,account['account_id']))}
    last = next(reversed(rows.values()), None) if rows else None
    today = rows.get(radar.today())
    days = [(date.fromisoformat(last['day']) - timedelta(days=i)).isoformat() for i in range(7)] if last else []
    complete = bool(days and all(d in rows for d in days))
    return dict(account=account, fans=last['fans'] if last else None, today=today['net'] if today else None,
                week=sum(rows[d]['net'] for d in days) if complete else None,
                week_start=days[-1] if complete else '', week_end=days[0] if complete else '',
                as_of=last['day'] if last else '', fetched_at=last['imported_at'] if last else '',
                source='抖音创作者中心 · 粉丝数据 Excel', ok=bool(last), today_ready=bool(today),
                count=len(rows), reason='今日数据尚未发布或尚未导入，保留为空。' if not today else '今日数据来自已导入的官方日报。')
