"""Evidence-backed home feed. Reading or rebuilding never performs network/model calls."""
import math
import time
import unicodedata

import latest
import radar
import workbench


def setup(db, pid):
    saved = radar.setting(db, 'recommendation_setup:' + pid) or {}
    p = workbench.profile(db, pid)
    matches = saved.get('profile') == {k: p.get(k) for k in ('field', 'audience', 'keywords')}
    track = (radar.setting(db, 'own_account:' + pid) or {}).get('track', '')
    return dict(saved, ready=bool(saved.get('confirmed_at') and matches), suggested_field=track)


def configure(db, pid, body, videos):
    field = workbench.text(body.get('field'), '内容赛道', 500, True)
    audience = workbench.text(body.get('audience'), '目标观众', 500, True)
    words = workbench.strings(body.get('keywords'), '关键词', 20, 60)
    if not words:
        raise ValueError('请填写至少一个关键词')
    ids = body.get('source_ids')
    if not isinstance(ids, list) or any(type(x) is not str for x in ids):
        raise ValueError('请选择参考作品')
    if not set(ids) <= {v['id'] for v in videos}:
        raise ValueError('参考作品不属于当前创作方向，请刷新后重选')
    p = workbench.save_profile(db, dict(id=pid, field=field, audience=audience, keywords=words))
    import focus
    for vid in dict.fromkeys(ids):
        focus.save_relevance(db,pid,vid,'related','在推荐设置中确认用于当前方向的参考作品','manual')
    saved = dict(profile={k: p[k] for k in ('field', 'audience', 'keywords')},
                 source_ids=list(dict.fromkeys(ids)), confirmed_at=workbench.stamp())
    radar.put(db, 'recommendation_setup:' + pid, saved)
    return setup(db, pid)


def title_key(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', str(value or '')).casefold() if c.isalnum())


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def comment_number(value):
    return value if type(value) is int and 0 <= value <= 9007199254740991 else None


def comment_insights(video, limit=5):
    """Two separate observed signals. Never infer interest or whole-section rank."""
    comments = {}
    for raw in video.get('comments') or []:
        if not isinstance(raw, dict):
            continue
        cid, text = raw.get('id'), raw.get('text')
        if cid is None or not isinstance(text, str) or not text.strip() or str(cid) in comments:
            continue
        comments[str(cid)] = dict(id=str(cid), text=text, likes=comment_number(raw.get('likes')),
                                  replies=comment_number(raw.get('replies')))
    ranked = sorted(comments.values(), key=lambda c: (c['likes'] or 0, c['replies'] or 0), reverse=True)
    top = [c for c in ranked if c['likes'] is not None and c['likes'] > 0][:limit]
    report = video.get('car_comments') or {}
    repeated = []
    if report.get('status') == 'done':
        for index, group in enumerate(report.get('topics') or []):
            selected = [comments[cid] for cid in dict.fromkeys(map(str, group.get('comment_ids') or [])) if cid in comments]
            if len(selected) < 2:
                continue
            repeated.append(dict(question=group['question'], topic_index=index, count=len(selected),
                likes=sum(c['likes'] or 0 for c in selected), likes_complete=all(c['likes'] is not None for c in selected)))
    repeated.sort(key=lambda g: (g['count'], g['likes']), reverse=True)
    return dict(sample_count=len(comments), platform_count=number(video.get('cmt')),
        updated_at=(video.get('evidence') or {}).get('comments_at') or '',
        top_comments=top, repeated_questions=repeated,
        missing_likes=sum(c['likes'] is None for c in comments.values()))


def select(candidates, videos, done, now=None, limit=10):
    """Prefer observed comment demand, then recent transcript ideas; never infer viral rates."""
    now = time.time() if now is None else now
    by_video = {v['id']: v for v in videos}
    done_ids = {d.get('source_id') for d in done if d.get('source_id')}
    done_titles = {title_key(d.get('title')) for d in done}
    result = []
    for raw in candidates:
        v = by_video.get(raw.get('video_id'))
        title = str(raw.get('title') or '').strip()
        if not v or not title_key(title) or raw.get('id') in done_ids or title_key(title) in done_titles:
            continue
        epoch = latest.parse_epoch(v.get('published_at') or v.get('pub'))
        if epoch is None or not math.isfinite(epoch) or not 0 <= now - epoch <= 30 * 86400:
            continue
        count, sample = raw.get('comment_count', 0), v.get('sample_count', 0)
        if raw.get('source') == '评论选题' and (
            type(count) is not int or type(sample) is not int or not 1 <= count <= sample
        ):
            continue
        actual = {str(c.get('id')): c for c in v.get('comments', []) if c.get('id') is not None}
        quotes = []
        for quote in raw.get('quotes', []):
            saved = actual.get(str(quote.get('id')))
            if saved and saved.get('text') == quote.get('text') and saved.get('text'):
                quotes.append(dict(id=str(saved['id']), text=saved['text'], likes=comment_number(saved.get('likes'))))
        insight = v.get('comment_insights') or comment_insights(v)
        top_ids = {c['id'] for c in insight['top_comments']}
        high_liked = any(q['id'] in top_ids for q in quotes)
        if raw.get('source') == '评论选题' and count < 2 and not high_liked:
            continue
        ev = v.get('evidence') or {}
        result.append(dict(raw, title=title, one=title, today_evidence=True,
            source_title=v.get('title') or '', source_date=v.get('date') or '',
            source_updated_at=ev.get('comments_at') if raw.get('source') == '评论选题' else ev.get('report_at'),
            source_note=v.get('source_note') or '', source_published_at=v.get('published_at') or v.get('pub'),
            play=number(v.get('play')), like=number(v.get('like')), verified_quotes=quotes[:2],
            comment_insights=insight, demand_signal='反复提问' if count >= 2 else '单条高赞线索',
            max_comment_likes=max((q['likes'] or 0 for q in quotes), default=0),
            _published_epoch=epoch))
    result.sort(key=lambda x: (x.get('source') == '评论选题', x.get('comment_count', 0), x.get('max_comment_likes', 0),
                               x['_published_epoch']), reverse=True)
    seen, unique = set(), []
    for item in result:
        key = title_key(item['title'])
        if key in seen:
            continue
        seen.add(key)
        item.pop('_published_epoch')
        unique.append(item)
    return unique[:limit]


def build(db, pid, candidates, videos, refresh=False):
    config = setup(db, pid)
    words = (config.get('profile') or {}).get('keywords') or []
    approved = [v for v in videos if v['id'] in config.get('source_ids', []) and
                any(w.casefold() in (v.get('title', '') + ' ' + ' '.join(
                    c.get('text', '') for c in v.get('comments', []))).casefold() for w in words)]
    done = [dict(r) for r in db.execute('select source_id,title from studio_done where profile_id=?', (pid,))]
    confirmed = latest.parse_epoch(config.get('confirmed_at'))
    by_video = {v['id']:v for v in approved}
    # Old personalized outlines must be regenerated after the direction is confirmed.
    current_candidates = [c for c in candidates if c.get('source') != '拆解延伸' or
        (confirmed is not None and (latest.parse_epoch((by_video.get(c.get('video_id'), {}).get('evidence') or {}).get('report_at')) or 0) >= confirmed)]
    items = select(current_candidates, approved, done) if config['ready'] else []
    settings_key = 'today_recommendations_refresh:' + pid
    if refresh:
        radar.put(db, settings_key, dict(at=workbench.stamp(), count=len(items)))
    state = radar.setting(db, settings_key) or {}
    source_ids = {x['video_id'] for x in items}
    pending = sum(not v.get('report') and not (v.get('car_comments') or {}).get('topics') for v in videos)
    issues = [dict(creator=r[0], message=r[1]) for r in db.execute('''
        select c.display_name,s.error from monitored_creators c
        join latest_creator_slots s on s.creator_id=c.id
        where c.profile_id=? and c.enabled=1 and s.error!='' order by c.id''', (pid,))]
    return dict(items=items, setup=config, date=radar.today(), count=len(items),
        source_count=len(source_ids), candidate_count=len(candidates),
        comment_count=sum(x.get('source') == '评论选题' for x in items),
        extension_count=sum(x.get('source') == '拆解延伸' for x in items),
        pending_video_count=pending, refreshed_at=state.get('at') or '', source_issues=issues,
        rule='仅筛选你确认的参考作品和关键词；近 30 天、保留反复提问与样本高赞线索、同题去重。',
        source_mode='已收录资料',
        message=(config['suggested_field'] + '赛道已记录，请继续确认目标观众、关键词和参考来源。' if config['suggested_field'] else '请先设置并确认内容赛道、目标观众和参考来源。旧资料不会自动成为你的推荐。') if not config['ready'] else
                '已按确认的来源和关键词筛选历史资料，尚未按新受众重新生成拍法。' if items else
                '已保存方向，暂无匹配资料。请补充相关参考作品，再在推荐设置中选择。')
