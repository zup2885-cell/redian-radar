(function () {
  'use strict';

  const state = {
    mode: 'events',
    dirFilter: 'all',
    srcFilter: 'all',
    matchedOnly: false,
    sortBy: 'hot',
    selectedEventId: '',
    selectedVideoId: '',
    searchInput: '',
    searching: false,
    refreshing: false,
  };

  function getHotData() {
    return (window.App.S.all && window.App.S.all.track_hot) || {};
  }

  function getPersona() {
    return (window.App.S.all && window.App.S.all.persona) || {};
  }

  function firstDirection(ev) {
    const dirs = Array.isArray(ev.directions) ? ev.directions : [];
    return dirs[0] || { id: (ev.direction_ids || [])[0] || '', short: '行业动态', label: '行业动态' };
  }

  function renderSourcePills(sources) {
    if (!sources || !Array.isArray(sources) || !sources.length) return '';
    return `<div class="th-source-pills">${sources
      .map((s) => {
        const ok = s.ok !== false && !s.error && s.status !== 'failed';
        const label = s.label || s.name || s.id || '数据源';
        const cnt = s.count != null ? ` ${s.count}` : '';
        return `<span class="th-src-pill ${ok ? 'ok' : 'fail'}" title="${window.App.esc(s.error || label)}">${window.App.esc(label)}${cnt}${ok ? '' : '（失败）'}</span>`;
      })
      .join('')}</div>`;
  }

  function renderEventsView(data) {
    const { esc, fmtNum, shortDate } = window.App;
    const directions = Array.isArray(data.directions) ? data.directions : [];
    const allEvents = Array.isArray(data.events) ? data.events.slice() : [];
    const isAuto = data.is_auto_track !== false;

    const sourceNames = [];
    allEvents.forEach((ev) => {
      const s = ev.primary_source || (ev.source_names && ev.source_names[0]) || '';
      if (s && !sourceNames.includes(s)) sourceNames.push(s);
    });

    let items = allEvents.filter((ev) => {
      const evDirs = Array.isArray(ev.direction_ids) ? ev.direction_ids : [];
      if (state.dirFilter !== 'all' && !evDirs.includes(state.dirFilter)) return false;
      const srcLabel = ev.primary_source || (ev.source_names && ev.source_names[0]) || '';
      if (state.srcFilter !== 'all' && srcLabel !== state.srcFilter) return false;
      if (state.matchedOnly && ev.track_match === false) return false;
      return true;
    });

    if (state.sortBy === 'latest') {
      items.sort((a, b) => String(b.published_at || b.first_seen_at || '').localeCompare(String(a.published_at || a.first_seen_at || '')));
    } else {
      items.sort((a, b) => {
        const aScore = (a.hot_rank != null ? (1000 - a.hot_rank) : 0) + Number(a.source_count || 1) * 50 + (a.hot_value ? 10 : 0);
        const bScore = (b.hot_rank != null ? (1000 - b.hot_rank) : 0) + Number(b.source_count || 1) * 50 + (b.hot_value ? 10 : 0);
        return bScore - aScore;
      });
    }

    if (!items.some((x) => String(x.id) === String(state.selectedEventId))) {
      state.selectedEventId = items[0] ? String(items[0].id) : '';
    }
    const current = items.find((x) => String(x.id) === String(state.selectedEventId)) || null;

    const filterHtml = `<div class="th-filters">
      <div class="th-chip-group">
        <button type="button" class="th-chip ${state.dirFilter === 'all' ? 'on' : ''}" data-th-dir="all">全部方向 (${allEvents.length})</button>
        ${directions
          .map((d) => {
            const cnt = allEvents.filter((e) => (e.direction_ids || []).includes(d.id)).length;
            return `<button type="button" class="th-chip ${state.dirFilter === String(d.id) ? 'on' : ''}" data-th-dir="${esc(d.id)}">${esc(d.short || d.label)} (${cnt})</button>`;
          })
          .join('')}
      </div>
      ${sourceNames.length > 1 ? `<span class="th-sep"></span><select class="th-select" id="thSrcSelect" aria-label="来源筛选">
        <option value="all" ${state.srcFilter === 'all' ? 'selected' : ''}>全部资讯源</option>
        ${sourceNames.map((n) => `<option value="${esc(n)}" ${state.srcFilter === n ? 'selected' : ''}>${esc(n)}</option>`).join('')}
      </select>` : ''}
      ${!isAuto ? `<button type="button" class="th-chip ${state.matchedOnly ? 'on' : ''}" id="thMatchOnlyBtn">仅看命中本赛道</button>` : ''}
      <span class="sp"></span>
      <div class="th-chip-group">
        <button type="button" class="th-chip ${state.sortBy === 'hot' ? 'on' : ''}" data-th-sort="hot">综合热度</button>
        <button type="button" class="th-chip ${state.sortBy === 'latest' ? 'on' : ''}" data-th-sort="latest">最新发布</button>
      </div>
    </div>`;

    const listHtml = items.length
      ? items
          .map((ev) => {
            const dm = firstDirection(ev);
            const selected = current && String(ev.id) === String(current.id);
            const sourcesCount = Number(ev.source_count || (Array.isArray(ev.sources) ? ev.sources.length : 1));
            const pubTime = (ev.published_at || ev.first_seen_at || '').slice(0, 16).replace('T', ' ') || shortDate(ev.day);
            return `<button type="button" class="th-card ${selected ? 'selected' : ''}" data-ev-id="${esc(ev.id)}">
              <div class="th-card-top">
                <span class="th-badge dir">${esc(dm.short || dm.label)}</span>
                ${sourcesCount > 1 ? `<span class="th-badge multi">${sourcesCount} 源共振</span>` : `<span class="th-badge src">${esc(ev.primary_source || '资讯')}</span>`}
                ${ev.track_match === false ? '<span class="th-badge">跨界参考</span>' : ''}
                <span class="th-card-time">${esc(pubTime)}</span>
              </div>
              <div class="th-card-title">${esc(ev.title || '')}</div>
              ${ev.summary && ev.summary !== ev.title ? `<div class="th-card-summary">${esc(ev.summary)}</div>` : ''}
              <div class="th-card-foot">
                ${ev.hot_value ? `<span>热度 <b class="num">${fmtNum(ev.hot_value)}</b></span>` : (ev.hot_rank ? `<span>热榜 #${ev.hot_rank}</span>` : '')}
                ${ev.search_keyword ? `<span class="th-kw">搜片词：${esc(ev.search_keyword)}</span>` : ''}
              </div>
            </button>`;
          })
          .join('')
      : `<div class="th-empty">
          <h3>暂无符合筛选条件的热点事件</h3>
          <p>可以切换筛选条件，或点击右上角「刷新赛道热点」拉取最新平台热榜与行业资讯。</p>
          <button type="button" class="th-btn" id="emptyRefreshHotBtn">刷新赛道热点</button>
        </div>`;

    let detailHtml = '<div class="th-empty"><h3>点击左侧热点查看切口</h3><p>每条热点都会附带来源证据与适配当前 IP 的创作角度建议。</p></div>';
    if (current) {
      const dm = firstDirection(current);
      const angles = Array.isArray(current.angles) ? current.angles : [];
      const srcs = Array.isArray(current.sources) && current.sources.length
        ? current.sources
        : (current.url ? [{ title: current.title, source: current.primary_source, url: current.url }] : []);
      detailHtml = `
        <div class="th-detail-head">
          <div class="th-detail-badges">
            <span class="th-badge dir">${esc(dm.label || dm.short)}</span>
            ${current.track_match === false ? '<span class="th-badge">跨界热度参考</span>' : '<span class="th-badge hot">契合本赛道</span>'}
            ${current.hot_value ? `<span class="th-badge">热度 ${fmtNum(current.hot_value)}</span>` : ''}
          </div>
          <h2 class="th-detail-title">${esc(current.title || '')}</h2>
          <div class="th-detail-times">
            <span>来源：${esc(current.primary_source || '聚合资讯')}</span>
            <span>时间：${esc((current.published_at || current.first_seen_at || '').slice(0, 16).replace('T', ' ') || shortDate(current.day))}</span>
          </div>
        </div>
        ${current.summary ? `<div class="th-sec"><h3 class="th-sec-title">事件事实摘要</h3><div class="th-evidence-box"><p class="th-sec-text">${esc(current.summary)}</p></div></div>` : ''}
        <div class="th-sec">
          <h3 class="th-sec-title">建议创作切口（基于当前 IP 人设）</h3>
          <div class="th-angle-list">
            ${angles.length ? angles.map((ag, idx) => {
              const badge = ag.label || `切口 ${idx + 1}`;
              const body = typeof ag === 'string' ? ag : (ag.text || ag.angle || ag.title || '');
              return `<div class="th-angle-item">
                <div class="th-angle-head"><span class="th-badge advice">${esc(badge)}</span></div>
                <p class="th-angle-text">${esc(body)}</p>
                <div><button type="button" class="btn sm secondary" data-angle-save="${esc(`${current.title}：${body}`.slice(0, 120))}">+ 用这个切口建选题</button></div>
              </div>`;
            }).join('') : `<div class="th-evidence-box"><p class="th-sec-note">可直接使用搜片词「${esc(current.search_keyword || current.title)}」搜索抖音同主题高赞视频做拆解。</p></div>`}
          </div>
        </div>
        ${srcs.length ? `<div class="th-sec">
          <h3 class="th-sec-title">原始线索来源 (${srcs.length})</h3>
          <div class="th-source-list">
            ${srcs.map((s) => `<div class="th-source-row">
              <div class="th-source-row-main">
                <div class="th-source-row-title">${esc(s.title || current.title || '')}</div>
                <div class="th-source-row-meta">${esc(s.source || s.label || '')} ${s.published_at ? `· ${esc(String(s.published_at).slice(0, 16).replace('T', ' '))}` : ''}</div>
              </div>
              ${s.url ? `<a class="btn sm secondary" href="${esc(s.url)}" target="_blank" rel="noopener">查看原文</a>` : ''}
            </div>`).join('')}
          </div>
        </div>` : ''}
        <div class="th-actions">
          <button type="button" class="th-btn" id="searchHotVideosBtn" data-kw="${esc(current.search_keyword || current.title)}">搜抖音同主题高赞视频</button>
          <button type="button" class="th-btn ${current.fav ? 'saved' : 'secondary'}" id="favHotEventBtn" data-id="${esc(current.id)}" data-fav="${current.fav ? '0' : '1'}">${current.fav ? '已在选题库' : '+ 收藏到选题库'}</button>
        </div>
      `;
    }

    return `${filterHtml}<div class="th-body"><div class="th-list">${listHtml}</div><div class="th-detail">${detailHtml}</div></div>`;
  }

  function renderVideosView(data) {
    const { esc, fmtNum, fmtDur, shortDate } = window.App;
    const videos = Array.isArray(data.videos) ? data.videos : [];
    const queries = Array.isArray(data.suggested_queries) ? data.suggested_queries : [];
    const isAuto = data.is_auto_track !== false;

    if (!videos.some((x) => String(x.aweme_id || x.id) === String(state.selectedVideoId))) {
      state.selectedVideoId = videos[0] ? String(videos[0].aweme_id || videos[0].id || '') : '';
    }
    const current = videos.find((x) => String(x.aweme_id || x.id) === String(state.selectedVideoId)) || null;
    const lastQ = state.searchInput || data.video_search?.query || data.video_search?.last_success_query || '';

    const searchHtml = `<div class="th-filters" style="flex-direction:column;align-items:stretch;gap:8px">
      <form class="row" id="hotVideoSearchForm" style="gap:8px">
        <input class="th-input" id="hotVideoQuery" value="${esc(lastQ)}" placeholder="${isAuto ? '输入车型、选车问题或热词（如：小米YU7、20万混动SUV）' : '输入当前赛道关键词搜抖音热门参考视频…'}" style="flex:1">
        <button type="submit" class="th-btn" ${state.searching ? 'disabled' : ''}>${state.searching ? '正在搜索…' : '搜抖音参考视频'}</button>
      </form>
      ${queries.length ? `<div class="th-quick-queries">
        <span>推荐搜片词：</span>
        ${queries.slice(0, 8).map((q) => `<button type="button" class="th-chip" data-hot-q="${esc(q)}">${esc(q)}</button>`).join('')}
      </div>` : ''}
      ${data.video_search?.message ? `<div class="muted">${esc(data.video_search.message)}</div>` : ''}
    </div>`;

    const listHtml = videos.length
      ? videos
          .map((v) => {
            const vid = String(v.aweme_id || v.id || '');
            const selected = current && String(current.aweme_id || current.id) === vid;
            return `<button type="button" class="th-card ${selected ? 'selected' : ''}" data-hot-vid="${esc(vid)}">
              <div class="th-card-top">
                <span class="th-badge hot">${esc(v.author || '抖音作者')}</span>
                ${v.in_7d ? '<span class="th-badge dir">近7天</span>' : '<span class="th-badge">历史样本</span>'}
                <span class="th-card-time">${esc(shortDate(v.published_at || v.collected_at || ''))}</span>
              </div>
              <div class="th-card-title">${esc(v.title || '未命名视频')}</div>
              <div class="th-card-foot">
                <span>赞 <b class="num">${fmtNum(v.likes)}</b></span>
                <span>评 <b class="num">${fmtNum(v.comments)}</b></span>
                <span>藏 <b class="num">${fmtNum(v.favorites)}</b></span>
                ${v.duration ? `<span class="th-kw">时长 ${fmtDur(v.duration)}</span>` : ''}
              </div>
            </button>`;
          })
          .join('')
      : `<div class="th-empty">
          <h3>当前赛道下暂无搜索结果</h3>
          <p>在上方输入框输入关键词，或点击推荐搜片词抓取真实抖音热门参考视频。</p>
        </div>`;

    let detailHtml = '<div class="th-empty"><h3>选择左侧视频查看详情与操作</h3><p>可将热搜视频一键送入「视频拆解」提取逐字稿、钩子结构与评论问题。</p></div>';
    if (current) {
      detailHtml = `
        <div class="th-detail-head">
          <div class="th-detail-badges">
            <span class="th-badge hot">${esc(current.author || '未知作者')}</span>
            <span class="th-badge info">${esc(current.source || '抖音搜索样本')}</span>
          </div>
          <h2 class="th-detail-title">${esc(current.title || '未命名视频')}</h2>
          <div class="th-detail-times">
            <span>发布时间：${esc((current.published_at || '').slice(0, 16).replace('T', ' ') || '未知')}</span>
            ${current.url ? `<a href="${esc(current.url)}" target="_blank" rel="noopener">打开原视频链接 ↗</a>` : ''}
          </div>
        </div>
        <div class="th-metrics">
          <div class="th-metric"><b class="num">${fmtNum(current.likes)}</b><small>点赞</small></div>
          <div class="th-metric"><b class="num">${fmtNum(current.comments)}</b><small>评论</small></div>
          <div class="th-metric"><b class="num">${fmtNum(current.favorites)}</b><small>收藏</small></div>
          <div class="th-metric"><b class="num">${current.views ? fmtNum(current.views) : fmtDur(current.duration)}</b><small>${current.views ? '播放数' : '时长'}</small></div>
        </div>
        <div class="th-sec">
          <h3 class="th-sec-title">为什么值得拆解</h3>
          <div class="th-evidence-box"><p class="th-sec-text">${esc(current.angle || current.why || '可将此作品送入「视频拆解」提取逐字稿和评论提问。')}</p></div>
        </div>
        <div class="th-actions">
          <button type="button" class="th-btn" id="sendHotVidToBreakdownBtn">送去视频拆解</button>
          <button type="button" class="th-btn secondary" id="saveHotVidTopicBtn">+ 加入选题库</button>
        </div>
      `;
    }

    return `${searchHtml}<div class="th-body"><div class="th-list">${listHtml}</div><div class="th-detail">${detailHtml}</div></div>`;
  }

  async function runHotRefresh() {
    if (state.refreshing) return;
    state.refreshing = true;
    render(document.getElementById('workspaceHost'));
    try {
      const res = await window.App.api('/api/studio/track-hot/refresh', 'POST', {});
      await window.App.loadAll();
      window.App.toast(res.event_run?.message || '赛道热点已刷新');
    } catch (err) {
      window.App.toast(err.message, 'err');
    } finally {
      state.refreshing = false;
      render(document.getElementById('workspaceHost'));
    }
  }

  async function runVideoSearch(query) {
    const q = String(query || '').trim();
    if (!q) {
      window.App.toast('请输入搜片关键词', 'warn');
      return;
    }
    state.mode = 'videos';
    state.searchInput = q;
    state.searching = true;
    render(document.getElementById('workspaceHost'));
    try {
      const res = await window.App.api('/api/studio/track-hot/videos/search', 'POST', { query: q });
      if (res.running) {
        window.App.pollGrab(`搜索「${q}」`);
      } else {
        await window.App.loadAll();
        window.App.toast(res.message || `已搜索「${q}」`);
      }
    } catch (err) {
      window.App.toast(err.message, 'err');
    } finally {
      state.searching = false;
      render(document.getElementById('workspaceHost'));
    }
  }

  function render(host) {
    if (!host) return;
    const { esc } = window.App;
    const data = getHotData();
    const persona = getPersona();
    const isAuto = data.is_auto_track !== false;
    const trackName = data.track_name || (isAuto ? '汽车垂直赛道' : (persona['一句话定位'] || persona['IP名称'] || '自定义赛道'));
    const eventsCount = Array.isArray(data.events) ? data.events.length : 0;
    const videosCount = Array.isArray(data.videos) ? data.videos.length : 0;
    const lastSync = data.event_run?.last_success_at || data.event_run?.last_attempt_at || '';

    host.innerHTML = `
      <div class="th-shell">
        <header class="th-head">
          <div class="th-title-group">
            <h1 class="th-title">赛道热点 · ${esc(trackName)}</h1>
            <span class="badge ${isAuto ? 'info' : 'purple'}">${isAuto ? '汽车模式' : '动态赛道模式'}</span>
            <span class="th-sub">${esc(persona['IP名称'] ? `当前 IP：${persona['IP名称']}` : '全网热榜与垂直资讯聚合')}</span>
          </div>
          <div class="th-head-actions">
            ${lastSync ? `<span class="th-last-sync">同步：${esc(String(lastSync).slice(0, 16).replace('T', ' '))}</span>` : ''}
            <button type="button" class="th-btn secondary" id="thLiveSettingsBtn">抓取设置</button>
            <button type="button" class="th-btn" id="thRefreshBtn" ${state.refreshing ? 'disabled' : ''}>${state.refreshing ? '刷新中…' : '刷新赛道热点'}</button>
          </div>
        </header>
        <div class="th-bar">
          <div class="th-mode-tabs">
            <button type="button" class="th-mode-tab ${state.mode === 'events' ? 'on' : ''}" data-th-mode="events">热点事件流 <b class="num">${eventsCount}</b></button>
            <button type="button" class="th-mode-tab ${state.mode === 'videos' ? 'on' : ''}" data-th-mode="videos">赛道热搜视频 <b class="num">${videosCount}</b></button>
          </div>
          ${renderSourcePills(data.event_run?.sources || data.sources)}
        </div>
        ${state.mode === 'events' ? renderEventsView(data) : renderVideosView(data)}
      </div>
    `;

    bindEvents(host, data);
  }

  function bindEvents(host, data) {
    host.querySelector('#thRefreshBtn')?.addEventListener('click', runHotRefresh);
    host.querySelector('#emptyRefreshHotBtn')?.addEventListener('click', runHotRefresh);
    host.querySelector('#thLiveSettingsBtn')?.addEventListener('click', () => window.App.openLiveSettingsModal());

    host.querySelectorAll('[data-th-mode]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.mode = btn.dataset.thMode;
        render(host);
      });
    });

    host.querySelectorAll('[data-th-dir]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.dirFilter = btn.dataset.thDir;
        render(host);
      });
    });

    host.querySelector('#thSrcSelect')?.addEventListener('change', (ev) => {
      state.srcFilter = ev.target.value;
      render(host);
    });

    host.querySelector('#thMatchOnlyBtn')?.addEventListener('click', () => {
      state.matchedOnly = !state.matchedOnly;
      render(host);
    });

    host.querySelectorAll('[data-th-sort]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.sortBy = btn.dataset.thSort;
        render(host);
      });
    });

    host.querySelectorAll('[data-ev-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedEventId = btn.dataset.evId;
        render(host);
      });
    });

    host.querySelectorAll('[data-angle-save]').forEach((btn) => {
      btn.addEventListener('click', () => {
        window.App.openCreateTopicModal({ name: btn.dataset.angleSave });
      });
    });

    host.querySelector('#searchHotVideosBtn')?.addEventListener('click', (ev) => {
      runVideoSearch(ev.currentTarget.dataset.kw || '');
    });

    host.querySelector('#favHotEventBtn')?.addEventListener('click', (ev) => {
      window.App.favTopic(ev.currentTarget.dataset.id, ev.currentTarget.dataset.fav === '1');
    });

    host.querySelector('#hotVideoSearchForm')?.addEventListener('submit', (ev) => {
      ev.preventDefault();
      runVideoSearch(host.querySelector('#hotVideoQuery')?.value || '');
    });

    host.querySelectorAll('[data-hot-q]').forEach((btn) => {
      btn.addEventListener('click', () => runVideoSearch(btn.dataset.hotQ));
    });

    host.querySelectorAll('[data-hot-vid]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedVideoId = btn.dataset.hotVid;
        render(host);
      });
    });

    host.querySelector('#sendHotVidToBreakdownBtn')?.addEventListener('click', async () => {
      const vidObj = (data.videos || []).find((x) => String(x.aweme_id || x.id) === String(state.selectedVideoId));
      if (!vidObj) return;
      const awemeId = vidObj.aweme_id || vidObj.id;
      try {
        const res = await window.App.api('/api/studio/breakdown/import-track-hot', 'POST', {
          video_id: awemeId,
        });
        await window.App.loadAll(true);
        window.App.toast('已导入视频拆解工作台');
        location.hash = `#hen/vid=${encodeURIComponent(res.video_id || awemeId)}`;
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });

    host.querySelector('#saveHotVidTopicBtn')?.addEventListener('click', () => {
      const vidObj = (data.videos || []).find((x) => String(x.aweme_id || x.id) === String(state.selectedVideoId));
      if (vidObj) {
        window.App.openCreateTopicModal({
          name: vidObj.title || '',
          ref_id: vidObj.id || '',
          ref_video_id: vidObj.aweme_id || vidObj.id || '',
        });
      }
    });
  }

  window.HotModule = { render };
})();
