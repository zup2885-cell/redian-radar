(function () {
  'use strict';

  const SEG_COLORS = ['#3557d6', '#176944', '#d97706', '#5b3cc4', '#0891b2'];

  const state = {
    filter: 'all',
    search: '',
    selectedId: '',
    tsQuery: '',
    highlightText: '',
    commentTab: 'top',
    busyId: '',
    confirmRemoveId: '',
  };

  function getVbData() {
    return (window.App.S.all && window.App.S.all.video_breakdown) || {};
  }

  function statusBadge(status) {
    const map = {
      ready: { cls: 'ready', text: '已拆解' },
      stale: { cls: 'stale', text: '人设已变 · 建议重算' },
      needs_analyze: { cls: 'needs_analyze', text: '待AI拆解' },
      needs_material: { cls: 'needs_material', text: '缺逐字稿' },
    };
    return map[status] || { cls: 'needs_material', text: status || '待处理' };
  }

  function matchFilter(v) {
    if (state.search) {
      const q = state.search.toLowerCase();
      const hay = `${v.title || ''} ${v.author || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (state.filter === 'ready') return v.status === 'ready' || v.status === 'stale';
    if (state.filter === 'pending') return v.status === 'needs_analyze' || v.status === 'needs_material';
    if (state.filter === 'standalone') return v.source_type === 'standalone';
    return true;
  }

  function formatTsTime(sec) {
    if (sec === null || sec === undefined || Number.isNaN(Number(sec))) return '00:00';
    const s = Math.max(0, Math.floor(Number(sec)));
    return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
  }

  function highlightEsc(text, needle) {
    const safe = window.App.esc(text);
    const n = String(needle || '').trim();
    if (!n) return safe;
    const escapedNeedle = n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    try {
      return safe.replace(new RegExp(escapedNeedle, 'gi'), (m) => `<mark>${m}</mark>`);
    } catch (_) {
      return safe;
    }
  }

  function renderTranscript(v) {
    const { esc } = window.App;
    const segments = Array.isArray(v.transcript?.segments) ? v.transcript.segments : [];
    const plain = String(v.transcript?.text || '');
    const needle = state.tsQuery || state.highlightText || '';

    if (!segments.length && !plain) {
      return `<div class="vb-empty">
        暂无逐字稿内容。你可以点击上方「上传本地视频转写」用本机 Whisper 提取，或手动粘贴口播字幕。
      </div>`;
    }
    const rows = segments.length
      ? segments.map((seg, i) => {
          const txt = String(seg.text || '');
          const hit = needle && txt.toLowerCase().includes(needle.toLowerCase());
          return `<div class="vb-ts-line ${hit ? 'hit' : ''}" data-ts-idx="${i}">
            <span class="vb-ts-time">${formatTsTime(seg.start)}</span>
            <span>${highlightEsc(txt, needle)}</span>
          </div>`;
        })
      : plain
          .split(/\n+/)
          .filter(Boolean)
          .map((line, i) => {
            const hit = needle && line.toLowerCase().includes(needle.toLowerCase());
            return `<div class="vb-ts-line ${hit ? 'hit' : ''}" data-ts-idx="${i}">
              <span class="vb-ts-time">#${i + 1}</span>
              <span>${highlightEsc(line, needle)}</span>
            </div>`;
          });
    return `<div class="vb-ts-box" id="vbTsBox">${rows.join('')}</div>`;
  }

  async function ensureVideoTools() {
    if (window.App.S.videoTools) return window.App.S.videoTools;
    try {
      window.App.S.videoTools = await window.App.api('/api/studio/video-tools');
      return window.App.S.videoTools;
    } catch (_) {
      return null;
    }
  }

  async function openToolsModal() {
    const vt = (await window.App.api('/api/studio/video-tools')) || {};
    window.App.S.videoTools = vt;
    const tools = vt.tools || {};
    const jobs = Array.isArray(vt.jobs) ? vt.jobs : [];
    const { esc } = window.App;

    const toolRow = (key, label, info) => {
      const ok = info && (info.available || info.ok);
      return `<div class="done-item">
        <div>
          <b>${esc(label)}</b>
          <div class="muted">${esc((info && (info.path || info.detail || info.error)) || (ok ? '就绪' : '未检测到'))}</div>
        </div>
        <span class="badge ${ok ? 'ok' : 'warn'}">${ok ? '可用' : '不可用'}</span>
      </div>`;
    };

    window.App.openModal(`
      <h2>本地转写与评论抓取工具状态</h2>
      <div class="form" style="margin-bottom:12px">
        ${toolRow('whisper', 'Whisper 本地语音转写', tools.whisper)}
        ${toolRow('sharextract', 'ShareXtract 视频解析下载', tools.sharextract)}
        ${toolRow('mediacrawler', 'MediaCrawler 评论采集', tools.mediacrawler)}
      </div>
      <div class="card form" style="margin-bottom:12px">
        <label class="vb-check">
          <input type="checkbox" id="vtAutoCheck" ${vt.auto_enabled ? 'checked' : ''}>
          新视频入库时自动排队补充逐字稿与样本评论
        </label>
        <div class="actions" style="margin-top:0">
          <button type="button" class="btn secondary sm" id="vtRetryBtn">重试待处理任务</button>
          <button type="button" class="btn secondary sm" id="vtImportCrawlerBtn">导入本地 Crawler 数据</button>
        </div>
      </div>
      ${jobs.length ? `<div class="vb-field"><label>最近队列任务 (${jobs.length})</label>
        <div class="modal-scroll">${jobs.slice(0, 12).map((j) => `<div class="done-item">
          <div><div>${esc(j.title || j.video_id || j.kind)}</div><div class="muted">${esc(j.stage || j.status || '')} ${j.error ? `· ${esc(j.error)}` : ''}</div></div>
          <span class="badge">${esc(j.status || '')}</span>
        </div>`).join('')}</div>
      </div>` : ''}
      <div class="actions"><button type="button" class="btn" id="closeVtModalBtn">关闭</button></div>
    `, true);

    document.getElementById('closeVtModalBtn')?.addEventListener('click', window.App.closeModal);
    document.getElementById('vtAutoCheck')?.addEventListener('change', async (ev) => {
      try {
        await window.App.api('/api/studio/video-tools/auto', 'POST', { enabled: Boolean(ev.target.checked) });
        window.App.toast('自动补料开关已更新');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });
    document.getElementById('vtRetryBtn')?.addEventListener('click', async () => {
      try {
        const res = await window.App.api('/api/studio/video-tools/retry', 'POST', {});
        window.App.toast(res.message || '已触发任务重试');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });
    document.getElementById('vtImportCrawlerBtn')?.addEventListener('click', async () => {
      try {
        const res = await window.App.api('/api/studio/video-tools/import-crawler', 'POST', {});
        await window.App.loadAll();
        window.App.toast(res.message || '已检查并导入爬虫缓存');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });
  }

  function openImportModal(attachVideo = null) {
    const { esc } = window.App;
    const hotVideos = (window.App.S.all?.track_hot?.videos) || [];
    window.App.openModal(`
      <h2>${attachVideo ? `为「${esc(window.App.shortText(attachVideo.title, 28))}」补充素材` : '导入视频进行深度拆解'}</h2>
      ${!attachVideo ? `<form id="vbImportLinkForm" class="card vb-form" style="margin-bottom:12px">
        <div style="font-weight:700">方式 1：粘贴抖音分享链接或口令</div>
        <div class="vb-field"><label>链接或分享文案 *</label>
          <input class="vb-input" name="url" required placeholder="https://v.douyin.com/... 或完整分享文案">
        </div>
        <div class="vb-form-row">
          <div class="vb-field"><label>自定义标题（可选）</label><input class="vb-input" name="title" placeholder="自动识别或手动补充"></div>
          <div class="vb-field"><label>作者名称（可选）</label><input class="vb-input" name="author" placeholder="博主名"></div>
        </div>
        <div class="actions" style="margin-top:0"><button type="submit" class="vb-btn">导入链接并拆解</button></div>
      </form>` : ''}

      <form id="vbUploadMediaForm" class="card vb-form" style="margin-bottom:12px">
        <div style="font-weight:700">${attachVideo ? '上传本地视频 / 音频跑 Whisper 语音转写' : '方式 2：上传本地视频或音频（MP4 / MOV / MP3 / M4A）'}</div>
        <p class="vb-muted" style="margin:0">通过本地 ffmpeg 与 Whisper 离线提取口播逐字稿，再按当前 IP 人设生成结构分析与延伸选题。</p>
        <input type="file" id="vbMediaFile" accept=".mp4,.mov,.m4a,.mp3,.wav,.aac,.mkv,.webm" class="vb-input" required>
        <div class="vb-form-row">
          <div class="vb-field"><label>语言</label>
            <select class="vb-select" name="language"><option value="zh" selected>中文 (zh)</option><option value="en">英文 (en)</option></select>
          </div>
          ${!attachVideo ? `<div class="vb-field"><label>作品标题（默认文件名）</label><input class="vb-input" name="title" placeholder="可选"></div>` : '<div class="vb-field"><label>目标视频</label><input class="vb-input" disabled value="关联到当前视频"></div>'}
        </div>
        <label class="vb-check"><input type="checkbox" name="auto_analyze" checked> 转写完成后自动运行 AI 拆解与延伸选题</label>
        <div id="vbUploadStatus"></div>
        <div class="actions" style="margin-top:0"><button type="submit" class="vb-btn">上传并转写</button></div>
      </form>

      ${!attachVideo && hotVideos.length ? `<div class="card vb-form">
        <div style="font-weight:700">方式 3：从「赛道热点」已搜视频直接导入 (${hotVideos.length})</div>
        <div class="vb-modal-scroll" style="max-height:180px">
          ${hotVideos.slice(0, 10).map((hv) => `<div class="done-item">
            <div style="min-width:0"><div>${esc(hv.title || '')}</div><div class="muted">${esc(hv.author || '')} · 赞 ${window.App.fmtNum(hv.likes)}</div></div>
            <button type="button" class="btn sm secondary" data-pick-hot="${esc(hv.video_id || hv.id)}">导入</button>
          </div>`).join('')}
        </div>
      </div>` : ''}

      <div class="actions"><button type="button" class="btn secondary" id="closeVbImpBtn">关闭</button></div>
    `, true);

    document.getElementById('closeVbImpBtn')?.addEventListener('click', window.App.closeModal);

    document.getElementById('vbImportLinkForm')?.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      try {
        const res = await window.App.api('/api/studio/breakdown/import-link', 'POST', {
          url: String(fd.get('url') || '').trim(),
          title: String(fd.get('title') || '').trim(),
          author: String(fd.get('author') || '').trim(),
        });
        window.App.closeModal();
        if (res.video_id) state.selectedId = res.video_id;
        await window.App.loadAll();
        window.App.toast(res.message || '链接已导入拆解队列');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });

    document.getElementById('vbUploadMediaForm')?.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fileInput = document.getElementById('vbMediaFile');
      const file = fileInput?.files?.[0];
      if (!file) return;
      const fd = new FormData(ev.currentTarget);
      const statusBox = document.getElementById('vbUploadStatus');
      statusBox.innerHTML = '<div class="banner">正在上传并调用本地 Whisper 转写，视频较长时可能需要数十秒，请耐心等待…</div>';
      const params = new URLSearchParams({
        filename: file.name,
        language: String(fd.get('language') || 'zh'),
        auto_analyze: fd.get('auto_analyze') ? '1' : '0',
      });
      if (attachVideo?.id) params.set('video_id', attachVideo.id);
      const customTitle = String(fd.get('title') || '').trim();
      if (customTitle) params.set('title', customTitle);
      try {
        const res = await fetch(`/api/studio/breakdown/upload-media?${params.toString()}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream' },
          body: file,
        });
        const data = await res.json();
        if (!res.ok || data.ok === false) throw new Error(data.error || '上传转写失败');
        window.App.closeModal();
        if (data.video_id) state.selectedId = data.video_id;
        await window.App.loadAll();
        window.App.toast(data.message || '本地媒体转写完成');
      } catch (err) {
        statusBox.innerHTML = `<div class="banner err">${esc(err.message)}</div>`;
      }
    });

    document.querySelectorAll('[data-pick-hot]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          const res = await window.App.api('/api/studio/breakdown/import-track-hot', 'POST', {
            video_id: btn.dataset.pickHot,
          });
          window.App.closeModal();
          if (res.video_id) state.selectedId = res.video_id;
          await window.App.loadAll();
          window.App.toast('已导入并选中');
        } catch (err) {
          window.App.toast(err.message, 'err');
        }
      });
    });
  }

  function openTranscriptEditModal(v) {
    const { esc } = window.App;
    window.App.openModal(`
      <h2>手动补充字幕与视频数据：${esc(window.App.shortText(v.title, 26))}</h2>
      <form id="vbEditMatForm" class="vb-form">
        <div class="vb-form-row">
          <div class="vb-field"><label>标题</label><input class="vb-input" name="title" value="${esc(v.title || '')}"></div>
          <div class="vb-field"><label>作者</label><input class="vb-input" name="author" value="${esc(v.author || '')}"></div>
        </div>
        <div class="vb-form-row">
          <div class="vb-field"><label>点赞数</label><input type="number" class="vb-input" name="likes" value="${v.likes ?? ''}"></div>
          <div class="vb-field"><label>评论数</label><input type="number" class="vb-input" name="comments" value="${v.comments ?? ''}"></div>
        </div>
        <div class="vb-field"><label>口播逐字稿正文</label>
          <textarea class="vb-textarea" name="transcript_text" rows="6" placeholder="粘贴口播原文或逐字稿…">${esc(v.transcript?.text || '')}</textarea>
        </div>
        <div class="actions">
          <button type="button" class="btn secondary" id="openUploadAttachBtn">改用本地视频转写</button>
          <span class="sp"></span>
          <button type="button" class="btn secondary" id="cancelVbMatBtn">取消</button>
          <button type="submit" class="btn">保存素材</button>
        </div>
      </form>
    `, true);

    document.getElementById('cancelVbMatBtn')?.addEventListener('click', window.App.closeModal);
    document.getElementById('openUploadAttachBtn')?.addEventListener('click', () => openImportModal(v));
    document.getElementById('vbEditMatForm')?.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.currentTarget);
      try {
        await window.App.api('/api/studio/breakdown/meta', 'POST', {
          video_id: v.id,
          title: String(fd.get('title') || '').trim(),
          author: String(fd.get('author') || '').trim(),
          likes: fd.get('likes') !== '' ? Number(fd.get('likes')) : undefined,
          comments: fd.get('comments') !== '' ? Number(fd.get('comments')) : undefined,
        });
        const tsText = String(fd.get('transcript_text') || '').trim();
        if (tsText !== String(v.transcript?.text || '').trim()) {
          await window.App.api('/api/studio/breakdown/transcript', 'POST', {
            video_id: v.id,
            text: tsText,
          });
        }
        window.App.closeModal();
        await window.App.loadAll();
        window.App.toast('素材已保存');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });
  }

  function openAllCommentsModal(v) {
    const { esc, fmtNum } = window.App;
    const all = (v.comment_insights?.all_samples) || (v.comment_insights?.top_comments) || (v.comments_sample) || [];
    window.App.openModal(`
      <h2>样本评论全览 (${all.length} 条)</h2>
      <div class="vb-modal-scroll">
        ${all.length ? all.map((c) => `<div class="vb-comment">
          <div class="vb-comment-text">${esc(c.text || '')}</div>
          <div class="vb-comment-foot"><span>${esc(c.user || '观众')}</span><span>赞 ${fmtNum(c.likes)}</span></div>
        </div>`).join('') : '<div class="vb-empty">暂无样本评论，可点击「挖评论痛点」通过 MediaCrawler 补抓。</div>'}
      </div>
      <div class="actions"><button type="button" class="btn" id="closeAllCmtsBtn">关闭</button></div>
    `, true);
    document.getElementById('closeAllCmtsBtn')?.addEventListener('click', window.App.closeModal);
  }

  function renderCenter(v) {
    const { esc, fmtNum, fmtDur, fmtPct } = window.App;
    if (!v) {
      return `<div class="vb-card"><div class="vb-empty">请从左侧选择一条视频，或点击右上角「+ 导入视频」开始拆解。</div></div>`;
    }
    const sb = statusBadge(v.status);
    const report = v.report || {};
    const segments = Array.isArray(report.structure) ? report.structure : [];
    const takeaways = Array.isArray(report.takeaways) ? report.takeaways : [];
    const hookText = report.hook?.text || report.hook_text || v.hook || '';
    const hookNote = report.hook?.note || report.hook_reason || '';
    const isConfirmingDel = state.confirmRemoveId === String(v.id);

    return `
      ${v.status === 'stale' ? `<div class="vb-banner warn">
        <span>当前 IP 人设或关键词已修改，这份拆解结果与最新定位不一致。</span>
        <button type="button" class="vb-btn sm" id="vbReanalyzeBannerBtn">按新人设重算</button>
      </div>` : ''}
      <div class="vb-card">
        <div class="vb-card-head">
          <div class="vb-meta-row">
            <span class="vb-badge ${sb.cls}">${esc(sb.text)}</span>
            <span class="vb-badge ${v.source_type === 'standalone' ? 'standalone' : 'creator'}">${v.source_type === 'standalone' ? '手动导入' : '对标采集'}</span>
            ${v.author ? `<span>博主：<b>${esc(v.author)}</b></span>` : ''}
            ${v.category ? `<span class="vb-badge">${esc(v.category)}</span>` : ''}
          </div>
          ${v.url ? `<a class="text-btn" href="${esc(v.url)}" target="_blank" rel="noopener">原视频 ↗</a>` : ''}
        </div>
        <h2 class="vb-video-title">${esc(v.title || '未命名视频')}</h2>
        <div class="vb-metrics">
          <div class="vb-metric"><b class="num">${fmtNum(v.likes)}</b><small>点赞</small></div>
          <div class="vb-metric"><b class="num">${fmtNum(v.comments)}</b><small>评论</small></div>
          <div class="vb-metric"><b class="num">${fmtNum(v.collects ?? v.fav)}</b><small>收藏</small></div>
          <div class="vb-metric"><b class="num">${v.views ? fmtNum(v.views) : fmtDur(v.duration_s)}</b><small>${v.views ? `播放 / 完播 ${fmtPct(v.finish_rate)}` : '视频时长'}</small></div>
        </div>
        <div class="vb-actions">
          <button type="button" class="vb-btn sm" id="vbAnalyzeBtn" ${state.busyId === String(v.id) ? 'disabled' : ''}>${state.busyId === String(v.id) ? '拆解中…' : (report.summary ? '按当前 IP 重算拆解' : 'AI 生成深度拆解')}</button>
          <button type="button" class="vb-btn sm secondary" id="vbEditMatBtn">补充字幕 / 数据</button>
          <button type="button" class="vb-btn sm secondary" id="vbFetchPubBtn">补抓公开数据</button>
          <button type="button" class="vb-btn sm secondary" id="vbCrawlCmtBtn">挖评论痛点</button>
          ${isConfirmingDel
            ? `<button type="button" class="vb-btn sm danger" id="vbConfirmRemoveBtn">确认移除？</button><button type="button" class="vb-btn sm secondary" id="vbCancelRemoveBtn">取消</button>`
            : `<button type="button" class="vb-btn sm danger" id="vbAskRemoveBtn">移除</button>`}
        </div>
      </div>

      <div class="vb-card">
        <div class="vb-card-head"><h3 class="vb-card-title">开头 3 秒钩子与全片结构</h3></div>
        ${hookText ? `<div class="vb-hook-box">
          <button type="button" class="vb-hook-quote" data-jump-quote="${esc(hookText)}" title="点击在下方逐字稿中高亮定位">“${esc(hookText)}”</button>
          ${hookNote ? `<div class="vb-muted">${esc(hookNote)}</div>` : ''}
        </div>` : '<div class="vb-limit">尚未提炼开头钩子，请先点击「AI 生成深度拆解」。</div>'}
        ${report.summary ? `<p class="vb-summary-text">${esc(report.summary)}</p>` : ''}
        ${segments.length ? `
          <div class="vb-bar">${segments.map((_, idx) => `<span style="background:${SEG_COLORS[idx % SEG_COLORS.length]}"></span>`).join('')}</div>
          <div class="vb-seg-list">
            ${segments.map((seg, idx) => `<div class="vb-seg">
              <div class="vb-seg-top">
                <span class="vb-seg-label"><i class="vb-seg-dot" style="background:${SEG_COLORS[idx % SEG_COLORS.length]}"></i>${esc(seg.label || seg.phase || `第${idx + 1}段`)}</span>
                <span class="vb-muted">${esc(seg.time_range || seg.duration || '')}</span>
              </div>
              <button type="button" class="vb-quote-btn" data-jump-quote="${esc(seg.quote || seg.summary || '')}">${esc(seg.summary || seg.what || '')}${seg.quote ? `（原句：“${esc(seg.quote)}”）` : ''}</button>
            </div>`).join('')}
          </div>
        ` : ''}
      </div>

      <div class="vb-card">
        <div class="vb-card-head"><h3 class="vb-card-title">可复用拍法与脚本要点</h3></div>
        ${takeaways.length ? `<div class="vb-takeaway-list">
          ${takeaways.map((tk) => `<div class="vb-takeaway">
            <div class="vb-takeaway-head"><span class="vb-takeaway-point">${esc(tk.point || tk.title || '要点')}</span></div>
            <p class="vb-takeaway-how">${esc(tk.how || tk.detail || '')}</p>
            ${tk.quote ? `<button type="button" class="vb-takeaway-quote" data-jump-quote="${esc(tk.quote)}">原声出处：${esc(tk.quote)}</button>` : ''}
          </div>`).join('')}
        </div>` : '<div class="vb-limit">AI 拆解完成后，这里会提炼可直接抄作业的结构模板与节奏规律（全部对应左侧逐字稿原句）。</div>'}
      </div>

      <div class="vb-card">
        <div class="vb-card-head">
          <h3 class="vb-card-title">完整口播逐字稿</h3>
          <div class="vb-ts-tools">
            <input class="vb-input" id="vbTsSearchInp" value="${esc(state.tsQuery)}" placeholder="检索原声关键词…">
            ${state.highlightText ? `<button type="button" class="vb-btn sm secondary" id="vbClearHiBtn">清除定位高亮</button>` : ''}
            <button type="button" class="vb-btn sm secondary" id="vbCopyTsBtn">复制全文</button>
          </div>
        </div>
        ${renderTranscript(v)}
      </div>
    `;
  }

  function renderRight(v) {
    const { esc, fmtNum } = window.App;
    if (!v) {
      return '<div class="vb-card"><div class="vb-empty">右侧将展示观众评论痛点与基于本片延伸的同款选题。</div></div>';
    }
    const ci = v.comment_insights || {};
    const topComments = Array.isArray(ci.top_comments) ? ci.top_comments : [];
    const repeated = Array.isArray(ci.repeated_questions) ? ci.repeated_questions : (Array.isArray(ci.questions) ? ci.questions : []);
    const facets = Array.isArray(ci.facet_counts) ? ci.facet_counts : [];
    const ideas = Array.isArray(v.report?.ideas) ? v.report.ideas : (Array.isArray(v.ideas) ? v.ideas : []);
    const activeComments = state.commentTab === 'repeated' ? repeated : topComments;

    return `
      <div class="vb-card">
        <div class="vb-card-head">
          <h3 class="vb-card-title">评论区观众画像 (${fmtNum(ci.total_samples ?? v.comment_sample_count ?? topComments.length)} 条)</h3>
          <button type="button" class="text-btn" id="vbAllCmtsBtn">全部样本</button>
        </div>
        ${window.App.renderIntentBar(ci.intent_breakdown)}
        ${facets.length ? `<div class="row" style="flex-wrap:wrap;gap:5px">${facets.slice(0, 6).map((f) => `<span class="badge">${esc(f.label || f.facet)} ${f.count}</span>`).join('')}</div>` : ''}
        <div class="vb-subtabs">
          <button type="button" class="vb-chip ${state.commentTab === 'top' ? 'on' : ''}" data-vb-ctab="top">高赞评论 (${topComments.length})</button>
          <button type="button" class="vb-chip ${state.commentTab === 'repeated' ? 'on' : ''}" data-vb-ctab="repeated">高频追问 (${repeated.length})</button>
        </div>
        <div class="vb-comment-list">
          ${activeComments.length ? activeComments.slice(0, 6).map((c) => `<div class="vb-comment">
            <div class="vb-comment-text">${esc(c.question || c.text || '')}</div>
            <div class="vb-comment-foot"><span>${esc(c.user || (c.count ? `${c.count} 人同类提问` : '评论样本'))}</span>${c.likes != null ? `<span>赞 ${fmtNum(c.likes)}</span>` : ''}</div>
          </div>`).join('') : '<div class="vb-muted">暂无对应维度样本，可点击「挖评论痛点」抓取更多真实观众留言。</div>'}
        </div>
      </div>

      <div class="vb-card">
        <div class="vb-card-head">
          <h3 class="vb-card-title">延伸同款选题（适配当前 IP）</h3>
          <span class="vb-badge">${ideas.length} 条</span>
        </div>
        <div class="vb-idea-list">
          ${ideas.length ? ideas.map((idea, idx) => `<div class="vb-idea ${idea.saved ? 'saved' : ''}">
            <div class="vb-idea-title">${esc(idea.title || `延伸选题 ${idx + 1}`)}</div>
            ${idea.hook ? `<div class="vb-idea-field"><b>开场切入：</b>${esc(idea.hook)}</div>` : ''}
            ${idea.angle ? `<div class="vb-idea-field"><b>拍法角度：</b>${esc(idea.angle)}</div>` : ''}
            ${Array.isArray(idea.outline) && idea.outline.length ? `<ol class="vb-idea-outline">${idea.outline.map((step) => `<li>${esc(step)}</li>`).join('')}</ol>` : ''}
            ${idea.warning ? `<div class="vb-idea-warn">${esc(idea.warning)}</div>` : ''}
            <div class="vb-idea-actions">
              <button type="button" class="vb-btn sm" data-save-idea="${idx}">+ 加入选题库</button>
            </div>
          </div>`).join('') : '<div class="vb-limit">运行「AI 生成深度拆解」后，将结合当前 15 项 IP 人设与真实评论痛点生成可直接开拍的延伸选题。</div>'}
        </div>
      </div>
    `;
  }

  function render(host, requestedVid = '') {
    if (!host) return;
    const { esc } = window.App;
    const vb = getVbData();
    const allVideos = Array.isArray(vb.videos) ? vb.videos : [];
    const persona = (window.App.S.all && window.App.S.all.persona) || {};

    if (requestedVid && allVideos.some((x) => String(x.id) === String(requestedVid))) {
      state.selectedId = String(requestedVid);
    }
    const filtered = allVideos.filter(matchFilter);
    if (!filtered.some((x) => String(x.id) === String(state.selectedId))) {
      state.selectedId = filtered[0] ? String(filtered[0].id) : (allVideos[0] ? String(allVideos[0].id) : '');
    }
    const selected = allVideos.find((x) => String(x.id) === String(state.selectedId)) || null;
    ensureVideoTools();

    host.innerHTML = `
      <div class="vb-shell">
        <header class="vb-head">
          <div class="vb-title-group">
            <h1 class="vb-title">视频拆解工作台</h1>
            <span class="vb-sub">共 ${allVideos.length} 条可拆解作品 · 当前按「${esc(persona['IP名称'] || '默认 IP')}」口吻生成延伸选题</span>
          </div>
          <div class="vb-head-actions">
            <button type="button" class="vb-btn secondary" id="vbToolsBtn">本地转写与爬虫工具</button>
            <button type="button" class="vb-btn" id="vbImportBtn">+ 导入视频 / 上传本地文件</button>
          </div>
        </header>
        ${window.App.S.grab?.running ? `<div class="vb-job-bar"><span>后台任务运行中：${esc(window.App.S.grab.name || '正在处理')}…</span><span class="badge info">自动刷新</span></div>` : ''}
        <div class="vb-cols">
          <section class="vb-pane vb-left">
            <input class="vb-input" id="vbListSearch" value="${esc(state.search)}" placeholder="筛选标题或作者…">
            <div class="vb-filter-row">
              ${[
                ['all', '全部'],
                ['ready', '已拆解'],
                ['pending', '待处理'],
                ['standalone', '导入'],
              ].map(([id, lb]) => `<button type="button" class="vb-chip ${state.filter === id ? 'on' : ''}" data-vb-filter="${id}">${lb}</button>`).join('')}
            </div>
            <div class="vb-list">
              ${filtered.length ? filtered.map((item) => {
                const sb = statusBadge(item.status);
                const on = selected && String(selected.id) === String(item.id);
                return `<button type="button" class="vb-item ${on ? 'on' : ''}" data-vb-id="${esc(item.id)}">
                  <div class="vb-item-tags">
                    <span class="vb-badge ${sb.cls}">${esc(sb.text)}</span>
                    ${item.source_type === 'standalone' ? '<span class="vb-badge standalone">导入</span>' : ''}
                  </div>
                  <div class="vb-item-title">${esc(item.title || '未命名视频')}</div>
                  <div class="vb-item-meta">${esc(item.author || '未知')} · 赞 ${window.App.fmtNum(item.likes)}</div>
                </button>`;
              }).join('') : '<div class="vb-empty">没有匹配的视频，可清空筛选或点击右上角导入。</div>'}
            </div>
            <div class="vb-list-foot"><span>显示 ${filtered.length} / ${allVideos.length}</span><b>点击切换右侧拆解</b></div>
          </section>
          <section class="vb-pane vb-center">${renderCenter(selected)}</section>
          <section class="vb-pane vb-right">${renderRight(selected)}</section>
        </div>
      </div>
    `;

    bindEvents(host, selected);
  }

  function bindEvents(host, selected) {
    host.querySelector('#vbToolsBtn')?.addEventListener('click', openToolsModal);
    host.querySelector('#vbImportBtn')?.addEventListener('click', () => openImportModal(null));

    host.querySelector('#vbListSearch')?.addEventListener('input', (ev) => {
      state.search = ev.target.value;
      render(host);
    });
    host.querySelectorAll('[data-vb-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.filter = btn.dataset.vbFilter;
        render(host);
      });
    });
    host.querySelectorAll('[data-vb-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedId = btn.dataset.vbId;
        state.confirmRemoveId = '';
        state.highlightText = '';
        render(host);
      });
    });

    if (!selected) return;

    const triggerAnalyze = async () => {
      state.busyId = String(selected.id);
      render(host);
      try {
        const res = await window.App.api('/api/studio/breakdown/analyze', 'POST', { video_id: selected.id });
        if (res.running) {
          window.App.pollGrab('AI 视频拆解');
        } else {
          await window.App.loadAll();
          window.App.toast(res.message || '拆解完成');
        }
      } catch (err) {
        window.App.toast(err.message, 'err');
      } finally {
        state.busyId = '';
        render(host);
      }
    };

    host.querySelector('#vbAnalyzeBtn')?.addEventListener('click', triggerAnalyze);
    host.querySelector('#vbReanalyzeBannerBtn')?.addEventListener('click', triggerAnalyze);
    host.querySelector('#vbEditMatBtn')?.addEventListener('click', () => openTranscriptEditModal(selected));
    host.querySelector('#vbFetchPubBtn')?.addEventListener('click', async () => {
      try {
        const res = await window.App.api('/api/studio/breakdown/fetch-public', 'POST', { video_id: selected.id });
        await window.App.loadAll();
        window.App.toast(res.message || '已补抓公开数据');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });
    host.querySelector('#vbCrawlCmtBtn')?.addEventListener('click', async () => {
      try {
        const res = await window.App.api('/api/studio/video-tools/crawl', 'POST', { video_id: selected.id });
        if (res.running) window.App.pollGrab('抓取评论样本');
        else {
          await window.App.loadAll();
          window.App.toast(res.message || '已启动评论补充');
        }
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });

    host.querySelector('#vbAskRemoveBtn')?.addEventListener('click', () => {
      state.confirmRemoveId = String(selected.id);
      render(host);
    });
    host.querySelector('#vbCancelRemoveBtn')?.addEventListener('click', () => {
      state.confirmRemoveId = '';
      render(host);
    });
    host.querySelector('#vbConfirmRemoveBtn')?.addEventListener('click', async () => {
      try {
        await window.App.api('/api/studio/breakdown/remove', 'POST', { video_id: selected.id });
        state.confirmRemoveId = '';
        state.selectedId = '';
        await window.App.loadAll();
        window.App.toast('已从拆解台移除');
      } catch (err) {
        window.App.toast(err.message, 'err');
      }
    });

    host.querySelectorAll('[data-jump-quote]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.highlightText = btn.dataset.jumpQuote || '';
        render(host);
        setTimeout(() => {
          document.querySelector('#vbTsBox .vb-ts-line.hit')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }, 30);
      });
    });

    host.querySelector('#vbTsSearchInp')?.addEventListener('input', (ev) => {
      state.tsQuery = ev.target.value;
      render(host);
    });
    host.querySelector('#vbClearHiBtn')?.addEventListener('click', () => {
      state.highlightText = '';
      render(host);
    });
    host.querySelector('#vbCopyTsBtn')?.addEventListener('click', async () => {
      const txt = String(selected.transcript?.text || '');
      if (!txt) return;
      try {
        await navigator.clipboard.writeText(txt);
        window.App.toast('已复制完整逐字稿');
      } catch (_) {
        window.App.toast('请手动全选复制逐字稿', 'warn');
      }
    });

    host.querySelectorAll('[data-vb-ctab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.commentTab = btn.dataset.vbCtab;
        render(host);
      });
    });
    host.querySelector('#vbAllCmtsBtn')?.addEventListener('click', () => openAllCommentsModal(selected));

    const ideas = Array.isArray(selected.report?.ideas) ? selected.report.ideas : (Array.isArray(selected.ideas) ? selected.ideas : []);
    host.querySelectorAll('[data-save-idea]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const idx = Number(btn.dataset.saveIdea);
        const idea = ideas[idx];
        if (!idea) return;
        try {
          await window.App.api('/api/studio/topics/store', 'POST', {
            video_id: selected.id,
            items: [{
              title: idea.title || '',
              hook: idea.hook || '',
              angle: idea.angle || '',
              outline: idea.outline || [],
            }],
          });
          await window.App.loadAll();
          window.App.toast('延伸选题已存入选题库');
        } catch (err) {
          window.App.toast(err.message, 'err');
        }
      });
    });
  }

  window.BreakdownModule = { render };
})();
