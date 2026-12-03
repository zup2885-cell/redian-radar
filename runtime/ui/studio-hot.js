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

  function directionMeta(directions, dirId) {
    return (directions || []).find((d) => String(d.id) === String(dirId)) || {
      id: dirId || '',
      short: dirId || '行业动态',
      label: dirId || '行业动态',
    };
  }

  function renderSourcePills(sources) {
    if (!sources) return '';
    const arr = Array.isArray(sources)
      ? sources
      : Object.entries(sources).map(([name, info]) => Object.assign({ name }, info || {}));
    if (!arr.length) return '';
    return `<div class="th-source-pills">${arr
      .map((s) => {
        const ok = s.ok !== false && !s.error;
        const label = s.label || s.name || '数据源';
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
      const s = ev.source_label || ev.source || '';
      if (s && !sourceNames.includes(s)) sourceNames.push(s);
    });

    let items = allEvents.filter((ev) => {
      if (state.dirFilter !== 'all' && String(ev.direction || '') !== state.dirFilter) return false;
      if (state.srcFilter !== 'all' && String(ev.source_label || ev.source || '') !== state.srcFilter) return false;
      if (state.matchedOnly && ev.track_match === false) return false;
      return true;
    });

    if (state.sortBy === 'latest') {
      items.sort((a, b) => Number(b.published_epoch || 0) - Number(a.published_epoch || 0));
    } else {
      items.sort((a, b) => Number(b.score || b.heat || 0) - Number(a.score || a.heat || 0));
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
            const cnt = allEvents.filter((e) => String(e.direction) === String(d.id)).length;
            return `<button type="button" class="th-chip ${state.dirFilter === String(d.id) ? 'on' : ''}" data-th-dir="${esc(d.id)}">${esc(d.short || d.label)} (${cnt})</button>`;
          })
          .join('')}
      </div>
      ${sourceNames.length > 1 ? `<span class="th-sep"></span><select class="th-select" id="thSrcSelect" aria-label="来源筛选">
        <option value="all" ${state.srcFilter === 'all' ? 'selected' : ''}>全部资讯源</option>
        ${sourceNames.map((n) => `<option value="${esc(n)}" ${state.srcFilter === n ? 'selected' : ''}>${esc(n)}</option>`).join('')}
      </select>` : ''}
      ${!isAuto ? `<button type="button" class="th-chip ${state.matchedOnly ? 'on' : ''}" id="thMatchOnlyBtn">仅看匹配当前赛道</button>` : ''}
      <span class="sp"></span>
      <div class="th-chip-group">
        <button type="button" class="th-chip ${state.sortBy === 'hot' ? 'on' : ''}" data-th-sort="hot">综合热度</button>
        <button type="button" class="th-chip ${state.sortBy === 'latest' ? 'on' : ''}" data-th-sort="latest">最新发布</button>
      </div>
    </div>`;

    const listHtml = items.length
      ? items
          .map((ev) => {
            const dm = directionMeta(directions, ev.direction);
            const selected = current && String(ev.id) === String(current.id);
            const sourcesCount = Array.isArray(ev.sources) ? ev.sources.length : 1;
            return `<button type="button" class="th-card ${selected ? 'selected' : ''}" data-ev-id="${esc(ev.id)}">
              <div class="th-card-top">
                <span class="th-badge dir">${esc(dm.short || dm.label)}</span>
                ${sourcesCount > 1 ? `<span class="th-badge multi">${sourcesCount} 源共振</span>` : `<span class="th-badge src">${esc(ev.source_label || ev.source || '资讯')}</span>`}
                ${ev.track_match === false ? '<span class="th-badge">跨界参考</span>' : ''}
                <span class="th-card-time">${esc(ev.published_label || shortDate(ev.published_at || ''))}</span>
              </div>
              <div class="th-card-title">${esc(ev.title || '')}</div>
              ${ev.summary ? `<div class="th-card-summary">${esc(ev.summary)}</div>` : ''}
              <div class="th-card-foot">
                ${ev.heat ? `<span>热度 <b class="num">${fmtNum(ev.heat)}</b></span>` : ''}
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
      const dm = directionMeta(directions, current.direction);
      const angles = Array.isArray(current.angles) ? current.angles : [];
      const srcs = Array.isArray(current.sources) && current.sources.length ? current.sources : (current.url ? [{ title: current.title, source: current.source_label || current.source, url: current.url }] : []);
      detailHtml = `
        <div class="th-detail-head">
          <div class="th-detail-badges">
            <span class="th-badge dir">${esc(dm.label || dm.short)}</span>
            ${current.track_match === false ? '<span class="th-badge">跨界热度参考</span>' : '<span class="th-badge hot">契合本赛道</span>'}
            ${current.heat ? `<span class="th-badge">热度 ${fmtNum(current.heat)}</span>` : ''}
          </div>
          <h2 class="th-detail-title">${esc(current.title || '')}</h2>
          <div class="th-detail-times">
            <span>来源：${esc(current.source_label || current.source || '聚合资讯')}</span>
            <span>发布时间：${esc(current.published_label || shortDate(current.published_at || ''))}</span>
          </div>
        </div>
        ${current.summary ? `<div class="th-sec"><h3 class="th-sec-title">事件事实摘要</h3><div class="th-evidence-box"><p class="th-sec-text">${esc(current.summary)}</p></div></div>` : ''}
        <div class="th-sec">
          <h3 class="th-sec-title">建议创作切口（基于当前 IP 人设）</h3>
          <div class="th-angle-list">
            ${angles.length ? angles.map((ag, idx) => {
              const titleText = typeof ag === 'string' ? ag : (ag.title || ag.hook || ag.angle || '');
              const bodyText = typeof ag === 'string' ? '' : (ag.angle || ag.reason || ag.why || '');
              return `<div class="th-angle-item">
                <div class="th-angle-head">
                  <span class="th-badge advice">切口 ${idx + 1}</span>
                  ${ag.audience ? `<span class="th-badge">${esc(ag.audience)}</span>` : ''}
                </div>
                <div style="font-weight:600">${esc(titleText)}</div>
                ${bodyText && bodyText !== titleText ? `<p class="th-angle-text">${esc(bodyText)}</p>` : ''}
                <div><button type="button" class="btn sm secondary" data-angle-save="${esc(titleText)}">+ 用这个切口建选题</button></div>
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
                <div class="th-source-row-meta">${esc(s.source || s.label || '')} ${s.published_label ? `· ${esc(s.published_label)}` : ''}</div>
              </div>
              ${s.url ? `<a class="btn sm secondary" href="${esc(s.url)}" target="_blank" rel="noopener">查看原文</a>` : ''}
            </div>`).join('')}
          </div>
        </div>` : ''}
        <div class="th-actions">
          <button type="button" class="th-btn" id="searchHotVideosBtn" data-kw="${esc(current.search_keyword || current.title)}">搜抖音同主题高赞视频</button>
          <button type="button" class="th-btn secondary" id="saveHotTopicBtn">+ 加入选题库</button>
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

    if (!videos.some((x) => String(x.id || x.video_id) === String(state.selectedVideoId))) {
      state.selectedVideoId = videos[0] ? String(videos[0].id || videos[0].video_id || '') : '';
    }
    const current = videos.find((x) => String(x.id || x.video_id) === String(state.selectedVideoId)) || null;

    const searchHtml = `<div class="th-filters" style="flex-direction:column;align-items:stretch;gap:8px">
      <form class="row" id="hotVideoSearchForm" style="gap:8px">
        <input class="th-input" id="hotVideoQuery" value="${esc(state.searchInput || data.last_video_query || '')}" placeholder="${isAuto ? '输入车型、选车问题或热词（如：小米YU7、20万混动SUV）' : '输入当前赛道关键词搜抖音热门参考视频…'}" style="flex:1">
        <button type="submit" class="th-btn" ${state.searching ? 'disabled' : ''}>${state.searching ? '正在搜索…' : '搜抖音参考视频'}</button>
      </form>
      ${queries.length ? `<div class="th-quick-queries">
        <span>推荐搜片词：</span>
        ${queries.slice(0, 8).map((q) => `<button type="button" class="th-chip" data-hot-q="${esc(q)}">${esc(q)}</button>`).join('')}
      </div>` : ''}
    </div>`;

    const listHtml = videos.length
      ? videos
          .map((v) => {
            const vid = String(v.id || v.video_id || '');
            const selected = current && String(current.id || current.video_id) === vid;
            return `<button type="button" class="th-card ${selected ? 'selected' : ''}" data-hot-vid="${esc(vid)}">
              <div class="th-card-top">
                <span class="th-badge hot">${esc(v.author || '抖音作者')}</span>
                ${v.query ? `<span class="th-badge">${esc(v.query)}</span>` : ''}
                <span class="th-card-time">${esc(v.publish_time || shortDate(v.published_at || ''))}</span>
              </div>
              <div class="th-card-title">${esc(v.title || '未命名视频')}</div>
              <div class="th-card-foot">
                <span>赞 <b class="num">${fmtNum(v.likes)}</b></span>
                <span>评 <b class="num">${fmtNum(v.comments)}</b></span>
                <span>藏 <b class="num">${fmtNum(v.collects ?? v.fav)}</b></span>
                ${v.duration_s ? `<span class="th-kw">时长 ${fmtDur(v.duration_s)}</span>` : ''}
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
            ${current.query ? `<span class="th-badge info">搜索词：${esc(current.query)}</span>` : ''}
          </div>
          <h2 class="th-detail-title">${esc(current.title || '未命名视频')}</h2>
          <div class="th-detail-times">
            <span>发布时间：${esc(current.publish_time || shortDate(current.published_at || ''))}</span>
            ${current.url ? `<a href="${esc(current.url)}" target="_blank" rel="noopener">打开原视频链接 ↗</a>` : ''}
          </div>
        </div>
        <div class="th-metrics">
          <div class="th-metric"><b class="num">${fmtNum(current.likes)}</b><small>点赞</small></div>
          <div class="th-metric"><b class="num">${fmtNum(current.comments)}</b><small>评论</small></div>
          <div class="th-metric"><b class="num">${fmtNum(current.collects ?? current.fav)}</b><small>收藏</small></div>
          <div class="th-metric"><b class="num">${fmtNum(current.shares)}</b><small>转发</small></div>
        </div>
        <div class="th-sec">
          <h3 class="th-sec-title">为什么值得拆解</h3>
          <div class="th-evidence-box"><p class="th-sec-text">${esc(current.reason || current.summary || '该视频在当前赛道词下互动靠前，建议送入「视频拆解」查看前 3 秒钩子与评论区观众真实提问。')}</p></div>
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
      if (res.running) {
        window.App.pollGrab('刷新赛道热点');
      } else {
        await window.App.loadAll();
        window.App.toast(res.message || '赛道热点已刷新');
      }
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

    host.innerHTML = `
      <div class="th-shell">
        <header class="th-head">
          <div class="th-title-group">
            <h1 class="th-title">赛道热点 · ${esc(trackName)}</h1>
            <span class="badge ${isAuto ? 'info' : 'purple'}">${isAuto ? '汽车模式' : '动态赛道模式'}</span>
            <span class="th-sub">${esc(persona['IP名称'] ? `当前 IP：${persona['IP名称']}` : '全网热榜与垂直资讯聚合')}</span>
          </div>
          <div class="th-head-actions">
            ${data.updated_at ? `<span class="th-last-sync">更新：${esc(String(data.updated_at).slice(0, 16).replace('T', ' '))}</span>` : ''}
            <button type="button" class="th-btn secondary" id="thLiveSettingsBtn">抓取设置</button>
            <button type="button" class="th-btn" id="thRefreshBtn" ${state.refreshing ? 'disabled' : ''}>${state.refreshing ? '刷新中…' : '刷新赛道热点'}</button>
          </div>
        </header>
        <div class="th-bar">
          <div class="th-mode-tabs">
            <button type="button" class="th-mode-tab ${state.mode === 'events' ? 'on' : ''}" data-th-mode="events">热点事件流 <b class="num">${eventsCount}</b></button>
            <button type="button" class="th-mode-tab ${state.mode === 'videos' ? 'on' : ''}" data-th-mode="videos">赛道热搜视频 <b class="num">${videosCount}</b></button>
          </div>
          ${renderSourcePills(data.sources || data.source_status)}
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

    host.querySelector('#saveHotTopicBtn')?.addEventListener('click', () => {
      const evObj = (data.events || []).find((x) => String(x.id) === String(state.selectedEventId));
      if (evObj) window.App.openCreateTopicModal({ name: evObj.title || '' });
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
      const vidObj = (data.videos || []).find((x) => String(x.id || x.video_id) === String(state.selectedVideoId));
      if (!vidObj) return;
      try {
        const res = await window.App.api('/api/studio/breakdown/import-track-hot', 'POST', {
          video_id: vidObj.video_id || vidObj.id,
        });
        await window.App.loadAll(true);
        window.App.toast('已导入视频拆解工作台');
        location.hash = `#hen/vid=${encodeURIComponent(res.video_id || vidObj.video_id || vidObj.id)}`;
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });

    host.querySelector('#saveHotVidTopicBtn')?.addEventListener('click', () => {
      const vidObj = (data.videos || []).find((x) => String(x.id || x.video_id) === String(state.selectedVideoId));
      if (vidObj) {
        window.App.openCreateTopicModal({
          name: vidObj.title || '',
          ref_video_id: vidObj.video_id || vidObj.id || '',
        });
      }
    });
  }

  window.HotModule = { render };
})();
