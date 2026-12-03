(function () {
  'use strict';

  const state = {
    confirmDeleteCreatorId: '',
    researchingPoll: null,
  };

  function getRs() {
    return window.App.S.research || null;
  }

  function openAddAccountModal() {
    const { esc } = window.App;
    window.App.openModal(`
      <h2>添加对标抖音博主</h2>
      <form id="addAccForm" class="form">
        <label class="stack">抖音主页链接 *
          <input class="inp" name="url" required placeholder="https://www.douyin.com/user/MS4wLjABAAAA...">
        </label>
        <div class="form-grid">
          <label class="stack">博主名称（可先填昵称）<input class="inp" name="name" placeholder="例如：小鱼聊AI"></label>
          <label class="stack">对标角色定位
            <select class="sel" name="position">
              <option value="同赛道直接竞品">同赛道直接竞品</option>
              <option value="头部标杆大号">头部标杆大号</option>
              <option value="同体量涨粉快">同体量涨粉快</option>
              <option value="跨赛道结构参考">跨赛道结构参考</option>
            </select>
          </label>
        </div>
        <div class="form-grid">
          <label class="stack">粉丝数（可选，同步后自动更新）<input type="number" class="inp" name="followers" min="0" placeholder="例如：120000"></label>
          <label class="stack">抓取范围
            <select class="sel" name="mode"><option value="recent">近期作品</option><option value="365">近 365 天作品</option></select>
          </label>
        </div>
        <label class="stack">观察备注<input class="inp" name="note" placeholder="重点参考他的开头/剪辑节奏或评论区转化"></label>
        <div class="actions">
          <button type="button" class="btn secondary" id="cancelAddAccBtn">取消</button>
          <button type="submit" class="btn">确认添加</button>
        </div>
      </form>
    `);
    document.getElementById('cancelAddAccBtn')?.addEventListener('click', window.App.closeModal);
    document.getElementById('addAccForm')?.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      try {
        await window.App.api('/api/studio/accounts', 'POST', {
          url: String(fd.get('url') || '').trim(),
          name: String(fd.get('name') || '').trim(),
          position: String(fd.get('position') || '').trim(),
          mode: String(fd.get('mode') || 'recent'),
          note: String(fd.get('note') || '').trim(),
          followers: fd.get('followers') !== '' ? Number(fd.get('followers')) : null,
        });
        window.App.closeModal();
        window.App.S.research = null;
        await window.App.loadAll(true);
        await window.App.loadResearch(true);
        await window.App.renderCurrentRoute();
        window.App.toast('已添加对标博主');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });
  }

  function openEditAccountModal(acc) {
    const { esc } = window.App;
    window.App.openModal(`
      <h2>编辑对标博主：${esc(acc.name || acc.id)}</h2>
      <form id="editAccForm" class="form">
        <div class="form-grid">
          <label class="stack">名称<input class="inp" name="name" value="${esc(acc.name || '')}" required></label>
          <label class="stack">粉丝数<input type="number" class="inp" name="followers" min="0" value="${acc.fans ?? ''}" placeholder="填真实粉丝数，留空保持未知"></label>
        </div>
        <div class="form-grid">
          <label class="stack">定位<input class="inp" name="position" value="${esc(acc.position || '')}" placeholder="如：头部标杆/同体量竞品"></label>
          <label class="stack">抓取模式
            <select class="sel" name="mode"><option value="recent" ${acc.mode !== '365' ? 'selected' : ''}>近期</option><option value="365" ${acc.mode === '365' ? 'selected' : ''}>365天</option></select>
          </label>
        </div>
        <label class="stack">主页签名<input class="inp" name="signature" value="${esc(acc.signature || '')}" placeholder="博主公开主页简介"></label>
        <label class="stack">个人分析备注<textarea class="inp" name="note" rows="2">${esc(acc.note || '')}</textarea></label>
        <div class="actions">
          <button type="button" class="btn secondary" id="cancelEditAccBtn">取消</button>
          <button type="submit" class="btn">保存修改</button>
        </div>
      </form>
    `);
    document.getElementById('cancelEditAccBtn')?.addEventListener('click', window.App.closeModal);
    document.getElementById('editAccForm')?.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      try {
        await window.App.api(`/api/studio/accounts/${encodeURIComponent(acc.id)}`, 'PATCH', {
          name: String(fd.get('name') || '').trim(),
          position: String(fd.get('position') || '').trim(),
          mode: String(fd.get('mode') || 'recent'),
          note: String(fd.get('note') || '').trim(),
          signature: String(fd.get('signature') || '').trim(),
          followers: fd.get('followers') !== '' ? Number(fd.get('followers')) : null,
        });
        window.App.closeModal();
        window.App.S.research = null;
        await window.App.loadAll(true);
        await window.App.loadResearch(true);
        await window.App.renderCurrentRoute();
        window.App.toast('账号资料已更新');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });
  }

  function renderCompare(rs) {
    const { S, esc, fmtNum, fmtPct } = window.App;
    const accounts = Array.isArray(rs.accounts) ? rs.accounts : [];
    const profileId = S.all?.profile_id || 'legacy';
    const job = rs.job || {};
    const run = rs.run || {};

    const tableRows = accounts
      .map((a) => {
        const paused = a.status === 'paused';
        const isConfirmDel = state.confirmDeleteCreatorId === String(a.id);
        const avatarUrl = `/api/workbench/creator-avatar?profile=${encodeURIComponent(profileId)}&id=${encodeURIComponent(a.id)}`;
        return `<tr>
          <td>
            <div class="rs-acc-cell">
              <img class="rs-acc-img" src="${avatarUrl}" alt="" onerror="this.style.visibility='hidden'">
              <div style="min-width:0">
                <div style="font-weight:700">${esc(a.name || a.id)}</div>
                <div class="muted">粉丝 <b class="num">${fmtNum(a.fans)}</b>${a.signature ? ` · ${esc(window.App.shortText(a.signature, 18))}` : ''}</div>
              </div>
            </div>
          </td>
          <td><span class="badge ${paused ? 'warn' : 'ok'}">${paused ? '已停用' : '追踪中'}</span></td>
          <td>${esc(a.position || '—')}</td>
          <td class="num">${a.works_in_range ?? a.works ?? 0} / ${a.works ?? 0}</td>
          <td class="num"><b>${fmtNum(a.median_likes)}</b></td>
          <td class="num">${fmtNum(a.avg_likes)}</td>
          <td>
            <div class="rs-rate-wrap">
              <span class="rs-rate-bar"><i style="width:${Math.min(100, Number(a.viral_rate || 0))}%"></i></span>
              <span class="num">${fmtPct(a.viral_rate)}</span>
            </div>
          </td>
          <td class="num">${a.weekly_freq != null ? `${a.weekly_freq}条/周` : '—'}</td>
          <td>
            <div class="rs-mini-seg">
              <button type="button" class="${a.mode !== '365' ? 'on' : ''}" data-acc-mode="${esc(a.id)}" data-mode="recent">近期</button>
              <button type="button" class="${a.mode === '365' ? 'on' : ''}" data-acc-mode="${esc(a.id)}" data-mode="365">365</button>
            </div>
          </td>
          <td>
            <div class="row" style="gap:5px;flex-wrap:nowrap">
              <button type="button" class="btn sm secondary" data-acc-report="${esc(a.id)}">深度报告</button>
              <button type="button" class="btn sm secondary" data-acc-edit="${esc(a.id)}">编辑</button>
              <button type="button" class="btn sm secondary" data-acc-toggle="${esc(a.id)}" data-status="${paused ? 'enabled' : 'paused'}">${paused ? '启用' : '停用'}</button>
              ${isConfirmDel
                ? `<button type="button" class="btn sm danger" data-acc-del-ok="${esc(a.id)}">删</button><button type="button" class="btn sm secondary" data-acc-del-no="${esc(a.id)}">消</button>`
                : `<button type="button" class="btn sm danger" data-acc-del="${esc(a.id)}">移除</button>`}
            </div>
          </td>
        </tr>`;
      })
      .join('');

    const totalTasks = Number(run.total || job.total || 0);
    const doneTasks = Number(run.done || job.done || 0);
    const pct = totalTasks > 0 ? Math.min(100, Math.round((doneTasks / totalTasks) * 100)) : 0;

    return `
      <div class="rs-accounts-grid">
        <div class="rs-main">
          <div class="card rs-table-card">
            <div class="rs-table-scroll">
              <table class="rs-table">
                <thead>
                  <tr>
                    <th>对标账号 / 粉丝</th>
                    <th>状态</th>
                    <th>角色定位</th>
                    <th>作品 (范围内/总)</th>
                    <th>赞中位数</th>
                    <th>平均赞</th>
                    <th>爆款率 (≥2×)</th>
                    <th>更新频次</th>
                    <th>范围</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  ${tableRows || '<tr><td colspan="10"><div class="empty-box" style="margin:14px">暂无对标博主，点击右上角「+ 添加对标博主」。</div></td></tr>'}
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <aside class="rs-side">
          <div class="rs-side-scroll">
            <div class="card form" style="gap:10px">
              <div class="row" style="justify-content:space-between">
                <b>研究队列控制</b>
                <span class="badge ${run.running ? 'info' : 'ok'}">${run.running ? '运行中' : esc(job.status || '空闲')}</span>
              </div>
              <div class="rs-progress-track"><i style="width:${pct}%"></i></div>
              <div class="muted">${esc(run.message || job.message || (totalTasks ? `已完成 ${doneTasks} / ${totalTasks}` : '选择下方账号开始抓取作品、逐字稿与评论样本'))}</div>
              <div class="stack" style="font-weight:500">参与研究账号
                <div class="modal-scroll" style="max-height:170px">
                  ${accounts.map((a) => `<label class="vb-check"><input type="checkbox" name="rs_pick" value="${esc(a.id)}" ${a.status !== 'paused' ? 'checked' : ''}> ${esc(a.name)}</label>`).join('')}
                </div>
              </div>
              <label class="vb-check"><input type="checkbox" id="rsAutoSummaryChk" checked> 研究完成后生成跨号总结</label>
              <label class="vb-check"><input type="checkbox" id="rsKeepAwakeChk" checked> 任务期间防止 Mac 休眠</label>
              <div class="actions" style="justify-content:flex-start">
                ${run.running
                  ? `<button type="button" class="btn warn sm" id="rsPauseBtn">暂停研究</button>`
                  : `<button type="button" class="btn sm" id="rsStartBtn">开始深度研究</button><button type="button" class="btn secondary sm" id="rsResumeBtn">继续上次</button>`}
                <button type="button" class="btn secondary sm" id="rsRunOnceBtn">单轮快刷</button>
              </div>
            </div>
          </div>
        </aside>
      </div>
    `;
  }

  function renderHbars(items, labelKey, countKey, extraFn) {
    const { esc } = window.App;
    const arr = Array.isArray(items) ? items : [];
    if (!arr.length) return '<div class="muted">当前范围暂无足够样本</div>';
    const maxVal = Math.max(1, ...arr.map((x) => Number(x[countKey] || x.avg_likes || 0)));
    return arr
      .map((item) => {
        const val = Number(item[countKey] || 0);
        const pct = Math.round((val / maxVal) * 100);
        return `<div class="rs-hbar-row">
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(item[labelKey])}">${esc(item[labelKey] || '未知')}</span>
          <span class="rs-hbar-track"><i style="width:${pct}%"></i></span>
          <span class="num muted" style="text-align:right">${extraFn(item)}</span>
        </div>`;
      })
      .join('');
  }

  function renderReport(rs) {
    const { S, esc, fmtNum, fmtPct, fmtDur, fmtSigned } = window.App;
    const accounts = (rs.accounts || []).filter((a) => (a.creator_videos || []).length > 0 || a.status !== 'paused');
    if (!accounts.length) {
      return '<div class="empty-box"><h3>暂无对标账号数据</h3><p>请先在「对标账号」页添加博主并采集作品后查看单号深度报告。</p></div>';
    }
    if (!accounts.some((a) => String(a.id) === String(S.reportCreatorId))) {
      S.reportCreatorId = String(accounts[0].id);
    }
    const acc = accounts.find((a) => String(a.id) === String(S.reportCreatorId)) || accounts[0];
    const videos = Array.isArray(acc.creator_videos) ? acc.creator_videos : [];
    if (!videos.some((v) => String(v.id) === String(S.reportVideoId))) {
      S.reportVideoId = videos[0] ? String(videos[0].id) : '';
    }
    const rep = (rs.creator_reports && rs.creator_reports[String(acc.id)]) || {};
    const pc = rep.period_compare || {};
    const pair = rep.high_low_pair || null;
    const topVideos = Array.isArray(rep.top_videos) ? rep.top_videos : [];
    const portrait = rep.audience_portrait || {};
    const catStats = Array.isArray(rep.category_stats) ? rep.category_stats : [];
    const rhythm = rep.rhythm_trends || {};
    const availCats = Array.isArray(rs.available_categories) ? rs.available_categories : [];

    // Compute per-creator title pattern & duration breakdown directly from creator_videos
    const tpMap = {};
    const durMap = {};
    const durBucket = (sec) => {
      const s = Number(sec || 0);
      if (!s) return '未知';
      if (s < 60) return '<60秒';
      if (s < 180) return '1–3分钟';
      if (s < 480) return '3–8分钟';
      return '8分钟+';
    };
    videos.forEach((v) => {
      const tp = v.title_pattern || '常规';
      if (!tpMap[tp]) tpMap[tp] = { label: tp, count: 0, likes: 0 };
      tpMap[tp].count += 1;
      tpMap[tp].likes += Number(v.like || 0);
      const dbk = durBucket(v.dur);
      if (!durMap[dbk]) durMap[dbk] = { label: dbk, count: 0, likes: 0 };
      durMap[dbk].count += 1;
      durMap[dbk].likes += Number(v.like || 0);
    });
    const tpArr = Object.values(tpMap).map((x) => Object.assign(x, { avg: Math.round(x.likes / Math.max(1, x.count)) }));
    const durArr = Object.values(durMap).map((x) => Object.assign(x, { avg: Math.round(x.likes / Math.max(1, x.count)) }));

    const hooksList = videos.filter((v) => v.hook).slice(0, 6);
    const bestCat = catStats[0];
    const bestDur = durArr.slice().sort((a, b) => b.avg - a.avg)[0];
    const bestPat = tpArr.slice().sort((a, b) => b.avg - a.avg)[0];

    const tocItems = [
      ['sec-ov', '01', '核心表现概览'],
      ['sec-pc', '02', '本期 vs 上期对照'],
      ['sec-top', '03', '代表爆款 TOP 10'],
      ['sec-hl', '04', '高低分作品拆解'],
      ['sec-tp', '05', '标题结构规律'],
      ['sec-cat', '06', '题材品类分布'],
      ['sec-dur', '07', '视频时长表现'],
      ['sec-rhy', '08', '更新节奏与时段'],
      ['sec-aud', '09', '评论区观众画像'],
      ['sec-hk', '10', '高频钩子模板'],
      ['sec-act', '11', '可复制拍摄建议'],
    ];

    return `
      <div class="row" style="margin-bottom:10px;flex-wrap:wrap">
        <label class="row" style="gap:6px"><b>选择对标博主：</b>
          <select class="sel" id="rsReportCreatorSel">
            ${accounts.map((a) => `<option value="${esc(a.id)}" ${String(a.id) === String(acc.id) ? 'selected' : ''}>${esc(a.name)} (${a.works_in_range ?? a.works ?? 0} 条)</option>`).join('')}
          </select>
        </label>
        <span class="muted">${acc.signature ? `简介：${esc(acc.signature)}` : ''}</span>
        <span class="sp"></span>
        ${S.reportVideoId ? `<a class="btn sm secondary" href="#hen/vid=${encodeURIComponent(S.reportVideoId)}">去视频拆解台看逐字稿 ↗</a>` : ''}
      </div>

      <div class="rs-report-grid">
        <nav class="rs-toc" aria-label="报告目录">
          ${tocItems.map(([id, n, lb], idx) => `<a href="javascript:void(0)" class="${idx === 0 ? 'on' : ''}" data-toc="${id}"><span class="rs-toc-num">${n}</span><span>${lb}</span></a>`).join('')}
        </nav>
        <div class="rs-scroll" id="rsReportScroll">
          <section class="rs-sec" id="sec-ov">
            <div class="rs-sec-head"><h2>01 · 核心表现概览</h2><span class="muted">未接入 Qovia 时仅基于真实点赞/评论/收藏与时长计算</span></div>
            <div class="rs-kpis">
              <div class="rs-kpi"><b class="num">${fmtNum(acc.fans)}</b><small>博主粉丝数</small></div>
              <div class="rs-kpi"><b class="num">${acc.works_in_range ?? videos.length}</b><small>分析样本数</small></div>
              <div class="rs-kpi"><b class="num">${fmtNum(acc.median_likes)}</b><small>点赞中位数</small></div>
              <div class="rs-kpi"><b class="num">${fmtNum(acc.avg_likes)}</b><small>平均点赞数</small></div>
              <div class="rs-kpi"><b class="num">${fmtPct(acc.viral_rate)}</b><small>爆款率 (≥2×中位)</small></div>
              <div class="rs-kpi"><b class="num">${acc.weekly_freq != null ? `${acc.weekly_freq}/周` : '—'}</b><small>周均更新频率</small></div>
            </div>
          </section>

          <section class="rs-sec" id="sec-pc">
            <div class="rs-sec-head"><h2>02 · 与上期对比</h2><span class="muted">最新一条作品 vs 上一条同期表现</span></div>
            ${pc.curr_title ? `
              <div class="rs-kpis">
                <div class="rs-kpi"><b class="num">${fmtSigned(pc.likes_diff_pct, '%')}</b><small>点赞环比变化</small></div>
                <div class="rs-kpi"><b class="num">${fmtSigned(pc.comments_diff_pct, '%')}</b><small>评论环比变化</small></div>
                <div class="rs-kpi"><b class="num">${fmtSigned(pc.duration_diff_s, '秒')}</b><small>时长差值</small></div>
              </div>
              <div class="rs-pair-grid">
                <div class="rs-pair-card high"><b>本期最新：${esc(pc.curr_title)}</b><div class="muted">点赞 ${fmtNum(pc.curr_likes)} · 评论 ${fmtNum(pc.curr_comments)}</div>${pc.curr_hook ? `<div class="quote-box">开场：${esc(pc.curr_hook)}</div>` : ''}</div>
                <div class="rs-pair-card"><b>上一期：${esc(pc.prev_title || '无更早对比作品')}</b><div class="muted">点赞 ${fmtNum(pc.prev_likes)} · 评论 ${fmtNum(pc.prev_comments)}</div>${pc.prev_hook ? `<div class="quote-box">开场：${esc(pc.prev_hook)}</div>` : ''}</div>
              </div>
            ` : '<div class="muted">需要该博主至少 2 条含发布时间的作品才能对比环比变化。</div>'}
          </section>

          <section class="rs-sec" id="sec-top">
            <div class="rs-sec-head"><h2>03 · 代表爆款 TOP 10 与手动归类</h2><span class="muted">支持手动修正单条分类</span></div>
            <table class="rs-data-table">
              <thead><tr><th>标题</th><th>发布</th><th>品类</th><th>赞 / 评</th><th>倍率</th><th>操作</th></tr></thead>
              <tbody>
                ${topVideos.map((v) => `<tr>
                  <td><b>${esc(v.title || '')}</b></td>
                  <td class="muted">${esc(v.pub || '')}</td>
                  <td>
                    <select class="sel" style="padding:3px 6px;font-size:12px" data-vid-cat="${esc(v.id)}">
                      ${[v.category, ...availCats].filter((x, i, a) => x && a.indexOf(x) === i).map((c) => `<option value="${esc(c)}" ${v.category === c ? 'selected' : ''}>${esc(c)}</option>`).join('')}
                    </select>
                  </td>
                  <td class="num">${fmtNum(v.like)} / ${fmtNum(v.cmt)}</td>
                  <td class="num"><span class="badge ${Number(v.ratio || 0) >= 2 ? 'ok' : ''}">${v.ratio != null ? `${v.ratio}×` : '—'}</span></td>
                  <td><a class="text-btn" href="#hen/vid=${encodeURIComponent(v.id)}">拆解</a></td>
                </tr>`).join('')}
              </tbody>
            </table>
          </section>

          <section class="rs-sec" id="sec-hl">
            <div class="rs-sec-head"><h2>04 · 高赞爆款 vs 低赞冷片对照</h2></div>
            ${pair ? `
              <div class="rs-pair-grid">
                <div class="rs-pair-card high">
                  <span class="badge ok">最高表现 (${pair.high.ratio != null ? `${pair.high.ratio}×` : fmtNum(pair.high.like)}赞)</span>
                  <b>${esc(pair.high.title)}</b>
                  <div class="muted">赞 ${fmtNum(pair.high.like)} · 评 ${fmtNum(pair.high.cmt)} · 时长 ${fmtDur(pair.high.dur)} · ${esc(pair.high.title_pattern || '')}</div>
                  ${pair.high.hook ? `<div class="quote-box">开场：${esc(pair.high.hook)}</div>` : ''}
                </div>
                <div class="rs-pair-card low">
                  <span class="badge warn">最低表现 (${pair.low.ratio != null ? `${pair.low.ratio}×` : fmtNum(pair.low.like)}赞)</span>
                  <b>${esc(pair.low.title)}</b>
                  <div class="muted">赞 ${fmtNum(pair.low.like)} · 评 ${fmtNum(pair.low.cmt)} · 时长 ${fmtDur(pair.low.dur)} · ${esc(pair.low.title_pattern || '')}</div>
                  ${pair.low.hook ? `<div class="quote-box">开场：${esc(pair.low.hook)}</div>` : ''}
                </div>
              </div>
              ${Array.isArray(pair.diffs) && pair.diffs.length ? `<div class="rs-finding"><h3>真实字段差异对比</h3>${pair.diffs.map((d) => `<p>• ${esc(d)}</p>`).join('')}</div>` : ''}
            ` : '<div class="muted">样本不足 2 条或赞数缺失，无法构成高低对比对子。</div>'}
          </section>

          <section class="rs-sec" id="sec-tp">
            <div class="rs-sec-head"><h2>05 · 标题句式表现</h2></div>
            ${renderHbars(tpArr, 'label', 'avg', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg)}`)}
          </section>

          <section class="rs-sec" id="sec-cat">
            <div class="rs-sec-head"><h2>06 · 题材品类分布与上限</h2></div>
            ${renderHbars(catStats, 'category', 'avg_likes', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg_likes)}${x.max_ratio ? ` · 最高${x.max_ratio}×` : ''}`)}
          </section>

          <section class="rs-sec" id="sec-dur">
            <div class="rs-sec-head"><h2>07 · 时长区间与互动</h2></div>
            ${renderHbars(durArr, 'label', 'avg', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg)}`)}
          </section>

          <section class="rs-sec" id="sec-rhy">
            <div class="rs-sec-head"><h2>08 · 更新节奏与高产时段 (北京时间)</h2></div>
            <div class="rs-pair-grid">
              <div><div class="muted" style="margin-bottom:6px">月度发片趋势</div>${renderHbars(rhythm.by_month, 'month', 'count', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg_likes)}`)}</div>
              <div><div class="muted" style="margin-bottom:6px">发布时段分布</div>${renderHbars(rhythm.by_hour_bucket, 'bucket', 'count', (x) => `${x.count}条`)}</div>
            </div>
          </section>

          <section class="rs-sec" id="sec-aud">
            <div class="rs-sec-head"><h2>09 · 评论区观众画像（替代不可得年龄/性别/地域）</h2><span class="muted">共 ${fmtNum(portrait.total_samples || 0)} 条真实样本</span></div>
            ${window.App.renderIntentBar(portrait.intent_breakdown)}
            ${Array.isArray(portrait.top_facets) && portrait.top_facets.length ? `<div class="row" style="flex-wrap:wrap">${portrait.top_facets.map((f) => `<span class="badge">${esc(f.label || f.facet)} ${f.count}</span>`).join('')}</div>` : ''}
            ${Array.isArray(portrait.top_quotes) && portrait.top_quotes.length ? `<div class="vb-comment-list">${portrait.top_quotes.slice(0, 5).map((q) => `<div class="vb-comment"><div class="vb-comment-text">${esc(q.text)}</div><div class="vb-comment-foot"><span>高频观众原声</span><span>赞 ${fmtNum(q.likes)}</span></div></div>`).join('')}</div>` : ''}
          </section>

          <section class="rs-sec" id="sec-hk">
            <div class="rs-sec-head"><h2>10 · 已提取开头钩子原句</h2></div>
            ${hooksList.length ? hooksList.map((v) => `<div class="quote-box">“${esc(v.hook)}”<small>${esc(v.title)} · 赞 ${fmtNum(v.like)}</small></div>`).join('') : '<div class="muted">该博主作品尚未完成逐字稿/AI 拆解，可在「视频拆解」中选中作品生成钩子提炼。</div>'}
          </section>

          <section class="rs-sec" id="sec-act">
            <div class="rs-sec-head"><h2>11 · 可复制拍摄建议（基于上述样本）</h2></div>
            <div class="rs-finding">
              <h3>数据实证打法提要</h3>
              ${bestCat ? `<p>• <b>最优品类：</b>「${esc(bestCat.category)}」均值达 ${fmtNum(bestCat.avg_likes)} 赞，建议作为主要切入方向。</p>` : ''}
              ${bestPat ? `<p>• <b>最优标题句式：</b>「${esc(bestPat.label)}」平均收获 ${fmtNum(bestPat.avg)} 赞。</p>` : ''}
              ${bestDur ? `<p>• <b>优势时长带：</b>「${esc(bestDur.label)}」在样本中均值表现最高 (${fmtNum(bestDur.avg)} 赞)。</p>` : ''}
              ${!bestCat && !bestPat ? '<p>• 继续积累 3 条以上该博主样本与评论后，这里会自动总结高转换选题规律。</p>' : ''}
            </div>
          </section>
        </div>
      </div>
    `;
  }

  function renderSummary(rs) {
    const { S, esc, fmtNum, fmtPct, fmtDur } = window.App;
    const sa = rs.summary_analytics || {};
    const ov = sa.overview || {};
    const wk = S.weeklyPeriod === 'previous' ? (rs.weekly_previous || {}) : (rs.weekly_current || {});
    const hit = sa.likely_hit || {};
    const flop = sa.likely_flop || {};
    const timing = sa.publish_timing || {};
    const comparisons = Array.isArray(rs.comparisons) ? rs.comparisons : [];

    return `
      <div class="rs-scroll">
        <section class="rs-sec">
          <div class="rs-sec-head"><h2>01 · 全库跨号数据总览</h2><span class="muted">统计启用账号在所选时间范围内的样本</span></div>
          <div class="rs-kpis">
            <div class="rs-kpi"><b class="num">${ov.creator_count || 0}</b><small>启用对标博主</small></div>
            <div class="rs-kpi"><b class="num">${ov.video_count || 0}</b><small>样本视频总数</small></div>
            <div class="rs-kpi"><b class="num">${fmtNum(ov.comment_count)}</b><small>真实评论样本</small></div>
            <div class="rs-kpi"><b class="num">${fmtNum(ov.overall_median_likes)}</b><small>全局赞中位数</small></div>
            <div class="rs-kpi"><b class="num">${ov.viral_count || 0}</b><small>跨号爆款 (≥2×)</small></div>
          </div>
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head">
            <h2>02 · 每周对标复盘周报</h2>
            <div class="row">
              <button type="button" class="chip ${S.weeklyPeriod === 'current' ? 'on' : ''}" data-wk-period="current">本周</button>
              <button type="button" class="chip ${S.weeklyPeriod === 'previous' ? 'on' : ''}" data-wk-period="previous">上周</button>
              <button type="button" class="btn sm secondary" id="rsGenWeeklyBtn">刷新周报</button>
            </div>
          </div>
          ${wk.summary || wk.text || (Array.isArray(wk.highlights) && wk.highlights.length)
            ? `<div class="rs-finding">
                ${wk.title ? `<h3>${esc(wk.title)}</h3>` : ''}
                ${wk.summary || wk.text ? `<p>${esc(wk.summary || wk.text)}</p>` : ''}
                ${Array.isArray(wk.highlights) ? wk.highlights.map((h) => `<p>• ${esc(h)}</p>`).join('') : ''}
              </div>`
            : '<div class="muted">暂无本周期周报缓存，点击「刷新周报」按最新采集样本生成复盘。</div>'}
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>03 · 高概率跑出作品特征 (≥1.5× 中位数)</h2></div>
          ${hit.traits ? `<div class="rs-kpis">
            <div class="rs-kpi"><b class="num">${hit.traits.avg_title_len || '—'} 字</b><small>平均标题字数</small></div>
            <div class="rs-kpi"><b class="num">${fmtPct(hit.traits.question_ratio_pct)}</b><small>疑问/设问占比</small></div>
            <div class="rs-kpi"><b>${esc(hit.traits.top_duration_bucket || '—')}</b><small>主爆发时长带</small></div>
            <div class="rs-kpi"><b>${esc((hit.traits.top_categories || []).join(' / ') || '—')}</b><small>高发品类</small></div>
          </div>` : ''}
          ${Array.isArray(hit.items) && hit.items.length ? `<table class="rs-data-table"><thead><tr><th>高表现作品</th><th>作者</th><th>品类</th><th>赞 / 倍率</th></tr></thead><tbody>
            ${hit.items.slice(0, 6).map((x) => `<tr><td>${esc(x.title)}</td><td>${esc(x.creator_name)}</td><td>${esc(x.category)}</td><td class="num">${fmtNum(x.like)} (${x.ratio}×)</td></tr>`).join('')}
          </tbody></table>` : '<div class="muted">暂无满足 ≥1.5× 的样本。</div>'}
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>04 · 低赞冷片共性提醒 (≤0.7× 中位数)</h2><span class="muted">${esc(flop.disclaimer || '仅代表相对该账号中位赞的互动波动，不代表完播率')}</span></div>
          ${Array.isArray(flop.items) && flop.items.length ? `<table class="rs-data-table"><thead><tr><th>低赞样本</th><th>作者</th><th>时长</th><th>赞 / 倍率</th></tr></thead><tbody>
            ${flop.items.slice(0, 6).map((x) => `<tr><td>${esc(x.title)}</td><td>${esc(x.creator_name)}</td><td>${fmtDur(x.dur)}</td><td class="num">${fmtNum(x.like)} (${x.ratio}×)</td></tr>`).join('')}
          </tbody></table>` : '<div class="muted">当前范围无低赞冷片。</div>'}
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>05 · 全赛道题材品类排行</h2></div>
          ${renderHbars(sa.all_categories, 'category', 'avg_likes', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg_likes)}`)}
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>06 · 跨号标题句式排行</h2></div>
          ${renderHbars(sa.title_patterns, 'pattern', 'avg_likes', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg_likes)}`)}
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>07 · 最佳视频时长分布</h2></div>
          ${renderHbars(sa.duration_buckets, 'bucket', 'avg_likes', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg_likes)}`)}
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>08 · 月度选题声量走势</h2></div>
          ${renderHbars(sa.topic_trends, 'month', 'count', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg_likes)}`)}
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>09 · 博主更新频次与节奏</h2></div>
          <table class="rs-data-table">
            <thead><tr><th>博主</th><th>作品数</th><th>周更频次</th><th>平均间隔</th><th>最新一条</th></tr></thead>
            <tbody>
              ${(sa.update_frequency || []).map((u) => `<tr><td><b>${esc(u.name)}</b></td><td class="num">${u.works}</td><td class="num">${u.weekly_freq != null ? `${u.weekly_freq}/周` : '—'}</td><td class="num">${u.avg_gap_days != null ? `${u.avg_gap_days}天` : '—'}</td><td class="muted">${esc(u.latest_pub || '—')}</td></tr>`).join('')}
            </tbody>
          </table>
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>10 · 黄金发布时段与星期分布</h2></div>
          <div class="rs-pair-grid">
            <div><div class="muted" style="margin-bottom:6px">全库时段分布 (CST)</div>${renderHbars(timing.by_hour_bucket, 'bucket', 'count', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg_likes)}`)}</div>
            <div><div class="muted" style="margin-bottom:6px">全库星期分布</div>${renderHbars(timing.by_weekday, 'weekday', 'count', (x) => `${x.count}条 · 均赞 ${fmtNum(x.avg_likes)}`)}</div>
          </div>
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>11 · 粉丝体量与赞粉比矩阵</h2></div>
          <table class="rs-data-table">
            <thead><tr><th>博主</th><th>定位</th><th>粉丝数</th><th>赞中位数</th><th>赞粉比</th><th>爆款率</th></tr></thead>
            <tbody>
              ${(sa.account_growth || []).map((g) => `<tr><td><b>${esc(g.name)}</b></td><td>${esc(g.position || '—')}</td><td class="num">${fmtNum(g.fans)}</td><td class="num">${fmtNum(g.median_likes)}</td><td class="num">${fmtPct(g.like_fan_ratio_pct, 2)}</td><td class="num">${fmtPct(g.viral_rate)}</td></tr>`).join('')}
            </tbody>
          </table>
        </section>

        <section class="rs-sec">
          <div class="rs-sec-head"><h2>12 · 跨号 AI 横向对比总结</h2></div>
          ${comparisons.length
            ? comparisons.map((c) => `<div class="rs-finding"><h3>${esc(c.title || '跨号研究发现')}</h3><p>${esc(c.summary || c.content || '')}</p></div>`).join('')
            : '<div class="muted">在「对标账号」页勾选至少 2 位博主点击「开始深度研究」并勾选生成总结，这里会写入横向方法论结论。</div>'}
        </section>
      </div>
    `;
  }

  function render(host, sub = 'compare') {
    if (!host) return;
    const { S, esc } = window.App;
    const rs = getRs();
    const persona = S.all?.persona || {};

    const rangeChips = [
      [0, '全部时间'],
      [7, '近 7 天'],
      [30, '近 30 天'],
      [60, '近 60 天'],
    ]
      .map(([v, lb]) => `<button type="button" class="chip ${Number(S.researchRange) === v ? 'on' : ''}" data-rs-range="${v}">${lb}</button>`)
      .join('');

    let bodyHtml = '<div class="card"><div class="muted">正在计算对标分析与跨号洞察…</div></div>';
    if (rs) {
      if (sub === 'compare') bodyHtml = renderCompare(rs);
      else if (sub === 'report') bodyHtml = renderReport(rs);
      else bodyHtml = renderSummary(rs);
    }

    host.innerHTML = `
      <div class="rs-shell">
        <header class="page-head">
          <div class="page-title-wrap">
            <h1 class="page-title">对标深度研究工作台</h1>
            <span class="page-sub">当前 IP：${esc(persona['IP名称'] || '默认 IP')} · 所有指标基于真实公开采样计算</span>
          </div>
          <div class="page-actions">
            ${rangeChips}
            <button type="button" class="btn sm" id="rsAddAccBtn">+ 添加对标博主</button>
          </div>
        </header>
        ${window.App.renderEagleTabs(sub)}
        ${bodyHtml}
      </div>
    `;

    bindEvents(host, rs);
  }

  function bindEvents(host, rs) {
    const { S, api, toast, loadAll, loadResearch, renderCurrentRoute } = window.App;

    host.querySelector('#rsAddAccBtn')?.addEventListener('click', openAddAccountModal);

    host.querySelectorAll('[data-rs-range]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        S.researchRange = Number(btn.dataset.rsRange);
        await loadResearch(true);
        await renderCurrentRoute();
      });
    });

    if (!rs) return;

    // Compare actions
    host.querySelectorAll('[data-acc-report]').forEach((btn) => {
      btn.addEventListener('click', () => {
        S.reportCreatorId = btn.dataset.accReport;
        location.hash = '#eagle/report';
      });
    });

    host.querySelectorAll('[data-acc-edit]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const acc = (rs.accounts || []).find((a) => String(a.id) === String(btn.dataset.accEdit));
        if (acc) openEditAccountModal(acc);
      });
    });

    host.querySelectorAll('[data-acc-toggle]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api(`/api/studio/accounts/${encodeURIComponent(btn.dataset.accToggle)}`, 'PATCH', { status: btn.dataset.status });
          await loadAll(true);
          await loadResearch(true);
          await renderCurrentRoute();
        } catch (err) {
          toast(err.message, 'err');
        }
      });
    });

    host.querySelectorAll('[data-acc-mode]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api(`/api/studio/accounts/${encodeURIComponent(btn.dataset.accMode)}`, 'PATCH', { mode: btn.dataset.mode });
          await loadAll(true);
          await loadResearch(true);
          await renderCurrentRoute();
        } catch (err) {
          toast(err.message, 'err');
        }
      });
    });

    host.querySelectorAll('[data-acc-del]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.confirmDeleteCreatorId = btn.dataset.accDel;
        renderCurrentRoute();
      });
    });
    host.querySelectorAll('[data-acc-del-no]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.confirmDeleteCreatorId = '';
        renderCurrentRoute();
      });
    });
    host.querySelectorAll('[data-acc-del-ok]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await api(`/api/studio/accounts/${encodeURIComponent(btn.dataset.accDelOk)}`, 'DELETE');
          state.confirmDeleteCreatorId = '';
          await loadAll(true);
          await loadResearch(true);
          await renderCurrentRoute();
          toast('已删除该对标账号及关联采样');
        } catch (err) {
          toast(err.message, 'err');
        }
      });
    });

    // Research Queue
    const pickedCreators = () => Array.from(host.querySelectorAll('input[name="rs_pick"]:checked')).map((i) => i.value);
    host.querySelector('#rsStartBtn')?.addEventListener('click', async () => {
      const creators = pickedCreators();
      if (!creators.length) {
        toast('请至少勾选一位对标账号', 'warn');
        return;
      }
      try {
        await api('/api/studio/research/start', 'POST', {
          creators,
          modes: ['profile', 'comments'],
          range: S.researchRange || 30,
          auto_summary: Boolean(host.querySelector('#rsAutoSummaryChk')?.checked),
          keep_awake: Boolean(host.querySelector('#rsKeepAwakeChk')?.checked),
        });
        await loadResearch(true);
        await renderCurrentRoute();
        toast('深度研究队列已启动');
      } catch (err) {
        toast(err.message, 'err');
      }
    });

    host.querySelector('#rsResumeBtn')?.addEventListener('click', async () => {
      try {
        await api('/api/studio/research/start', 'POST', { resume: true });
        await loadResearch(true);
        await renderCurrentRoute();
        toast('已继续未完成研究');
      } catch (err) {
        toast(err.message, 'err');
      }
    });

    host.querySelector('#rsPauseBtn')?.addEventListener('click', async () => {
      try {
        await api('/api/studio/research/pause', 'POST', {});
        await loadResearch(true);
        await renderCurrentRoute();
        toast('已暂停研究队列');
      } catch (err) {
        toast(err.message, 'err');
      }
    });

    host.querySelector('#rsRunOnceBtn')?.addEventListener('click', async () => {
      const creators = pickedCreators();
      if (!creators.length) {
        toast('请先勾选账号', 'warn');
        return;
      }
      try {
        const res = await api('/api/studio/research/run', 'POST', { creators });
        if (res.running) window.App.pollGrab('刷新对标账号作品');
        else {
          await loadResearch(true);
          await renderCurrentRoute();
          toast('单轮刷新完成');
        }
      } catch (err) {
        toast(err.message, 'err');
      }
    });

    // Report view controls
    host.querySelector('#rsReportCreatorSel')?.addEventListener('change', (ev) => {
      S.reportCreatorId = ev.target.value;
      S.reportVideoId = '';
      renderCurrentRoute();
    });

    host.querySelectorAll('[data-toc]').forEach((a) => {
      a.addEventListener('click', () => {
        host.querySelectorAll('[data-toc]').forEach((x) => x.classList.remove('on'));
        a.classList.add('on');
        const target = document.getElementById(a.dataset.toc);
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    });

    host.querySelectorAll('[data-vid-cat]').forEach((sel) => {
      sel.addEventListener('change', async (ev) => {
        try {
          await api('/api/studio/videos/category', 'POST', {
            id: sel.dataset.vidCat,
            category: ev.target.value,
          });
          await loadResearch(true);
          toast('视频品类已更新');
        } catch (err) {
          toast(err.message, 'err');
        }
      });
    });

    // Summary & weekly controls
    host.querySelectorAll('[data-wk-period]').forEach((btn) => {
      btn.addEventListener('click', () => {
        S.weeklyPeriod = btn.dataset.wkPeriod;
        renderCurrentRoute();
      });
    });

    host.querySelector('#rsGenWeeklyBtn')?.addEventListener('click', async () => {
      try {
        await api('/api/workbench/weekly-generate', 'POST', {
          profile_id: S.all?.profile_id || 'legacy',
          week: S.weeklyPeriod || 'current',
        });
        await loadResearch(true);
        await renderCurrentRoute();
        toast('已重新生成周期周报');
      } catch (err) {
        toast(err.message, 'err');
      }
    });
  }

  window.ResearchModule = { render };
})();
