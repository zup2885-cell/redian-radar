(function () {
  'use strict';

  function getPersona() {
    return (window.App.S.all && window.App.S.all.persona) || {};
  }

  function renderProfileAside() {
    const { S, esc, fmtNum, fmtSigned, makeInitialAvatar } = window.App;
    const all = S.all || {};
    const home = S.home || {};
    const persona = getPersona();
    const m = all.monitor || {};
    const ownCache = S.ownAccount && S.ownAccount._profileId === all.profile_id ? S.ownAccount : null;
    const own = ownCache?.account || m.account || {};
    const ownMetrics = ownCache?.metrics || m || {};
    const name = persona['IP名称'] || all.ip?.name || '默认 IP';
    const oneLiner = persona['一句话定位'] || '点击右上切换或编辑 15 项完整人设';
    const isAuto = persona.is_auto_track !== false;

    const cf = all.creator_feed || {};
    const cfItems = Array.isArray(cf.items) ? cf.items : [];
    const selectedItem = S.selectedFeedKey
      ? cfItems.find((v) => String(v.id) === String(S.selectedFeedKey))
      : null;

    const goal = Math.max(1, Number(home.weekly_goal || 3));
    const published = Math.max(0, Number(home.weekly_published || 0));
    const today = home.today || '';
    const todayTodos = (home.notes || []).filter((n) => n.day === today);
    const pendingTodos = (home.notes || []).filter((n) => !n.done);

    const trackCells = Array.from({ length: goal }, (_, i) => `<span class="${i < published ? 'f' : ''}"></span>`).join('');
    const fansVal = own.followers ?? ownMetrics.fans;
    const weekDelta = ownMetrics.week;

    return `
      <div class="aside-panel">
        <div class="profile-card">
          <div class="profile-top">
            <img src="${makeInitialAvatar(name)}" alt="${esc(name)}">
            <div style="min-width:0;flex:1">
              <div class="row" style="gap:6px">
                <span class="profile-name">${esc(name)}</span>
                <span class="badge ${isAuto ? 'info' : 'purple'}">${isAuto ? '汽车' : '通用'}</span>
              </div>
              <div class="profile-sub">${esc(window.App.shortText(oneLiner, 36))}</div>
            </div>
            <button type="button" class="btn sm secondary" id="asideIpEditBtn">人设</button>
          </div>
          <div class="stats-3">
            <div class="stat-tile"><b class="num">${fmtNum(fansVal)}</b><small>我的粉丝</small></div>
            <div class="stat-tile"><b class="num">${fmtNum(own.recent_7d_posts)}</b><small>7天发片</small></div>
            <div class="stat-tile"><b class="num">${fmtSigned(weekDelta)}</b><small>7天净增</small></div>
          </div>
          <div class="row" style="justify-content:space-between;font-size:12px">
            <span class="muted">库内：${m.creator_count || 0} 号 · ${m.video_count || 0} 片 · ${fmtNum(m.comment_count)} 评</span>
            <button type="button" class="text-btn" id="asideOwnAccBtn">同步/导入数据</button>
          </div>
        </div>

        <div class="aside-scroll">
          ${selectedItem ? `<div class="card form" style="padding:12px;gap:8px">
            <div class="row" style="justify-content:space-between">
              <span class="badge info">选中作品速览</span>
              <button type="button" class="text-btn" id="clearSelectedFeedBtn">关闭</button>
            </div>
            <div style="font-weight:700;font-size:13.5px;line-height:1.4">${esc(selectedItem.title || '')}</div>
            <div class="muted">${esc(selectedItem.creator_name || '')} · 赞 ${fmtNum(selectedItem.likes)} · 评 ${fmtNum(selectedItem.comments)}</div>
            ${selectedItem.comment_insights?.intent_breakdown ? window.App.renderIntentBar(selectedItem.comment_insights.intent_breakdown) : ''}
            <div class="row" style="flex-wrap:wrap">
              <button type="button" class="btn sm" id="asideGoBreakdownBtn" data-vid="${esc(selectedItem.id)}">进视频拆解</button>
              <button type="button" class="btn sm secondary" id="asideCreateTopicBtn" data-title="${esc(selectedItem.title || '')}" data-vid="${esc(selectedItem.id)}">+ 建选题</button>
            </div>
          </div>` : ''}

          <div class="card form" style="padding:12px;gap:8px">
            <div class="row" style="justify-content:space-between">
              <b>本周发片目标 (${published} / ${goal})</b>
              <button type="button" class="text-btn" id="asideGoalBtn">调整</button>
            </div>
            <div class="week-track" title="本周已发布 ${published} / ${goal} 条">${trackCells}</div>
          </div>

          <div class="card form" style="padding:12px;gap:8px">
            <div class="row" style="justify-content:space-between">
              <b>今日待办 (${todayTodos.length}) / 未完成 (${pendingTodos.length})</b>
              <button type="button" class="text-btn" id="asideAddTodoBtn">+ 新建</button>
            </div>
            ${(todayTodos.length ? todayTodos : pendingTodos.slice(0, 5)).length
              ? (todayTodos.length ? todayTodos : pendingTodos.slice(0, 5))
                  .map(
                    (n) => `<div class="todo-row ${n.done ? 'done' : ''}">
                      <button type="button" class="todo-toggle" data-todo-toggle="${esc(n.id)}">
                        <span class="cb ${n.done ? 'on' : ''}"></span>
                        <span class="todo-txt">${esc(n.text)}${n.publish_time ? ` <small class="muted">(${esc(n.publish_time)})</small>` : ''}</span>
                      </button>
                      <button type="button" class="text-btn" data-todo-edit="${esc(n.id)}">改</button>
                    </div>`
                  )
                  .join('')
              : '<div class="muted">今日暂无待办，点击「+ 新建」安排拍摄与发布提醒。</div>'}
          </div>
        </div>
      </div>
    `;
  }

  function renderCreatorFeed() {
    const { S, esc, fmtNum, fmtDur, shortDate } = window.App;
    const all = S.all || {};
    const cf = all.creator_feed || {};
    const profileId = all.profile_id || 'legacy';
    const creators = Array.isArray(cf.creators) ? cf.creators : [];
    const videos = Array.isArray(cf.items) ? cf.items : [];
    const allUnread = cf.unread_videos != null ? cf.unread_videos : videos.filter((v) => !v.viewed).length;

    const visibleVideos = videos.filter((v) => {
      if (S.selectedCreatorId && String(v.creator_id || '') !== String(S.selectedCreatorId)) return false;
      if (S.onlyUnread && v.viewed) return false;
      return true;
    });

    const barHtml = `
      <div class="cf-creators-bar">
        <div class="cf-bar-top">
          <div class="cf-bar-status">共追踪 <b>${creators.length}</b> 个对标博主 · <b>${videos.length}</b> 条作品 · 未看 <b>${allUnread}</b> 条</div>
          <div class="cf-bar-actions">
            <label class="vb-check" style="font-size:12.5px"><input type="checkbox" id="cfOnlyUnreadChk" ${S.onlyUnread ? 'checked' : ''}> 仅看未看</label>
            <button type="button" class="btn sm secondary" id="cfMarkAllViewedBtn" ${allUnread === 0 ? 'disabled' : ''}>将当前筛选标为已看</button>
          </div>
        </div>
        <div class="cf-creator-list">
          <button type="button" class="cf-creator-pill ${!S.selectedCreatorId ? 'active' : ''}" data-cf-creator="">
            <span class="cf-avatar cf-avatar-all">全</span>
            <span class="cf-creator-info">
              <span class="cf-creator-name">全部博主</span>
              <span class="cf-creator-sub">${videos.length} 作品</span>
            </span>
            <span class="${allUnread ? 'cf-unread-pill' : 'cf-read-pill'}">${allUnread}</span>
          </button>
          ${creators
            .map((c) => {
              const active = String(S.selectedCreatorId) === String(c.id);
              const unread = Number(c.unread_count ?? 0);
              const total = Number(c.video_count ?? 0);
              const paused = !c.enabled;
              const avatarUrl = `/api/workbench/creator-avatar?profile=${encodeURIComponent(profileId)}&id=${encodeURIComponent(c.id)}`;
              return `<button type="button" class="cf-creator-pill ${active ? 'active' : ''} ${paused ? 'paused' : ''}" data-cf-creator="${esc(c.id)}">
                <span class="cf-avatar">
                  <img src="${avatarUrl}" alt="" onerror="this.hidden=true;this.nextElementSibling.hidden=false"><span hidden>${esc(String(c.name || '?').slice(0, 1))}</span>
                </span>
                <span class="cf-creator-info">
                  <span class="cf-creator-name">${esc(c.name || c.id)}</span>
                  <span class="cf-creator-sub">${total} 条${paused ? ' · 已暂停' : ''}</span>
                </span>
                <span class="${unread ? 'cf-unread-pill' : 'cf-read-pill'}">${unread}</span>
              </button>`;
            })
            .join('')}
        </div>
      </div>
    `;

    const gridHtml = visibleVideos.length
      ? `<div class="cf-feed-grid">
          ${visibleVideos
            .map((v) => {
              const vid = String(v.id || '');
              const selected = S.selectedFeedKey === vid;
              const coverUrl = v.cover_url || `/api/workbench/video-cover?profile=${encodeURIComponent(profileId)}&id=${encodeURIComponent(vid)}`;
              const initial = esc(String(v.creator_name || '视').slice(0, 1));
              return `<div class="cf-video-card ${v.viewed ? '' : 'unread'} ${selected ? 'selected' : ''}" data-cf-card="${esc(vid)}" tabindex="0" role="button">
                <div class="cf-cover-wrap">
                  <img class="cf-cover-img" src="${coverUrl}" alt="" loading="lazy" onerror="this.hidden=true;this.nextElementSibling.hidden=false">
                  <span class="cf-cover-fallback" hidden>${initial}</span>
                  ${!v.viewed ? '<span class="cf-cover-unread">未看</span>' : ''}
                </div>
                <div class="cf-video-body">
                  <div class="cf-video-top">
                    <span class="cf-video-creator">${esc(v.creator_name || '未知博主')}</span>
                    <span>${esc(v.date || shortDate(v.published_at || ''))}</span>
                  </div>
                  <div class="cf-video-title">${esc(v.title || '未命名作品')}</div>
                  <div class="cf-video-meta">
                    <span class="badge">赞 ${fmtNum(v.likes)}</span>
                    <span class="badge">评 ${fmtNum(v.comments)}</span>
                    ${v.duration ? `<span class="badge">${fmtDur(v.duration)}</span>` : ''}
                    ${v.has_report ? '<span class="badge ok">已拆解</span>' : ''}
                    <span class="cf-view-state">${v.viewed ? '已看' : '未看'}</span>
                  </div>
                  <div class="row" style="gap:6px;margin-top:4px">
                    <button type="button" class="btn sm secondary" data-cf-view="${esc(vid)}" data-next="${v.viewed ? '0' : '1'}">${v.viewed ? '标未看' : '标已看'}</button>
                    <button type="button" class="btn sm" data-cf-break="${esc(vid)}">拆解</button>
                    <button type="button" class="btn sm secondary" data-cf-topic="${esc(vid)}" data-title="${esc(v.title || '')}">+ 选题</button>
                  </div>
                </div>
              </div>`;
            })
            .join('')}
        </div>`
      : `<div class="empty-box">
          <h3>当前筛选下暂无作品</h3>
          <p>可以切换上方的博主筛选，或去「对标账号」标签页添加更多博主并运行抓取。</p>
        </div>`;

    return barHtml + gridHtml;
  }

  function openRecSetupModal() {
    const { esc, fmtNum } = window.App;
    const rf = window.App.S.all?.recommendation_feed || {};
    const setup = rf.setup || {};
    const profile = setup.profile || {};
    const persona = getPersona();
    const libVideos = Array.isArray(window.App.S.all?.library) ? window.App.S.all.library : [];
    const selectedSources = new Set((setup.source_ids || []).map(String));
    const defaultSelectAll = selectedSources.size === 0;

    const kwList = Array.isArray(profile.keywords)
      ? profile.keywords.join(', ')
      : (persona['雷达关键词'] || '');

    window.App.openModal(`
      <h2>调整智能推荐方向与参考作品范围</h2>
      <form id="recSetupForm" class="form">
        <label class="stack">赛道领域 / 定位焦点 *
          <input class="inp" name="field" required value="${esc(profile.field || persona['一句话定位'] || '')}" placeholder="例如：AI 效率工具与工作流教程">
        </label>
        <label class="stack">目标观众特征 *
          <input class="inp" name="audience" required value="${esc(profile.audience || persona['目标受众'] || '')}" placeholder="例如：需要降本增效的职场人与独立创作者">
        </label>
        <label class="stack">优先筛选关键词（逗号分隔）*
          <input class="inp" name="keywords" required value="${esc(kwList)}" placeholder="例如：AI工具, 自动化, 提示词, 效率">
        </label>
        <div class="stack">
          <div class="row" style="justify-content:space-between">
            <span>确认参考视频范围（共 ${libVideos.length} 条入库作品）</span>
            <span class="row" style="gap:6px">
              <button type="button" class="text-btn" id="recPickAllBtn">全选</button>
              <button type="button" class="text-btn" id="recPickNoneBtn">清空</button>
            </span>
          </div>
          <div class="modal-scroll" style="max-height:200px">
            ${libVideos.length ? libVideos.slice(0, 50).map((v) => `<label class="done-item" style="justify-content:flex-start;cursor:pointer">
              <input type="checkbox" name="src_ids" value="${esc(v.id)}" ${defaultSelectAll || selectedSources.has(String(v.id)) ? 'checked' : ''}>
              <div style="min-width:0;flex:1">
                <div>${esc(window.App.shortText(v.title || v.desc || v.id, 44))}</div>
                <div class="muted">${esc(v.author || '')} · 赞 ${fmtNum(v.like)} · 评样本 ${v.sample_count || 0}</div>
              </div>
            </label>`).join('') : '<div class="muted">暂无对标作品，先去「对标账号」采集作品即可在这里选择。</div>'}
          </div>
        </div>
        <div class="actions">
          <button type="button" class="btn secondary" id="cancelRecSetupBtn">取消</button>
          <button type="submit" class="btn">保存方向并重算</button>
        </div>
      </form>
    `, true);

    document.getElementById('cancelRecSetupBtn')?.addEventListener('click', window.App.closeModal);
    document.getElementById('recPickAllBtn')?.addEventListener('click', () => {
      document.querySelectorAll('#recSetupForm input[name="src_ids"]').forEach((c) => { c.checked = true; });
    });
    document.getElementById('recPickNoneBtn')?.addEventListener('click', () => {
      document.querySelectorAll('#recSetupForm input[name="src_ids"]').forEach((c) => { c.checked = false; });
    });
    document.getElementById('recSetupForm')?.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      const sourceIds = fd.getAll('src_ids').map(String);
      const keywords = String(fd.get('keywords') || '').split(/[,，、\n]+/).map((s) => s.trim()).filter(Boolean);
      try {
        await window.App.api('/api/studio/recommendations/setup', 'POST', {
          field: String(fd.get('field') || '').trim(),
          audience: String(fd.get('audience') || '').trim(),
          keywords,
          source_ids: sourceIds,
        });
        window.App.closeModal();
        await window.App.loadAll();
        window.App.toast('推荐方向与来源范围已保存');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });
  }

  function renderRecommendationFeed() {
    const { S, esc, fmtNum } = window.App;
    const all = S.all || {};
    const rf = all.recommendation_feed || {};
    const items = Array.isArray(rf.items) ? rf.items : [];

    const barHtml = `
      <div class="banner" style="margin-bottom:12px">
        <div style="min-width:0;flex:1">
          <div><b>${rf.regenerated ? '已按当前 15 项人设重生成开场与拍法' : '线索与人设匹配筛选'}</b> ${rf.regenerated_at ? `<span class="muted">(${esc(String(rf.regenerated_at).slice(0, 16))})</span>` : ''}</div>
          <div class="muted">${esc(rf.message || '基于本地已采视频、评论痛点与赛道热点综合筛选。')}</div>
        </div>
        <div class="row" style="flex-wrap:wrap">
          <button type="button" class="btn sm secondary" id="recSetupBtn">调整方向</button>
          <button type="button" class="btn sm secondary" id="recRefreshBtn">刷新筛选</button>
          <button type="button" class="btn sm" id="recRegenBtn">按当前人设重生成拍法</button>
        </div>
      </div>
    `;

    const gridHtml = items.length
      ? `<div class="topic-grid">
          ${items
            .map((t) => `<div class="topic-card">
              <div class="row" style="justify-content:space-between;flex-wrap:wrap">
                <div class="row" style="gap:5px;flex-wrap:wrap">
                  <span class="badge ${t.fav ? 'ok' : 'info'}">${esc(t.source || '推荐选题')}</span>
                  ${t.demand_signal ? `<span class="badge">${esc(t.demand_signal)}</span>` : ''}
                  ${t.author ? `<span class="badge">${esc(t.author)}</span>` : ''}
                </div>
                ${t.like != null ? `<span class="muted">原片赞 ${fmtNum(t.like)}</span>` : ''}
              </div>
              <div class="topic-card-title">${esc(t.title || '未命名选题')}</div>
              ${t.opening ? `<div class="quote-box"><b>建议开场：</b>${esc(t.opening)}</div>` : ''}
              ${t.angle || t.why ? `<div class="topic-card-sub">${esc(t.angle || t.why)}</div>` : ''}
              <div class="row" style="margin-top:auto;padding-top:4px;flex-wrap:wrap">
                <a class="btn sm secondary" href="#eagle/detail?id=${encodeURIComponent(t.id)}">查看详情</a>
                <button type="button" class="btn sm ${t.fav ? 'saved' : ''}" data-rec-fav="${esc(t.id)}" data-fav="${t.fav ? '0' : '1'}">${t.fav ? '已在选题库' : '+ 收入选题库'}</button>
                <button type="button" class="btn sm secondary" data-rec-done="${esc(t.id)}">做过了</button>
              </div>
            </div>`)
            .join('')}
        </div>`
      : `<div class="empty-box">
          <h3>当前人设与关键词下暂无匹配的推荐选题</h3>
          <p>请点击右上「调整方向」确认领域、关键词与参考作品，然后点「按当前人设重生成拍法」。</p>
          <button type="button" class="btn sm" id="emptyRecSetupBtn">配置推荐方向</button>
        </div>`;

    return barHtml + gridHtml;
  }

  function renderLibrary() {
    const { S, STAGE_MAP, stageLabel, esc, fmtNum } = window.App;
    const pool = Array.isArray(S.all?.pool) ? S.all.pool : [];
    const q = String(S.libQuery || '').trim().toLowerCase();
    const filtered = pool.filter((t) => {
      const stage = t.stage || 'draft';
      if (S.libStage !== 'all' && stage !== S.libStage) return false;
      const docTitle = t.document?.title || t.title || '';
      const docAngle = t.document?.angle || t.angle || '';
      if (q && !`${docTitle} ${docAngle} ${t.opening || ''}`.toLowerCase().includes(q)) return false;
      return true;
    });

    const filterBar = `
      <div class="row" style="margin-bottom:12px;flex-wrap:wrap">
        <button type="button" class="chip ${S.libStage === 'all' ? 'on' : ''}" data-lib-stage="all">全部 (${pool.length})</button>
        ${Object.entries(STAGE_MAP).map(([stKey, stName]) => {
          const cnt = pool.filter((x) => (x.stage || 'draft') === stKey).length;
          return `<button type="button" class="chip ${S.libStage === stKey ? 'on' : ''}" data-lib-stage="${stKey}">${stName} (${cnt})</button>`;
        }).join('')}
        <span class="sp"></span>
        <input class="inp" id="libSearchInp" value="${esc(S.libQuery)}" placeholder="搜索选题标题或脚本文案…" style="width:220px">
      </div>
    `;

    const grid = filtered.length
      ? `<div class="topic-grid">
          ${filtered
            .map((t) => {
              const stage = t.stage || 'draft';
              const badgeCls = stage === 'published' || stage === 'reviewed' ? 'ok' : (stage === 'ready' || stage === 'producing' ? 'warn' : 'info');
              const refLikes = t.videos?.[0]?.like;
              return `<div class="topic-card">
                <div class="row" style="justify-content:space-between">
                  <span class="badge ${badgeCls}">${esc(stageLabel(stage))}</span>
                  ${refLikes != null ? `<span class="muted">源赞 ${fmtNum(refLikes)}</span>` : `<span class="muted">${esc(t.date || '')}</span>`}
                </div>
                <div class="topic-card-title">${esc(t.title || '')}</div>
                ${t.opening ? `<div class="quote-box">开场：${esc(window.App.shortText(t.opening, 56))}</div>` : ''}
                ${t.angle || t.document?.angle ? `<div class="topic-card-sub">${esc(window.App.shortText(t.angle || t.document?.angle, 88))}</div>` : ''}
                ${t.published_url ? `<div class="muted"><a href="${esc(t.published_url)}" target="_blank" rel="noopener">成片链接 ↗</a></div>` : ''}
                <div class="row" style="margin-top:auto;padding-top:4px;flex-wrap:wrap">
                  <button type="button" class="btn sm" data-lib-edit="${esc(t.id)}">进度与脚本</button>
                  <a class="btn sm secondary" href="#eagle/detail?id=${encodeURIComponent(t.id)}">依据</a>
                  <button type="button" class="btn sm secondary" data-lib-unfav="${esc(t.id)}">搁置</button>
                </div>
              </div>`;
            })
            .join('')}
        </div>`
      : `<div class="empty-box"><h3>选题库中暂无符合条件的项目</h3><p>点击右上角「+ 新建选题」，或在「对标动态」「视频拆解」中选择灵感加入选题库。</p></div>`;

    return filterBar + grid;
  }

  function renderRemindCalendar() {
    const { S, esc } = window.App;
    const home = S.home || {};
    const todayStr = home.today || new Date().toISOString().slice(0, 10);
    const notes = Array.isArray(home.notes) ? home.notes : [];
    const chosenDay = S.selectedDay || todayStr;

    const baseDate = new Date(`${todayStr}T00:00:00`);
    const weekday = (baseDate.getDay() + 6) % 7;
    const startDate = new Date(baseDate);
    startDate.setDate(baseDate.getDate() - weekday);

    const days = [];
    for (let i = 0; i < 14; i += 1) {
      const d = new Date(startDate);
      d.setDate(startDate.getDate() + i);
      const y = d.getFullYear();
      const m = String(d.getMonth() + 1).padStart(2, '0');
      const dd = String(d.getDate()).padStart(2, '0');
      days.push({ iso: `${y}-${m}-${dd}`, label: `${m}/${dd}` });
    }

    const dayNotes = notes.filter((n) => n.day === chosenDay);

    return `
      <div class="cal-box" style="margin-bottom:12px">
        <div class="row" style="justify-content:space-between">
          <div><b>双周拍摄与发布日历</b> <span class="muted">（今日：${esc(todayStr)} · 到点触发 macOS 本地通知）</span></div>
          <button type="button" class="btn sm" id="calAddForDayBtn">+ 在 ${esc(chosenDay)} 新建待办</button>
        </div>
        <div class="cal-grid">
          ${['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((w) => `<div class="cal-wk">${w}</div>`).join('')}
          ${days
            .map((d) => {
              const items = notes.filter((n) => n.day === d.iso);
              return `<button type="button" class="cal-cell ${d.iso === todayStr ? 'td' : ''} ${d.iso === chosenDay ? 'chosen' : ''}" data-cal-day="${d.iso}">
                <div class="cal-day"><span>${esc(d.label)}</span>${items.length ? `<span class="badge">${items.length}</span>` : ''}</div>
                ${items.slice(0, 3).map((n) => `<div class="cal-note" style="background:${esc(n.color || '#F3A2B6')}">${n.done ? '✓ ' : ''}${esc(n.text)}</div>`).join('')}
              </button>`;
            })
            .join('')}
        </div>
      </div>

      <div class="card form">
        <div class="row" style="justify-content:space-between">
          <b>${esc(chosenDay)} 的全部安排 (${dayNotes.length})</b>
          <span class="muted">勾选完成 · 点击修改或删除</span>
        </div>
        ${dayNotes.length
          ? dayNotes
              .map(
                (n) => `<div class="todo-row ${n.done ? 'done' : ''}">
                  <button type="button" class="todo-toggle" data-todo-toggle="${esc(n.id)}">
                    <span class="cb ${n.done ? 'on' : ''}"></span>
                    <span class="todo-txt">${esc(n.text)}${n.publish_time ? ` <small class="muted">(${esc(n.publish_time)} 提醒)</small>` : ''}</span>
                  </button>
                  <button type="button" class="btn sm secondary" data-todo-edit="${esc(n.id)}">编辑</button>
                  <button type="button" class="btn sm danger" data-todo-del="${esc(n.id)}">删除</button>
                </div>`
              )
              .join('')
          : `<div class="empty-box"><p>${esc(chosenDay)} 暂无排期或待办。</p><button type="button" class="btn sm" id="emptyDayAddBtn">+ 添加这天的待办</button></div>`}
      </div>
    `;
  }

  function renderDetailView() {
    const { S, esc, fmtNum, stageLabel } = window.App;
    const t = window.App.findTopic(S.detailId);
    if (!t) {
      return `<div class="empty-box"><h3>未找到该选题详情</h3><a href="#eagle/rec" class="btn sm">返回对标动态</a></div>`;
    }
    const doc = (t.document && typeof t.document === 'object') ? t.document : {};
    const outline = Array.isArray(doc.outline) ? doc.outline : (Array.isArray(t.outline) ? t.outline : []);
    const quotes = Array.isArray(t.verified_quotes) ? t.verified_quotes : (Array.isArray(t.quotes) ? t.quotes : []);
    const refVideo = Array.isArray(t.videos) ? t.videos[0] : null;
    const likes = t.like ?? refVideo?.like;

    return `
      <div class="card form" style="gap:12px">
        <div class="row" style="justify-content:space-between;flex-wrap:wrap">
          <div class="row">
            <a href="#eagle/rec" class="btn sm secondary">← 返回动态</a>
            <span class="badge info">${esc(t.stage ? stageLabel(t.stage) : (t.source || '推荐选题'))}</span>
            ${t.author || refVideo?.author ? `<span class="badge">${esc(t.author || refVideo?.author)}</span>` : ''}
          </div>
          <div class="row">
            ${t.saved_id || t.fav
              ? `<button type="button" class="btn sm" data-lib-edit="${esc(t.saved_id || t.id)}">编辑进度与脚本</button>`
              : `<button type="button" class="btn sm" data-rec-fav="${esc(t.id)}" data-fav="1">+ 加入选题库</button>`}
          </div>
        </div>
        <h2 style="margin:0;font-size:19px">${esc(t.title || '')}</h2>
        ${likes != null ? `<div class="muted">参考原视频点赞 ${fmtNum(likes)}${t.sample_count ? ` · 评论样本 ${t.sample_count} 条` : ''}</div>` : ''}
        ${t.opening || doc.opening ? `<div class="quote-box"><b>推荐开场：</b>${esc(t.opening || doc.opening)}</div>` : ''}
        ${t.angle || doc.angle || t.why ? `<div><b>拍摄角度与依据：</b><p style="margin:4px 0 0;line-height:1.65;white-space:pre-line">${esc(t.angle || doc.angle || t.why)}</p></div>` : ''}
        ${outline.length ? `<div><b>分段提纲：</b><ol style="margin:6px 0 0;padding-left:20px">${outline.map((s) => `<li>${esc(s)}</li>`).join('')}</ol></div>` : ''}
        ${t.comment_insights?.intent_breakdown ? `<div><b>评论区情绪与提问分布：</b><div style="margin-top:6px">${window.App.renderIntentBar(t.comment_insights.intent_breakdown)}</div></div>` : ''}
        ${quotes.length ? `<div><b>核心观众原话 (${quotes.length})：</b>
          <div class="vb-comment-list" style="margin-top:6px">${quotes.slice(0, 6).map((c) => `<div class="vb-comment"><div class="vb-comment-text">${esc(c.text || '')}</div>${c.likes != null ? `<div class="vb-comment-foot"><span>实采观众留言</span><span>赞 ${fmtNum(c.likes)}</span></div>` : ''}</div>`).join('')}</div>
        </div>` : ''}
      </div>
    `;
  }

  function render(mainHost, asideHost, sub = 'rec') {
    const { S, esc } = window.App;
    const persona = getPersona();
    const activeTab = sub === 'detail' ? 'lib' : sub;

    let bodyHtml = '';
    if (sub === 'rec') {
      const subBar = `
        <div class="row" style="margin-bottom:10px;justify-content:space-between;flex-wrap:wrap">
          <div class="row">
            <button type="button" class="chip ${S.feedTab === 'creator' ? 'on' : ''}" data-feed-tab="creator">博主最新作品流</button>
            <button type="button" class="chip ${S.feedTab === 'rec' ? 'on' : ''}" data-feed-tab="rec">智能推荐选题与拍法</button>
          </div>
          <span class="muted">${S.feedTab === 'creator' ? '按发布时间展示追踪博主的真实公开作品' : '结合你的 15 项人设筛选最适合翻拍的切口'}</span>
        </div>
      `;
      bodyHtml = subBar + (S.feedTab === 'creator' ? renderCreatorFeed() : renderRecommendationFeed());
    } else if (sub === 'lib') {
      bodyHtml = renderLibrary();
    } else if (sub === 'remind') {
      bodyHtml = renderRemindCalendar();
    } else if (sub === 'detail') {
      bodyHtml = renderDetailView();
    }

    if (mainHost) {
      mainHost.innerHTML = `
        <header class="page-head">
          <div class="page-title-wrap">
            <h1 class="page-title">对标分析工作台</h1>
            <span class="page-sub">当前 IP：${esc(persona['IP名称'] || '默认 IP')} · ${persona.is_auto_track === false ? '通用赛道' : '汽车赛道'}</span>
          </div>
          <div class="page-actions">
            <button type="button" class="btn secondary sm" id="homeDoneBtn">已做清单</button>
            <button type="button" class="btn secondary sm" id="homeSettingsBtn">抓取与 Qovia</button>
            <button type="button" class="btn sm" id="homeNewTopicBtn">+ 新建选题</button>
          </div>
        </header>
        ${window.App.renderEagleTabs(activeTab)}
        <div class="content-scroll">${bodyHtml}</div>
      `;
      bindMainEvents(mainHost);
    }

    if (asideHost) {
      asideHost.innerHTML = renderProfileAside();
      bindAsideEvents(asideHost);
    }
  }

  function bindMainEvents(host) {
    const { S, api, loadAll, toast, pollGrab } = window.App;

    host.querySelector('#homeDoneBtn')?.addEventListener('click', () => window.App.openDoneTopicsModal());
    host.querySelector('#homeSettingsBtn')?.addEventListener('click', () => window.App.openLiveSettingsModal());
    host.querySelector('#homeNewTopicBtn')?.addEventListener('click', () => window.App.openCreateTopicModal());

    host.querySelectorAll('[data-feed-tab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        S.feedTab = btn.dataset.feedTab;
        window.App.renderCurrentRoute();
      });
    });

    host.querySelector('#cfOnlyUnreadChk')?.addEventListener('change', (ev) => {
      S.onlyUnread = Boolean(ev.target.checked);
      window.App.renderCurrentRoute();
    });
    host.querySelector('#cfMarkAllViewedBtn')?.addEventListener('click', async () => {
      try {
        await api('/api/studio/creator-feed/view-all', 'POST', { creator_id: S.selectedCreatorId || '' });
        await loadAll();
        toast('已全部标为已看');
      } catch (err) {
        toast(err.message, 'err');
      }
    });
    host.querySelectorAll('[data-cf-creator]').forEach((btn) => {
      btn.addEventListener('click', () => {
        S.selectedCreatorId = btn.dataset.cfCreator || '';
        window.App.renderCurrentRoute();
      });
    });
    host.querySelectorAll('[data-cf-card]').forEach((card) => {
      card.addEventListener('click', (ev) => {
        if (ev.target.closest('button, a')) return;
        S.selectedFeedKey = card.dataset.cfCard;
        window.App.renderCurrentRoute();
      });
    });
    host.querySelectorAll('[data-cf-view]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api('/api/studio/creator-feed/view', 'POST', {
            video_id: btn.dataset.cfView,
            viewed: btn.dataset.next === '1',
          });
          await loadAll();
        } catch (err) {
          toast(err.message, 'err');
        }
      });
    });
    host.querySelectorAll('[data-cf-break]').forEach((btn) => {
      btn.addEventListener('click', () => {
        location.hash = `#hen/vid=${encodeURIComponent(btn.dataset.cfBreak)}`;
      });
    });
    host.querySelectorAll('[data-cf-topic]').forEach((btn) => {
      btn.addEventListener('click', () => {
        window.App.openCreateTopicModal({
          name: btn.dataset.title || '',
          ref_video_id: btn.dataset.cfTopic || '',
        });
      });
    });

    host.querySelector('#recSetupBtn')?.addEventListener('click', openRecSetupModal);
    host.querySelector('#emptyRecSetupBtn')?.addEventListener('click', openRecSetupModal);
    host.querySelector('#recRefreshBtn')?.addEventListener('click', async () => {
      try {
        await api('/api/studio/recommendations/refresh', 'POST', {});
        await loadAll();
        toast('智能推荐已刷新');
      } catch (err) {
        toast(err.message, 'err');
      }
    });
    host.querySelector('#recRegenBtn')?.addEventListener('click', async () => {
      try {
        const res = await api('/api/studio/recommendations/regenerate', 'POST', {});
        if (res.running) pollGrab('按当前人设重生成拍法');
        else {
          await loadAll();
          toast('已按当前人设重生成拍法');
        }
      } catch (err) {
        toast(err.message, 'err');
      }
    });
    host.querySelectorAll('[data-rec-fav]').forEach((btn) => {
      btn.addEventListener('click', () => window.App.favTopic(btn.dataset.recFav, btn.dataset.fav === '1'));
    });
    host.querySelectorAll('[data-rec-done]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api(`/api/studio/topics/${encodeURIComponent(btn.dataset.recDone)}/mark_done`, 'POST', {});
          await loadAll();
          toast('已标为做过并排除');
        } catch (err) {
          toast(err.message, 'err');
        }
      });
    });

    host.querySelectorAll('[data-lib-stage]').forEach((btn) => {
      btn.addEventListener('click', () => {
        S.libStage = btn.dataset.libStage;
        window.App.renderCurrentRoute();
      });
    });
    host.querySelector('#libSearchInp')?.addEventListener('input', (ev) => {
      S.libQuery = ev.target.value;
      window.App.renderCurrentRoute();
    });
    host.querySelectorAll('[data-lib-edit]').forEach((btn) => {
      btn.addEventListener('click', () => window.App.openEditTopicModal(btn.dataset.libEdit));
    });
    host.querySelectorAll('[data-lib-unfav]').forEach((btn) => {
      btn.addEventListener('click', () => window.App.favTopic(btn.dataset.libUnfav, false));
    });

    host.querySelectorAll('[data-cal-day]').forEach((btn) => {
      btn.addEventListener('click', () => {
        S.selectedDay = btn.dataset.calDay;
        window.App.renderCurrentRoute();
      });
    });
    host.querySelector('#calAddForDayBtn')?.addEventListener('click', () => window.App.openNoteModal(S.selectedDay));
    host.querySelector('#emptyDayAddBtn')?.addEventListener('click', () => window.App.openNoteModal(S.selectedDay));
    host.querySelectorAll('[data-todo-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => window.App.toggleTodo(btn.dataset.todoToggle));
    });
    host.querySelectorAll('[data-todo-edit]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const note = (S.home?.notes || []).find((x) => String(x.id) === String(btn.dataset.todoEdit));
        if (note) window.App.openNoteModal(note);
      });
    });
    host.querySelectorAll('[data-todo-del]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          S.home = await api('/api/studio/home', 'POST', { action: 'delete', id: btn.dataset.todoDel });
          await window.App.renderCurrentRoute();
          toast('已删除待办');
        } catch (err) {
          toast(err.message, 'err');
        }
      });
    });
  }

  function bindAsideEvents(host) {
    const { S } = window.App;
    host.querySelector('#asideIpEditBtn')?.addEventListener('click', () => window.App.openIpModal('list'));
    host.querySelector('#asideOwnAccBtn')?.addEventListener('click', () => window.App.openOwnAccountModal());
    host.querySelector('#asideGoalBtn')?.addEventListener('click', () => window.App.openGoalModal());
    host.querySelector('#asideAddTodoBtn')?.addEventListener('click', () => window.App.openNoteModal(S.home?.today || ''));
    host.querySelector('#clearSelectedFeedBtn')?.addEventListener('click', () => {
      S.selectedFeedKey = '';
      window.App.renderCurrentRoute();
    });
    host.querySelector('#asideGoBreakdownBtn')?.addEventListener('click', (ev) => {
      location.hash = `#hen/vid=${encodeURIComponent(ev.currentTarget.dataset.vid)}`;
    });
    host.querySelector('#asideCreateTopicBtn')?.addEventListener('click', (ev) => {
      window.App.openCreateTopicModal({
        name: ev.currentTarget.dataset.title || '',
        ref_video_id: ev.currentTarget.dataset.vid || '',
      });
    });
    host.querySelectorAll('[data-todo-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => window.App.toggleTodo(btn.dataset.todoToggle));
    });
    host.querySelectorAll('[data-todo-edit]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const note = (S.home?.notes || []).find((x) => String(x.id) === String(btn.dataset.todoEdit));
        if (note) window.App.openNoteModal(note);
      });
    });
  }

  window.HomeModule = { render };
})();
