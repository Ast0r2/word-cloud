/* 课堂快问 — teacher dashboard. Vanilla JS + locally vendored ECharts. */
(function () {
  'use strict';

  const bootNode = document.getElementById('adminBoot');
  const boot = bootNode ? JSON.parse(bootNode.textContent) : {};

  const KIND_LABELS = { text: '开放文本', single: '单选', multiple: '多选' };
  const KIND_SENTENCE = {
    text: '开放文本',
    single: '单选题',
    multiple: '多选题'
  };
  const OPTION_TONES = ['#1d5a4e', '#df6c53', '#d8a23f', '#5d7a95', '#7e9c78', '#8a6a5d', '#4d7c82', '#bf836a', '#9a8cb2', '#668b5c'];
  const CHART_COLORS = ['#1d5a4e', '#df6c53', '#d8a23f', '#5d7a95', '#7e9c78', '#8a6a5d', '#4d7c82', '#bf836a', '#9a8cb2', '#668b5c'];
  const CLOUD_COLORS = { high: '#0e4a40', medium: '#d85d47', low: '#5b7992' };
  const FONT_STACK = '"Aptos", "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif';
  const CJK_FONT_STACK = '"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", sans-serif';
  const MIN_OPTIONS = Number(boot.min_options) || 2;
  const MAX_OPTIONS = Number(boot.max_options) || 10;
  const MAX_QUESTION = Number(boot.max_question_length) || 300;
  const MIN_BOXES = Number(boot.min_text_boxes) || 1;
  const MAX_BOXES = Number(boot.max_text_boxes) || 5;
  const POLL_INTERVAL_MS = 2500;
  const LIST_POLL_EVERY = 3;

  const workspace = document.getElementById('workspace');
  const surveyListEl = document.getElementById('surveyList');
  const surveyCountEl = document.getElementById('surveyCount');
  const newSurveyBtn = document.getElementById('newSurveyBtn');
  const logoutBtn = document.getElementById('logoutBtn');
  const toastRegion = document.getElementById('toastRegion');
  const confirmDialog = document.getElementById('confirmDialog');
  const confirmTitle = document.getElementById('confirmTitle');
  const confirmMessage = document.getElementById('confirmMessage');
  const confirmOk = document.getElementById('confirmOk');
  const confirmCancel = document.getElementById('confirmCancel');

  const state = {
    surveys: [],
    view: 'loading',
    selectedId: null,
    lastDetailId: null,
    detail: null,
    detailRevision: null,
    generated: 0,
    activeBox: 0,
    charts: { choice: null, cloud: null },
    createDraft: null,
    createKind: 'text',
    createBoxCount: 1,
    pollTimer: null,
    pollBusy: false,
    tick: 0,
    sessionExpired: false,
    statusBusy: false,
    deleting: false
  };

  let confirmResolver = null;
  let resizeTimer = null;

  // ------------------------------------------------------------------
  // Small utilities
  // ------------------------------------------------------------------
  function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function parseDate(iso) {
    if (!iso) return null;
    const date = new Date(iso);
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function fmtDay(iso) {
    const date = parseDate(iso);
    if (!date) return '';
    const parts = new Intl.DateTimeFormat('zh-CN', { month: 'numeric', day: 'numeric' }).formatToParts(date);
    const month = parts.find((part) => part.type === 'month');
    const day = parts.find((part) => part.type === 'day');
    return month && day ? `${Number(month.value)}月${Number(day.value)}日` : parts.map((p) => p.value).join('');
  }

  const clockFormatter = new Intl.DateTimeFormat('zh-CN', {
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'
  });
  const shortClockFormatter = new Intl.DateTimeFormat('zh-CN', {
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  });

  function fmtClock(iso, withSeconds) {
    const date = parseDate(iso);
    if (!date) return '';
    return (withSeconds ? clockFormatter : shortClockFormatter).format(date);
  }

  function fmtListDate(iso) {
    if (!iso) return '';
    return `${fmtDay(iso)} ${fmtClock(iso, false)}`;
  }

  function fmtPercent(percent) {
    const value = Number(percent) || 0;
    return Number.isInteger(value) ? `${value}%` : `${value.toFixed(1)}%`;
  }

  function formatNumber(value) {
    return new Intl.NumberFormat('zh-CN').format(Number(value) || 0);
  }

  function letterFor(index) {
    return String.fromCharCode(65 + index);
  }

  // ------------------------------------------------------------------
  // API wrapper, session handling, toast and confirm dialog
  // ------------------------------------------------------------------
  class RequestError extends Error {
    constructor(message, options) {
      super(message);
      this.name = 'RequestError';
      const opts = options || {};
      this.status = opts.status || 0;
      this.fields = opts.fields || null;
      this.code = opts.code || null;
      this.sessionExpired = Boolean(opts.sessionExpired);
    }
  }

  async function api(url, options) {
    const opts = options || {};
    const method = opts.method || 'GET';
    const requestOptions = {
      method,
      headers: { 'Accept': 'application/json' },
      cache: 'no-store',
      credentials: 'same-origin'
    };
    if (method !== 'GET') requestOptions.headers['X-Requested-With'] = 'classroom-admin';
    if (opts.body !== undefined) {
      requestOptions.headers['Content-Type'] = 'application/json';
      requestOptions.body = JSON.stringify(opts.body);
    }

    let response;
    try {
      response = await fetch(url, requestOptions);
    } catch (error) {
      throw new RequestError('网络连接中断，请检查网络后重试。');
    }

    let data = null;
    if ((response.headers.get('content-type') || '').includes('application/json')) {
      try {
        data = await response.json();
      } catch (error) {
        data = null;
      }
    }

    if (!response.ok) {
      if (response.status === 401) {
        handleSessionExpired();
      }
      throw new RequestError(
        (data && data.error) || (response.status === 401 ? '登录已失效，请重新打开 /admin 并输入发布口令。' : `请求失败（${response.status}）`),
        {
          status: response.status,
          fields: data && data.fields,
          code: data && data.code,
          sessionExpired: response.status === 401
        }
      );
    }
    return data || {};
  }

  function showToast(message, tone) {
    if (!toastRegion || !message) return;
    const node = document.createElement('div');
    node.className = `toast toast-${tone || 'info'}`;
    node.textContent = message;
    toastRegion.appendChild(node);
    window.requestAnimationFrame(() => node.classList.add('is-visible'));
    window.setTimeout(() => {
      node.classList.remove('is-visible');
      window.setTimeout(() => node.remove(), 250);
    }, tone === 'error' ? 4600 : 3000);
  }

  function reportError(error, fallback) {
    if (!error || error.sessionExpired) return;
    showToast(error.message || fallback || '操作没有成功，请稍后再试。', 'error');
  }

  function finishConfirm(result) {
    if (confirmDialog.open) confirmDialog.close();
    const resolver = confirmResolver;
    confirmResolver = null;
    if (resolver) resolver(result);
  }

  function askConfirm(options) {
    confirmTitle.textContent = options.title || '请确认';
    confirmMessage.textContent = options.message || '';
    confirmOk.textContent = options.confirmLabel || '确认';
    confirmOk.className = 'btn btn-danger';
    if (!confirmDialog.open) confirmDialog.showModal();
    return new Promise((resolve) => {
      confirmResolver = resolve;
    });
  }

  confirmOk.addEventListener('click', () => finishConfirm(true));
  confirmCancel.addEventListener('click', () => finishConfirm(false));
  confirmDialog.addEventListener('cancel', (event) => {
    event.preventDefault();
    finishConfirm(false);
  });
  confirmDialog.addEventListener('click', (event) => {
    if (event.target === confirmDialog) finishConfirm(false);
  });

  // ------------------------------------------------------------------
  // Session and fatal states
  // ------------------------------------------------------------------
  function handleSessionExpired() {
    if (state.sessionExpired) return;
    state.sessionExpired = true;
    state.generated += 1;
    state.view = 'locked';
    state.selectedId = null;
    state.detail = null;
    disposeCharts();
    if (state.pollTimer) {
      window.clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    surveyListEl.innerHTML = '';
    surveyCountEl.textContent = '0';
    newSurveyBtn.disabled = true;
    logoutBtn.disabled = true;
    workspace.innerHTML = `
      <section class="state-card state-card-lock">
        <div class="state-glyph" aria-hidden="true">
          <svg viewBox="0 0 64 64"><circle cx="32" cy="32" r="26" fill="none" stroke="currentColor" stroke-width="2.4"/><rect x="22" y="30" width="20" height="16" rx="4" fill="none" stroke="currentColor" stroke-width="2.6"/><path d="M26 30v-4.5a6 6 0 0 1 12 0V30" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>
        </div>
        <p class="eyebrow">SESSION ENDED</p>
        <h1>发布端需要重新进入</h1>
        <p>登录状态已失效。请重新打开 <code>/admin</code>，输入环境变量 <code>ADMIN_KEY</code> 对应的发布口令。</p>
        <p class="state-small">出于安全考虑，本页不会显示口令。学生填写页不受影响。</p>
        <a class="btn btn-primary" href="/admin">重新进入发布端</a>
      </section>`;
  }

  function renderErrorView(title, message, retryLabel, retryAction) {
    state.view = 'error';
    disposeCharts();
    workspace.innerHTML = `
      <section class="state-card">
        <div class="state-glyph" aria-hidden="true">
          <svg viewBox="0 0 64 64"><circle cx="32" cy="32" r="26" fill="none" stroke="currentColor" stroke-width="2.4"/><path d="M32 19v18" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round"/><circle cx="32" cy="44" r="2.1" fill="currentColor"/></svg>
        </div>
        <p class="eyebrow">SOMETHING WENT WRONG</p>
        <h1>${escapeHtml(title)}</h1>
        <p>${escapeHtml(message)}</p>
        <button type="button" class="btn btn-primary" id="retryStateBtn">${escapeHtml(retryLabel || '重试')}</button>
      </section>`;
    const retryBtn = document.getElementById('retryStateBtn');
    if (retryBtn) {
      retryBtn.addEventListener('click', () => {
        if (typeof retryAction === 'function') retryAction();
        else window.location.reload();
      });
    }
  }

  // ------------------------------------------------------------------
  // Charts
  // ------------------------------------------------------------------
  function disposeCharts() {
    Object.keys(state.charts).forEach((key) => {
      const chart = state.charts[key];
      if (chart) {
        try { chart.dispose(); } catch (error) { /* instance already gone */ }
      }
      state.charts[key] = null;
    });
  }

  function getChart(key, element) {
    if (!window.echarts || !element) return null;
    const existing = state.charts[key];
    if (existing && existing.getDom && existing.getDom() === element && document.body.contains(element)) {
      return existing;
    }
    if (existing) {
      try { existing.dispose(); } catch (error) { /* ignore */ }
      state.charts[key] = null;
    }
    try {
      const chart = window.echarts.init(element, null, { renderer: 'canvas' });
      state.charts[key] = chart;
      return chart;
    } catch (error) {
      console.error('ECharts init failed', error);
      return null;
    }
  }

  function chartTooltip() {
    return {
      trigger: 'item',
      confine: true,
      backgroundColor: '#173a32',
      borderWidth: 0,
      padding: [10, 12],
      textStyle: { color: '#fffaf0', fontSize: 13, fontFamily: FONT_STACK },
      extraCssText: 'border-radius: 10px; box-shadow: 0 12px 28px rgba(23,58,50,.22);'
    };
  }

  function paintChoice(detail) {
    const stats = detail.stats;
    const options = stats.options || [];
    const total = Number(stats.total) || 0;
    const emptyEl = document.getElementById('choiceEmpty');
    const wrapEl = document.getElementById('choiceChartWrap');
    const summaryEl = document.getElementById('optionSummary');
    const chartEl = document.getElementById('choiceChart');
    const tagEl = document.getElementById('choiceTotalTag');
    if (!emptyEl || !wrapEl || !summaryEl || !chartEl) return;

    if (tagEl) tagEl.textContent = total ? `已有 ${formatNumber(total)} 份提交` : '等待第一份回答';

    const hasData = total > 0;
    emptyEl.hidden = hasData;
    wrapEl.hidden = !hasData;
    summaryEl.hidden = !hasData || !options.length;

    if (!hasData) {
      if (state.charts.choice) {
        try { state.charts.choice.clear(); } catch (error) { /* ignore */ }
      }
      summaryEl.innerHTML = '';
      return;
    }

    if (!window.echarts) {
      emptyEl.hidden = false;
      emptyEl.innerHTML = '<strong>图表库没有加载成功</strong><p>请刷新页面；选项数据仍会显示在下方。</p>';
      wrapEl.hidden = true;
      summaryEl.hidden = false;
    }

    summaryEl.innerHTML = options.map((option, index) => `
      <div class="option-stat">
        <span class="option-stat-letter" style="--tone:${CHART_COLORS[index % CHART_COLORS.length]}">${letterFor(index)}</span>
        <span class="option-stat-text">${escapeHtml(option.text)}</span>
        <span class="option-stat-value">${formatNumber(option.count)} 票 · ${escapeHtml(fmtPercent(option.percent))}</span>
      </div>`).join('');

    if (!window.echarts) return;

    const maxCount = Math.max(1, ...options.map((option) => Number(option.count) || 0));
    const narrow = chartEl.clientWidth > 0 && chartEl.clientWidth < 560;
    const yLabelWidth = narrow ? 108 : 184;
    chartEl.style.height = `${Math.max(220, options.length * 58 + 56)}px`;
    const chart = getChart('choice', chartEl);
    if (!chart) return;

    const option = {
      animationDuration: 600,
      animationDurationUpdate: 420,
      animationEasing: 'cubicOut',
      grid: { left: 6, right: 14, top: 10, bottom: 10, containLabel: true },
      tooltip: Object.assign(chartTooltip(), {
        formatter: (params) => {
          const item = options[params.dataIndex];
          const percent = item ? fmtPercent(item.percent) : '';
          return `${escapeHtml(params.name)}<br><b>${formatNumber(params.value)}</b> 票 · ${escapeHtml(percent)}`;
        }
      }),
      xAxis: {
        type: 'value',
        show: false,
        max: Math.max(1, maxCount * (narrow ? 1.75 : 1.48))
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: options.map((item) => item.text),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: {
          color: '#294a42',
          fontSize: narrow ? 13 : 14,
          lineHeight: narrow ? 18 : 20,
          width: yLabelWidth,
          overflow: 'break',
          fontFamily: FONT_STACK,
          margin: narrow ? 8 : 12
        }
      },
      series: [{
        type: 'bar',
        barWidth: narrow ? 15 : 18,
        showBackground: true,
        backgroundStyle: { color: 'rgba(23,58,50,0.055)', borderRadius: [0, 7, 7, 0] },
        data: options.map((item, index) => ({
          value: Number(item.count) || 0,
          itemStyle: {
            color: CHART_COLORS[index % CHART_COLORS.length],
            borderRadius: [0, 7, 7, 0]
          },
          label: {
            show: true,
            position: 'right',
            distance: 8,
            color: '#26483f',
            fontSize: 13,
            fontWeight: 600,
            fontFamily: FONT_STACK,
            formatter: `${formatNumber(item.count)} 票 · ${fmtPercent(item.percent)}`
          }
        })),
        emphasis: { itemStyle: { opacity: 0.86 } }
      }]
    };

    try {
      chart.setOption(option, true);
      chart.resize();
    } catch (error) {
      console.error('Choice chart render failed', error);
    }
    chartEl.setAttribute(
      'aria-label',
      `选项分布：${options.map((item) => `${item.text} ${item.count} 票 ${fmtPercent(item.percent)}`).join('；')}`
    );
  }

  function wordSizes(words) {
    const counts = words.map((word) => Number(word.value) || 0);
    const maxCount = Math.max(...counts);
    const minCount = Math.min(...counts);
    const n = words.length;
    const maxSize = n <= 6 ? 72 : n <= 14 ? 66 : n <= 28 ? 60 : 54;
    const minSize = n <= 3 ? 42 : n <= 14 ? 24 : n <= 28 ? 20 : 17;
    let baseSizes;
    if (maxCount === minCount) {
      const same = n <= 3 ? 52 : n <= 8 ? 40 : n <= 20 ? 30 : 22;
      baseSizes = counts.map(() => same);
    } else {
      baseSizes = counts.map((count) => Math.round(minSize + ((count - minCount) / (maxCount - minCount)) * (maxSize - minSize)));
    }
    // Frequency still drives the size. Long whole-sentence entries get an
    // additional upper bound so they do not crowd the cloud or overflow it.
    return baseSizes.map((size, index) => {
      const length = Array.from(String(words[index].name || '')).length;
      const lengthCap = length <= 4 ? 78 : length <= 8 ? 66 : length <= 12 ? 46 : 35;
      return Math.max(16, Math.min(size, lengthCap));
    });
  }

  function paintCloud(detail) {
    const stats = detail.stats;
    const words = stats.words || [];
    const total = Number(stats.total) || 0;
    const chartEl = document.getElementById('cloudChart');
    const emptyEl = document.getElementById('cloudEmpty');
    const noWordsEl = document.getElementById('cloudNoWords');
    const metaEl = document.getElementById('cloudMeta');
    const topWrapEl = document.getElementById('topWordsWrap');
    const topEl = document.getElementById('topWords');
    if (!chartEl || !emptyEl || !noWordsEl || !metaEl) return;

    const hasWords = total > 0 && words.length > 0;
    emptyEl.hidden = total > 0;
    noWordsEl.hidden = !(total > 0 && words.length === 0);
    chartEl.hidden = !hasWords;

    if (metaEl) {
      metaEl.textContent = total
        ? `${formatNumber(stats.answers_analysed || 0)} 条有效文本 · ${formatNumber(words.length)} 个词条`
        : '等待第一份回答';
    }

    if (topEl && topWrapEl) {
      topEl.replaceChildren();
      topWrapEl.hidden = !hasWords;
      words.slice(0, 6).forEach((word) => {
        const chip = document.createElement('span');
        chip.className = 'top-word-chip';
        const name = document.createElement('strong');
        name.textContent = word.name;
        const count = document.createElement('span');
        count.textContent = `×${formatNumber(word.value)}`;
        chip.append(name, count);
        topEl.appendChild(chip);
      });
    }

    if (!hasWords) {
      if (state.charts.cloud) {
        try { state.charts.cloud.clear(); } catch (error) { /* ignore */ }
      }
      return;
    }

    if (!window.echarts) {
      emptyEl.hidden = false;
      emptyEl.innerHTML = '<strong>词云库没有加载成功</strong><p>请刷新页面查看词云。</p>';
      chartEl.hidden = true;
      return;
    }

    const n = words.length;
    const highLimit = Math.max(1, Math.ceil(n * 0.22));
    const mediumLimit = Math.max(highLimit, Math.ceil(n * 0.55));
    const sizes = wordSizes(words);
    const data = words.map((word, index) => {
      const tier = index < highLimit ? 'high' : index < mediumLimit ? 'medium' : 'low';
      return {
        name: word.name,
        value: Number(word.value) || 0,
        textStyle: {
          color: CLOUD_COLORS[tier],
          fontSize: sizes[index],
          fontWeight: tier === 'high' ? 700 : 600
        }
      };
    });

    chartEl.style.height = `${window.innerWidth < 760 ? 360 : 480}px`;
    const chart = getChart('cloud', chartEl);
    if (!chart) return;

    const option = {
      animationDuration: 700,
      tooltip: Object.assign(chartTooltip(), {
        formatter: (params) => `${escapeHtml(params.name)}<br>出现 <b>${formatNumber(params.value)}</b> 次`
      }),
      series: [{
        type: 'wordCloud',
        shape: 'circle',
        left: 'center',
        top: 'center',
        width: '92%',
        height: '94%',
        sizeRange: [Math.min(...sizes), Math.max(...sizes)],
        rotationRange: [0, 0],
        rotationStep: 45,
        gridSize: n > 30 ? 11 : 13,
        drawOutOfBound: false,
        shrinkToFit: true,
        layoutAnimation: true,
        textStyle: {
          fontFamily: CJK_FONT_STACK,
          fontWeight: 600
        },
        emphasis: {
          focus: 'self',
          textStyle: {
            textShadowBlur: 10,
            textShadowColor: 'rgba(23,58,50,0.22)'
          }
        },
        data
      }]
    };

    try {
      chart.setOption(option, true);
      chart.resize();
    } catch (error) {
      console.error('Word cloud render failed', error);
      chartEl.hidden = true;
      noWordsEl.hidden = false;
      noWordsEl.innerHTML = '<strong>词云暂时没有画出来</strong><p>请刷新页面重试；文本回答仍然完整显示在下方。</p>';
    }
    chartEl.setAttribute(
      'aria-label',
      `词云：${words.slice(0, 12).map((word) => `${word.name}（${word.value} 次）`).join('、')}`
    );
  }

  // ------------------------------------------------------------------
  // Detail rendering
  // ------------------------------------------------------------------
  function kpiHtml(label, key, unit) {
    return `
      <article class="kpi-card">
        <span class="kpi-label">${escapeHtml(label)}</span>
        <div class="kpi-value-row">
          <strong class="kpi-value" data-kpi="${key}">0</strong>
          <span class="kpi-unit" data-kpi-unit="${key}">${escapeHtml(unit || '')}</span>
        </div>
        <span class="kpi-sub" data-kpi-sub="${key}"></span>
      </article>`;
  }

  function shareCardHtml(detail) {
    const share = detail.share || {};
    const shareUrl = share.url || '';
    const id = encodeURIComponent(detail.survey.id);
    if (!shareUrl) {
      return `
        <section class="panel share-card">
          <div class="share-head">
            <div><p class="eyebrow">SHARE</p><h2>把题目发给全班</h2></div>
          </div>
          <div class="share-missing">
            <div class="share-missing-icon" aria-hidden="true">
              <svg viewBox="0 0 48 48"><rect x="8" y="8" width="32" height="32" rx="9" fill="none" stroke="currentColor" stroke-width="2.4" stroke-dasharray="4 5"/><path d="M24 16v11" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"/><circle cx="24" cy="33" r="1.8" fill="currentColor"/></svg>
            </div>
            <strong>还没有最终公网地址</strong>
            <p>请在 Railway 的 Variables 中把 <code>PUBLIC_BASE_URL</code> 设为生成的公开域名（例如 <code>https://your-app.up.railway.app</code>），然后重新部署。重新部署后这里会自动生成二维码。</p>
            <p class="share-missing-note">Railway 的公开域名是固定的；生成域名后设置一次即可。</p>
          </div>
        </section>`;
    }
    return `
      <section class="panel share-card">
        <div class="share-head">
          <div><p class="eyebrow">SHARE</p><h2>把题目发给全班</h2></div>
        </div>
        <div class="qr-box" id="qrBox">
          <img id="qrImage" src="/admin/qr/${id}.svg?v=${encodeURIComponent(share.base_url || '')}" alt="问卷二维码" width="220" height="220">
          <div class="qr-closed" id="qrClosed" hidden><span>已关闭</span></div>
        </div>
        <a class="share-link" id="shareLink" href="${escapeHtml(shareUrl)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(shareUrl)}">${escapeHtml(shareUrl)}</a>
        <div class="share-actions">
          <button type="button" class="btn btn-ink btn-small" id="copyLinkBtn">
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="11" height="11" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M16 8V6.5A2.5 2.5 0 0 0 13.5 4h-7A2.5 2.5 0 0 0 4 6.5v7A2.5 2.5 0 0 0 6.5 16H8" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>
            <span>复制链接</span>
          </button>
          <div class="share-downloads">
            <a href="/admin/qr/${id}.svg?download=1" download>SVG</a>
            <span aria-hidden="true">·</span>
            <a href="/admin/qr/${id}.png?download=1" download>PNG</a>
          </div>
        </div>
      </section>`;
  }

  function detailShareCardHtml(detail) {
    return shareCardHtml(detail) + `
      <section class="coach-note">
        <span class="coach-mark" aria-hidden="true">!</span>
        <div>
          <strong>二维码只包含学生填写地址</strong>
          <p>二维码里是当前公开域名下的 <code>/f/...</code> 链接，不包含 <code>/admin</code> 或发布口令。域名固定时二维码不变；如果更换了域名，请更新 <code>PUBLIC_BASE_URL</code> 并重新部署后再投影新二维码。</p>
        </div>
      </section>
      <section class="coach-note coach-note-soft">
        <strong>关于匿名与数据</strong>
        <p>学生端不收集姓名、学号或设备信息，也不做重复提交限制。问卷和回答保存在托管服务的 SQLite 持久化卷中，重新部署不会丢失。</p>
      </section>`;
  }

  function paintHeader(detail) {
    const survey = detail.survey;
    const badge = document.getElementById('statusBadge');
    const meta = document.getElementById('detailMeta');
    const toggleBtn = document.getElementById('toggleStatusBtn');
    if (badge) {
      badge.className = `status-badge status-${survey.status}`;
      badge.innerHTML = `<span class="status-dot" aria-hidden="true"></span>${survey.status === 'open' ? '开放中' : '已关闭'}`;
    }
    if (meta) {
      const created = fmtListDate(survey.created_at);
      let text = `${KIND_SENTENCE[survey.kind] || KIND_LABELS[survey.kind] || '问卷'} · 创建于 ${created}`;
      if (survey.status === 'closed' && survey.closed_at) {
        text += ` · 关闭于 ${fmtListDate(survey.closed_at)}`;
      }
      meta.textContent = text;
    }
    if (toggleBtn) {
      toggleBtn.textContent = survey.status === 'open' ? '关闭问卷' : '重新开放';
      toggleBtn.classList.toggle('btn-outline', survey.status === 'open');
      toggleBtn.classList.toggle('btn-primary', survey.status !== 'open');
      toggleBtn.disabled = state.statusBusy;
    }
    document.title = `${survey.question} · 发布台 · 课堂快问`;
  }

  function paintShareStatus(detail) {
    const closed = detail.survey.status === 'closed';
    const qrBox = document.getElementById('qrBox');
    const overlay = document.getElementById('qrClosed');
    if (qrBox) qrBox.classList.toggle('is-closed', closed);
    if (overlay) overlay.hidden = !closed;
  }

  function setKpi(key, value, unit, sub) {
    const valueEl = document.querySelector(`[data-kpi="${key}"]`);
    const unitEl = document.querySelector(`[data-kpi-unit="${key}"]`);
    const subEl = document.querySelector(`[data-kpi-sub="${key}"]`);
    if (valueEl) valueEl.textContent = value;
    if (unitEl) {
      unitEl.textContent = unit || '';
      unitEl.hidden = !unit;
    }
    if (subEl) subEl.textContent = sub || '';
  }

  function paintKpis(detail) {
    const survey = detail.survey;
    const stats = detail.stats;
    const total = Number(stats.total) || 0;
    setKpi('total', formatNumber(total), '份', '匿名提交');
    if (survey.last_submitted_at) {
      setKpi('latest', fmtClock(survey.last_submitted_at, true), '', `${fmtDay(survey.last_submitted_at)}的提交`);
    } else {
      setKpi('latest', '—', '', '等待第一份回答');
    }
    if (survey.kind === 'text') {
      const valid = (stats.boxes || []).reduce((sum, box) => sum + (Number(box.count) || 0), 0);
      setKpi('context', formatNumber(valid), '条', `按 ${survey.box_count} 个作答框计`);
    } else {
      setKpi('context', formatNumber((survey.options || []).length), '个', KIND_SENTENCE[survey.kind] || '选项');
    }
  }

  function paintAnswerTabs(detail) {
    const tabsEl = document.getElementById('answerTabs');
    const boxes = detail.stats.boxes || [];
    if (!tabsEl) return;
    if (state.activeBox < 0 || state.activeBox >= boxes.length) state.activeBox = 0;
    tabsEl.innerHTML = boxes.map((box, index) => `
      <button type="button" class="answer-tab${index === state.activeBox ? ' is-active' : ''}" role="tab"
              id="answer-tab-${index}" aria-controls="answerList"
              aria-selected="${index === state.activeBox ? 'true' : 'false'}"
              tabindex="${index === state.activeBox ? '0' : '-1'}" data-box-index="${index}">
        回答框 ${index + 1}<span class="tab-count">${formatNumber(box.count)}</span>
      </button>`).join('');
    const listEl = document.getElementById('answerList');
    if (listEl) {
      listEl.setAttribute('aria-labelledby', `answer-tab-${state.activeBox}`);
    }
  }

  function setActiveAnswerTab(index) {
    const tabsEl = document.getElementById('answerTabs');
    if (!tabsEl) return;
    tabsEl.querySelectorAll('.answer-tab').forEach((tab) => {
      const active = Number(tab.dataset.boxIndex) === index;
      tab.classList.toggle('is-active', active);
      tab.setAttribute('aria-selected', active ? 'true' : 'false');
      tab.tabIndex = active ? 0 : -1;
    });
    const listEl = document.getElementById('answerList');
    if (listEl) listEl.setAttribute('aria-labelledby', `answer-tab-${index}`);
  }

  function paintAnswers(detail, preserveScroll) {
    const stats = detail.stats;
    const boxes = stats.boxes || [];
    if (state.activeBox < 0 || state.activeBox >= boxes.length) state.activeBox = 0;
    const tabsEl = document.getElementById('answerTabs');
    const listEl = document.getElementById('answerList');
    const tagEl = document.getElementById('answersTotalTag');
    if (!tabsEl || !listEl) return;

    const validTotal = boxes.reduce((sum, box) => sum + (Number(box.count) || 0), 0);
    if (tagEl) tagEl.textContent = `${formatNumber(validTotal)} 条有效回答`;

    boxes.forEach((box, index) => {
      const tab = tabsEl.querySelector(`.answer-tab[data-box-index="${index}"]`);
      if (tab) {
        const countEl = tab.querySelector('.tab-count');
        if (countEl) countEl.textContent = formatNumber(box.count);
        const active = index === state.activeBox;
        tab.classList.toggle('is-active', active);
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
        tab.tabIndex = active ? 0 : -1;
      }
    });

    const previousScroll = preserveScroll ? listEl.scrollTop : 0;
    const activeBox = boxes[state.activeBox];
    if (!activeBox || !activeBox.answers.length) {
      listEl.innerHTML = `
        <div class="empty-inline">
          <span class="empty-inline-mark" aria-hidden="true">…</span>
          <strong>这个回答框还没有内容</strong>
          <p>收到新的回答后会自动出现在这里。</p>
        </div>`;
    } else {
      listEl.innerHTML = activeBox.answers.map((answer) => `
        <article class="answer-item">
          <p class="answer-text">${escapeHtml(answer.text)}</p>
          <time class="answer-time" datetime="${escapeHtml(answer.submitted_at)}">${escapeHtml(fmtListDate(answer.submitted_at))}</time>
        </article>`).join('');
    }
    listEl.scrollTop = previousScroll;
    const activeTab = tabsEl.querySelector('.answer-tab.is-active');
    if (activeTab) listEl.setAttribute('aria-labelledby', activeTab.id);
    listEl.setAttribute('aria-label', `回答框 ${state.activeBox + 1} 的回答`);
  }

  function syncSidebarFromDetail(detail, force) {
    const item = state.surveys.find((survey) => survey.id === detail.survey.id);
    if (!item) return;
    const total = Number(detail.stats.total) || 0;
    const changes = force
      || item.submission_count !== total
      || item.status !== detail.survey.status
      || item.last_submitted_at !== detail.survey.last_submitted_at;
    item.submission_count = total;
    item.status = detail.survey.status;
    item.last_submitted_at = detail.survey.last_submitted_at;
    item.question = detail.survey.question;
    if (changes) renderSurveyList();
  }

  function applyDetail(detail, options) {
    const opts = options || {};
    const previousRevision = state.detailRevision;
    const changed = Boolean(opts.force) || detail.revision !== previousRevision;
    const statusChanged = !state.detail || state.detail.survey.status !== detail.survey.status;
    state.detail = detail;

    paintHeader(detail);
    paintShareStatus(detail);

    if (changed) {
      paintKpis(detail);
      if (detail.survey.kind === 'text') {
        paintCloud(detail);
        paintAnswers(detail, !opts.force && previousRevision !== null);
      } else {
        paintChoice(detail);
      }
      state.detailRevision = detail.revision;
      syncSidebarFromDetail(detail, Boolean(opts.force));
      setLiveState('live');
    } else if (statusChanged) {
      syncSidebarFromDetail(detail, false);
      setLiveState('live');
    }
  }

  function buildDetail(detail) {
    disposeCharts();
    state.detail = null;
    state.detailRevision = null;
    state.activeBox = 0;
    const survey = detail.survey;
    const isText = survey.kind === 'text';
    const question = survey.question;
    document.title = `${question} · 发布台 · 课堂快问`;

    const textSections = isText ? `
      <section class="panel cloud-panel">
        <div class="panel-head">
          <div>
            <p class="eyebrow">WORD CLOUD</p>
            <h2>同学们都在说</h2>
            <p class="panel-sub">已合并全部作答框。短回答优先整条展示；字号随出现次数增加。</p>
          </div>
          <span class="panel-tag" id="cloudMeta">等待第一份回答</span>
        </div>
        <div class="cloud-stage">
          <div class="cloud-chart" id="cloudChart" hidden role="img" aria-label="开放文本回答词云"></div>
          <div class="empty-state" id="cloudEmpty">
            <span class="empty-state-mark" aria-hidden="true">✦</span>
            <strong>还没有人提交回答</strong>
            <p>把二维码投到屏幕上，收到的文字会在这里汇成一片词云。</p>
          </div>
          <div class="empty-state" id="cloudNoWords" hidden>
            <span class="empty-state-mark" aria-hidden="true">✦</span>
            <strong>暂时还没有可用的词条</strong>
            <p>同学们写了内容，但过滤纯标点和无信息口头语后没有剩下可用词条。可以请学生写得更具体一些。</p>
          </div>
        </div>
        <div class="cloud-footer">
          <div class="cloud-legend" aria-label="词云图例">
            <span class="legend-item"><i class="legend-swatch swatch-high" aria-hidden="true"></i>高频词</span>
            <span class="legend-item"><i class="legend-swatch swatch-medium" aria-hidden="true"></i>中频词</span>
            <span class="legend-item"><i class="legend-swatch swatch-low" aria-hidden="true"></i>低频词</span>
            <span class="legend-note">字号随出现次数增加，长词条会自动缩小；颜色表示词频档位</span>
          </div>
          <div class="top-words-wrap" id="topWordsWrap" hidden>
            <span class="top-words-label">高频词</span>
            <div class="top-words" id="topWords"></div>
          </div>
        </div>
        <p class="cloud-caption">词云优先保留整条短回答：不超过 16 字的回答不拆词；更长的句子才按标点和词语边界切分，且每个词条最多 16 字。纯标点和无信息口头语会被过滤。可在 <code>data/custom_words.txt</code> 和 <code>data/extra_stopwords.txt</code> 中调整规则后重新部署。</p>
      </section>
      <section class="panel answers-panel">
        <div class="panel-head">
          <div>
            <p class="eyebrow">RAW ANSWERS</p>
            <h2>文本回答</h2>
            <p class="panel-sub">按作答框分别展示，最新提交在前，仅显示非空回答。</p>
          </div>
          <span class="panel-tag" id="answersTotalTag">0 条有效回答</span>
        </div>
        <div class="answer-tabs" id="answerTabs" role="tablist" aria-label="作答框"></div>
        <div class="answer-list" id="answerList" role="tabpanel" tabindex="0"></div>
      </section>` : `
      <section class="panel chart-panel">
        <div class="panel-head">
          <div>
            <p class="eyebrow">OPTION SPLIT</p>
            <h2>选项分布</h2>
            <p class="panel-sub">${survey.kind === 'multiple' ? '占比 = 选择该选项的人数 ÷ 总提交人数。多选题的占比合计可能超过 100%。' : '占比 = 选择该选项的人数 ÷ 总提交人数。'}</p>
          </div>
          <span class="panel-tag" id="choiceTotalTag">等待第一份回答</span>
        </div>
        <div class="chart-stage">
          <div class="empty-state" id="choiceEmpty">
            <span class="empty-state-mark" aria-hidden="true">▥</span>
            <strong>还没有人提交回答</strong>
            <p>学生提交后，各选项的票数和占比会实时出现在这里。</p>
          </div>
          <div class="chart-wrap" id="choiceChartWrap" hidden>
            <div class="chart" id="choiceChart" role="img" aria-label="选项分布条形图"></div>
          </div>
          <div class="option-summary" id="optionSummary" hidden></div>
        </div>
      </section>`;

    workspace.innerHTML = `
      <section class="detail-view">
        <header class="detail-header">
          <div class="detail-topline">
            <span class="status-badge status-open" id="statusBadge"><span class="status-dot" aria-hidden="true"></span>开放中</span>
            <span class="detail-meta" id="detailMeta"></span>
            <span class="live-note" id="liveNote" data-state="live">
              <span class="live-dot" aria-hidden="true"></span>
              <span id="liveText">每 2.5 秒自动同步</span>
            </span>
          </div>
          <div class="detail-title-row">
            <h1 class="detail-question">${escapeHtml(question)}</h1>
            <div class="detail-actions">
              <button type="button" class="btn btn-outline btn-small" id="toggleStatusBtn">关闭问卷</button>
              <button type="button" class="btn btn-quiet-danger btn-small" id="deleteSurveyBtn">删除</button>
            </div>
          </div>
        </header>
        <div class="detail-grid">
          <div class="detail-main">
            <section class="kpi-grid" aria-label="问卷概览">
              ${kpiHtml('总提交数', 'total', '份')}
              ${kpiHtml('最近提交', 'latest', '')}
              ${kpiHtml(isText ? '有效回答' : '选项数', 'context', isText ? '条' : '个')}
            </section>
            ${textSections}
          </div>
          <aside class="share-rail" aria-label="分享与说明">
            ${detailShareCardHtml(detail)}
          </aside>
        </div>
      </section>`;

    bindDetailEvents();
    if (isText) paintAnswerTabs(detail);
    applyDetail(detail, { force: true });
    state.detail = detail;
  }

  async function openSurvey(surveyId, options) {
    const opts = options || {};
    if (!opts.skipDraft && state.view === 'create') saveCreateDraft();

    state.view = 'detail';
    state.selectedId = surveyId;
    state.lastDetailId = surveyId;
    state.generated += 1;
    const generated = state.generated;
    state.detail = null;
    state.detailRevision = null;
    state.activeBox = 0;
    disposeCharts();
    if (opts.updateHash !== false) setHash(surveyId);
    renderSurveyList();
    setLiveState('idle');
    workspace.innerHTML = `
      <div class="loading-card">
        <span class="loading-orbit" aria-hidden="true"></span>
        <p>正在打开问卷…</p>
      </div>`;

    try {
      const detail = await api(`/api/admin/surveys/${encodeURIComponent(surveyId)}`);
      if (generated !== state.generated) return;
      buildDetail(detail);
      setLiveState('live');
      window.scrollTo({ top: 0, behavior: 'auto' });
    } catch (error) {
      if (generated !== state.generated || error.sessionExpired) return;
      if (error.status === 404) {
        showToast('这份问卷已经不存在了。', 'error');
        await loadSurveys({ quiet: true });
        const next = state.surveys[0];
        if (next) openSurvey(next.id); else openCreateView();
        return;
      }
      renderErrorView('无法加载这份问卷', error.message || '请检查网络后重试。', '重试', () => openSurvey(surveyId));
    }
  }

  function bindDetailEvents() {
    const toggleBtn = document.getElementById('toggleStatusBtn');
    const deleteBtn = document.getElementById('deleteSurveyBtn');
    const copyBtn = document.getElementById('copyLinkBtn');
    const tabsEl = document.getElementById('answerTabs');
    const qrImage = document.getElementById('qrImage');

    if (toggleBtn) toggleBtn.addEventListener('click', handleStatusToggle);
    if (deleteBtn) deleteBtn.addEventListener('click', handleDeleteSurvey);
    if (copyBtn) copyBtn.addEventListener('click', handleCopyLink);
    if (qrImage) {
      qrImage.addEventListener('error', () => {
        showToast('二维码没有加载出来，请刷新页面重试。', 'error');
      });
    }

    if (tabsEl) {
      tabsEl.addEventListener('click', (event) => {
        const tab = event.target.closest('.answer-tab');
        if (!tab) return;
        const index = Number(tab.dataset.boxIndex);
        if (!Number.isInteger(index)) return;
        state.activeBox = index;
        setActiveAnswerTab(index);
        if (state.detail) paintAnswers(state.detail, false);
      });
      tabsEl.addEventListener('keydown', (event) => {
        const tabs = Array.from(tabsEl.querySelectorAll('.answer-tab'));
        if (!tabs.length) return;
        const currentIndex = tabs.findIndex((tab) => tab.classList.contains('is-active'));
        let nextIndex = null;
        if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % tabs.length;
        else if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
        else if (event.key === 'Home') nextIndex = 0;
        else if (event.key === 'End') nextIndex = tabs.length - 1;
        if (nextIndex === null) return;
        event.preventDefault();
        const nextTab = tabs[nextIndex];
        state.activeBox = nextIndex;
        setActiveAnswerTab(nextIndex);
        if (state.detail) paintAnswers(state.detail, false);
        nextTab.focus();
      });
    }
  }

  async function refreshCurrentDetail() {
    if (!state.selectedId || state.view !== 'detail') return;
    const id = state.selectedId;
    const generated = state.generated;
    try {
      const detail = await api(`/api/admin/surveys/${encodeURIComponent(id)}`);
      if (generated !== state.generated || state.selectedId !== id) return;
      applyDetail(detail);
    } catch (error) {
      if (!error.sessionExpired) setLiveState('error');
    }
  }

  function setLiveState(mode) {
    const note = document.getElementById('liveNote');
    const text = document.getElementById('liveText');
    if (!note) return;
    note.dataset.state = mode;
    if (text) {
      text.textContent = mode === 'error'
        ? '同步中断，正在重试…'
        : mode === 'idle'
          ? '正在连接…'
          : '每 2.5 秒自动同步';
    }
  }

  async function handleStatusToggle() {
    if (!state.detail || state.statusBusy) return;
    const survey = state.detail.survey;
    const nextStatus = survey.status === 'open' ? 'closed' : 'open';

    if (nextStatus === 'closed') {
      const ok = await askConfirm({
        title: '关闭这份问卷？',
        message: '关闭后学生将无法继续提交，已经收到的数据不会丢失。之后可以随时重新开放。',
        confirmLabel: '关闭问卷'
      });
      if (!ok) return;
    }

    state.statusBusy = true;
    const button = document.getElementById('toggleStatusBtn');
    if (button) button.disabled = true;
    try {
      await api(`/api/admin/surveys/${encodeURIComponent(survey.id)}/status`, {
        method: 'POST',
        body: { status: nextStatus }
      });
      showToast(nextStatus === 'closed' ? '问卷已关闭，学生端将无法继续提交。' : '问卷已重新开放。', nextStatus === 'closed' ? 'info' : 'success');
      await refreshCurrentDetail();
    } catch (error) {
      reportError(error, '状态更新失败，请稍后再试。');
    } finally {
      state.statusBusy = false;
      const btn = document.getElementById('toggleStatusBtn');
      if (btn) btn.disabled = false;
      if (state.detail) paintHeader(state.detail);
    }
  }

  async function handleDeleteSurvey() {
    if (!state.detail || state.deleting) return;
    const survey = state.detail.survey;
    const ok = await askConfirm({
      title: '删除这份问卷？',
      message: `「${survey.question}」和已经收到的所有回答会一起删除，且无法恢复。`,
      confirmLabel: '删除问卷'
    });
    if (!ok) return;

    state.deleting = true;
    const button = document.getElementById('deleteSurveyBtn');
    if (button) {
      button.disabled = true;
      button.textContent = '删除中…';
    }
    try {
      await api(`/api/admin/surveys/${encodeURIComponent(survey.id)}`, { method: 'DELETE' });
      state.detail = null;
      state.detailRevision = null;
      state.selectedId = null;
      disposeCharts();
      showToast('问卷已删除。', 'info');
      await loadSurveys({ quiet: true });
      if (state.surveys.length) {
        openSurvey(state.surveys[0].id);
      } else {
        openCreateView();
      }
    } catch (error) {
      reportError(error, '删除失败，请稍后再试。');
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = '删除';
      }
    } finally {
      state.deleting = false;
    }
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (error) {
        /* fall through to legacy copy */
      }
    }
    const helper = document.createElement('textarea');
    helper.value = text;
    helper.setAttribute('readonly', '');
    helper.style.position = 'fixed';
    helper.style.top = '-1000px';
    helper.style.opacity = '0';
    document.body.appendChild(helper);
    helper.select();
    let copied = false;
    try { copied = document.execCommand('copy'); } catch (error) { copied = false; }
    helper.remove();
    return copied;
  }

  async function handleCopyLink() {
    const url = state.detail && state.detail.share && state.detail.share.url;
    if (!url) {
      showToast('还没有可复制的问卷链接。', 'error');
      return;
    }
    const button = document.getElementById('copyLinkBtn');
    const label = button ? button.querySelector('span') : null;
    const copied = await copyText(url);
    if (copied) {
      showToast('问卷链接已复制。', 'success');
      if (label) {
        const oldText = label.textContent;
        label.textContent = '已复制';
        window.setTimeout(() => {
          if (label.isConnected) label.textContent = oldText;
        }, 1800);
      }
    } else {
      showToast('复制失败，请手动选中链接复制。', 'error');
    }
  }

  // ------------------------------------------------------------------
  // Sidebar and routing
  // ------------------------------------------------------------------
  function saveCreateDraft() {
    if (state.view !== 'create') return;
    const question = document.getElementById('questionInput');
    if (!question) return;
    const optionInputs = Array.from(document.querySelectorAll('.option-input'));
    state.createDraft = {
      question: question.value,
      kind: state.createKind,
      boxCount: state.createBoxCount,
      options: optionInputs.map((input) => input.value)
    };
  }

  function renderSurveyList() {
    if (!surveyListEl) return;
    surveyCountEl.textContent = String(state.surveys.length);
    if (!state.surveys.length) {
      surveyListEl.innerHTML = `
        <div class="rail-empty">
          <span class="rail-empty-mark" aria-hidden="true">✎</span>
          <strong>还没有问卷</strong>
          <p>发布第一道题后，它会出现在这里。</p>
        </div>`;
      return;
    }
    surveyListEl.innerHTML = state.surveys.map((survey) => {
      const active = state.view === 'detail' && survey.id === state.selectedId;
      const statusLabel = survey.status === 'open' ? '开放中' : '已关闭';
      return `
        <button type="button" class="survey-item${active ? ' is-active' : ''}" data-survey-id="${escapeHtml(survey.id)}"${active ? ' aria-current="true"' : ''}>
          <span class="survey-item-top">
            <span class="survey-kind">${escapeHtml(KIND_LABELS[survey.kind] || '问卷')}</span>
            <span class="survey-state survey-state-${survey.status}"><i aria-hidden="true"></i>${statusLabel}</span>
          </span>
          <span class="survey-item-question">${escapeHtml(survey.question)}</span>
          <span class="survey-item-meta">
            <span>${formatNumber(survey.submission_count)} 份回答</span>
            <span aria-hidden="true">·</span>
            <span>${escapeHtml(fmtDay(survey.created_at))}</span>
          </span>
        </button>`;
    }).join('');
  }

  function parseHashSurveyId() {
    const match = /^#\/survey\/([a-z0-9]+)$/.exec(window.location.hash);
    return match ? match[1] : null;
  }

  function setHash(surveyId) {
    const next = surveyId ? `#/survey/${surveyId}` : '#/new';
    if (window.location.hash !== next) {
      window.history.replaceState(null, '', next);
    }
  }

  async function loadSurveys(options) {
    const opts = options || {};
    try {
      const data = await api('/api/admin/surveys');
      state.surveys = Array.isArray(data.surveys) ? data.surveys : [];
      renderSurveyList();
      return true;
    } catch (error) {
      if (!opts.quiet) reportError(error, '加载问卷列表失败。');
      return false;
    }
  }

  // ------------------------------------------------------------------
  // Create view
  // ------------------------------------------------------------------
  function initOptionRow(row, value) {
    const input = row.querySelector('.option-input');
    if (input) input.value = value || '';
  }

  function reindexOptionRows(optionList) {
    const rows = Array.from(optionList.querySelectorAll('.option-row'));
    rows.forEach((row, index) => {
      const letter = letterFor(index);
      const letterEl = row.querySelector('.option-letter');
      const input = row.querySelector('.option-input');
      const removeBtn = row.querySelector('.option-remove');
      if (letterEl) letterEl.textContent = letter;
      if (input) {
        input.placeholder = `选项 ${letter}`;
        input.setAttribute('aria-label', `选项 ${letter}`);
      }
      if (removeBtn) {
        removeBtn.setAttribute('aria-label', `删除选项 ${letter}`);
        removeBtn.disabled = rows.length <= MIN_OPTIONS;
        removeBtn.hidden = rows.length <= MIN_OPTIONS;
      }
      row.style.setProperty('--tone', OPTION_TONES[index % OPTION_TONES.length]);
    });
  }

  function appendOptionRow(optionList, value, maxLength) {
    const rows = optionList.querySelectorAll('.option-row');
    if (rows.length >= MAX_OPTIONS) return null;
    const row = document.createElement('div');
    row.className = 'option-row';
    row.innerHTML = `
      <span class="option-letter" aria-hidden="true"></span>
      <input type="text" class="text-input option-input" maxlength="${maxLength}" autocomplete="off" spellcheck="false">
      <button type="button" class="option-remove" aria-label="删除选项">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7 7 17" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>
      </button>`;
    initOptionRow(row, value);
    optionList.appendChild(row);
    return row;
  }

  function selectKind(kind, elements) {
    const kinds = ['text', 'single', 'multiple'];
    if (!kinds.includes(kind)) return;
    state.createKind = kind;
    elements.typeOptions.querySelectorAll('.type-option').forEach((button) => {
      const selected = button.dataset.kind === kind;
      button.classList.toggle('is-selected', selected);
      button.setAttribute('aria-checked', selected ? 'true' : 'false');
      button.tabIndex = selected ? 0 : -1;
    });
    elements.textPanel.hidden = kind !== 'text';
    elements.choicePanel.hidden = kind === 'text';
    elements.formError.hidden = true;
    elements.optionsError.hidden = true;
    if (kind !== 'text' && elements.optionList.children.length < MIN_OPTIONS) {
      appendOptionRow(elements.optionList, '', elements.maxOptionLength);
      appendOptionRow(elements.optionList, '', elements.maxOptionLength);
      reindexOptionRows(elements.optionList);
      elements.addOptionBtn.disabled = false;
    }
  }

  function initCreateForm(root) {
    const elements = {
      form: root.querySelector('#createForm'),
      questionInput: root.querySelector('#questionInput'),
      questionCounter: root.querySelector('#questionCounter'),
      questionError: root.querySelector('#questionError'),
      typeOptions: root.querySelector('.type-options'),
      typeTextPanel: root.querySelector('#typeTextPanel'),
      typeChoicePanel: root.querySelector('#typeChoicePanel'),
      optionList: root.querySelector('#optionList'),
      addOptionBtn: root.querySelector('#addOptionBtn'),
      optionsError: root.querySelector('#optionsError'),
      formError: root.querySelector('#formError'),
      publishBtn: root.querySelector('#publishBtn'),
      cancelCreateBtn: root.querySelector('#cancelCreateBtn'),
      boxMinusBtn: root.querySelector('#boxMinusBtn'),
      boxPlusBtn: root.querySelector('#boxPlusBtn'),
      boxCountValue: root.querySelector('#boxCountValue'),
      boxCountHint: root.querySelector('#boxCountHint'),
      boxDots: root.querySelector('#boxDots'),
      maxOptionLength: Number(boot.max_option_length) || 120
    };
    if (!elements.form) return;

    let submitting = false;

    elements.textPanel = elements.typeTextPanel;
    elements.choicePanel = elements.typeChoicePanel;

    function clearFieldErrors() {
      elements.questionError.hidden = true;
      elements.questionError.textContent = '';
      elements.optionsError.hidden = true;
      elements.optionsError.textContent = '';
      elements.formError.hidden = true;
      elements.formError.textContent = '';
    }

    function showQuestionError(message) {
      elements.questionError.textContent = message;
      elements.questionError.hidden = false;
      elements.questionInput.focus();
    }

    function showOptionsError(message) {
      elements.optionsError.textContent = message;
      elements.optionsError.hidden = false;
      const firstInput = elements.optionList.querySelector('.option-input');
      if (firstInput) firstInput.focus();
    }

    function updateQuestionCounter() {
      const used = Array.from(elements.questionInput.value).length;
      elements.questionCounter.textContent = `${used} / ${MAX_QUESTION}`;
      elements.questionCounter.classList.toggle('is-near-limit', used >= MAX_QUESTION - 30);
    }

    function updateBoxCountUi() {
      const count = state.createBoxCount;
      elements.boxCountValue.textContent = String(count);
      elements.boxCountHint.textContent = `学生将看到 ${count} 个文本框`;
      elements.boxMinusBtn.disabled = count <= MIN_BOXES;
      elements.boxPlusBtn.disabled = count >= MAX_BOXES;
      Array.from(elements.boxDots.children).forEach((dot, index) => {
        dot.classList.toggle('is-active', index < count);
      });
    }

    function setSubmitting(value) {
      submitting = value;
      elements.publishBtn.disabled = value;
      elements.publishBtn.classList.toggle('is-loading', value);
      elements.publishBtn.setAttribute('aria-busy', value ? 'true' : 'false');
      const label = elements.publishBtn.querySelector('.btn-label');
      if (label) label.textContent = value ? '正在发布…' : '发布并生成二维码';
    }

    // Restore a draft from earlier in this browser session.
    const draft = state.createDraft || null;
    state.createKind = draft && ['text', 'single', 'multiple'].includes(draft.kind) ? draft.kind : 'text';
    state.createBoxCount = clamp(Number(draft && draft.boxCount) || 1, MIN_BOXES, MAX_BOXES);
    elemSetQuestion(elements, draft);
    const initialOptions = draft && Array.isArray(draft.options) && draft.options.length
      ? draft.options.slice(0, MAX_OPTIONS)
      : ['', ''];
    initialOptions.forEach((value) => appendOptionRow(elements.optionList, value, elements.maxOptionLength));
    while (elements.optionList.children.length < MIN_OPTIONS) {
      appendOptionRow(elements.optionList, '', elements.maxOptionLength);
    }
    reindexOptionRows(elements.optionList);
    updateBoxCountUi();
    updateQuestionCounter();
    selectKind(state.createKind, elements);
    elements.addOptionBtn.disabled = elements.optionList.children.length >= MAX_OPTIONS;
    elements.cancelCreateBtn.hidden = state.surveys.length === 0;
    if (elements.cancelCreateBtn.hidden) elements.cancelCreateBtn.disabled = true;
    setSubmitting(false);

    elements.questionInput.addEventListener('input', () => {
      updateQuestionCounter();
      clearFieldErrors();
    });

    elements.typeOptions.addEventListener('click', (event) => {
      const button = event.target.closest('.type-option');
      if (!button) return;
      clearFieldErrors();
      selectKind(button.dataset.kind, elements);
    });

    elements.typeOptions.addEventListener('keydown', (event) => {
      const keys = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'];
      if (!keys.includes(event.key)) return;
      const buttons = Array.from(elements.typeOptions.querySelectorAll('.type-option'));
      const currentIndex = buttons.findIndex((button) => button.classList.contains('is-selected'));
      let nextIndex = currentIndex;
      if (event.key === 'ArrowRight' || event.key === 'ArrowDown') nextIndex = (currentIndex + 1) % buttons.length;
      else nextIndex = (currentIndex - 1 + buttons.length) % buttons.length;
      event.preventDefault();
      clearFieldErrors();
      selectKind(buttons[nextIndex].dataset.kind, elements);
      buttons[nextIndex].focus();
    });

    elements.boxMinusBtn.addEventListener('click', () => {
      state.createBoxCount = clamp(state.createBoxCount - 1, MIN_BOXES, MAX_BOXES);
      updateBoxCountUi();
    });
    elements.boxPlusBtn.addEventListener('click', () => {
      state.createBoxCount = clamp(state.createBoxCount + 1, MIN_BOXES, MAX_BOXES);
      updateBoxCountUi();
    });

    elements.optionList.addEventListener('input', () => {
      elements.optionsError.hidden = true;
      elements.optionsError.textContent = '';
      if (!elements.formError.hidden) {
        elements.formError.hidden = true;
        elements.formError.textContent = '';
      }
    });

    elements.optionList.addEventListener('click', (event) => {
      const button = event.target.closest('.option-remove');
      if (!button) return;
      const rows = elements.optionList.querySelectorAll('.option-row');
      if (rows.length <= MIN_OPTIONS) return;
      const row = button.closest('.option-row');
      if (!row) return;
      row.remove();
      reindexOptionRows(elements.optionList);
      elements.addOptionBtn.disabled = elements.optionList.children.length >= MAX_OPTIONS;
      elements.optionsError.hidden = true;
      const focusTarget = elements.optionList.querySelector('.option-input');
      if (focusTarget) focusTarget.focus();
    });

    elements.addOptionBtn.addEventListener('click', () => {
      if (elements.optionList.children.length >= MAX_OPTIONS) return;
      const row = appendOptionRow(elements.optionList, '', elements.maxOptionLength);
      reindexOptionRows(elements.optionList);
      elements.addOptionBtn.disabled = elements.optionList.children.length >= MAX_OPTIONS;
      if (row) {
        const input = row.querySelector('.option-input');
        if (input) input.focus();
      }
    });

    if (elements.cancelCreateBtn) {
      elements.cancelCreateBtn.addEventListener('click', () => {
        state.createDraft = null;
        const target = state.lastDetailId && state.surveys.some((survey) => survey.id === state.lastDetailId)
          ? state.lastDetailId
          : (state.surveys[0] && state.surveys[0].id);
        if (target) openSurvey(target);
      });
    }

    elements.form.addEventListener('input', (event) => {
      if (event.target !== elements.questionInput) {
        if (!elements.formError.hidden) {
          elements.formError.hidden = true;
          elements.formError.textContent = '';
        }
      }
    });

    elements.form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (submitting) return;
      clearFieldErrors();

      const question = elements.questionInput.value.replace(/\s+/g, ' ').trim();
      const kind = state.createKind;
      const rawOptions = kind === 'text'
        ? []
        : Array.from(elements.optionList.querySelectorAll('.option-input')).map((input) => input.value.replace(/\s+/g, ' ').trim()).filter(Boolean);
      const fields = {};
      if (!question) fields.question = '请输入问题。';
      else if (Array.from(question).length > MAX_QUESTION) fields.question = `问题最多 ${MAX_QUESTION} 个字。`;
      if (kind !== 'text') {
        if (rawOptions.length < MIN_OPTIONS || rawOptions.length > MAX_OPTIONS) {
          fields.options = `请填写 ${MIN_OPTIONS}–${MAX_OPTIONS} 个选项。`;
        } else if (rawOptions.some((text) => Array.from(text).length > elements.maxOptionLength)) {
          fields.options = `每个选项最多 ${elements.maxOptionLength} 个字。`;
        } else {
          const seen = new Set();
          for (const text of rawOptions) {
            const folded = text.toLowerCase();
            if (seen.has(folded)) {
              fields.options = '选项内容不能重复。';
              break;
            }
            seen.add(folded);
          }
        }
      }

      if (Object.keys(fields).length) {
        if (fields.question) showQuestionError(fields.question);
        if (fields.options) showOptionsError(fields.options);
        return;
      }

      const payload = { question, kind };
      if (kind === 'text') payload.box_count = state.createBoxCount;
      else payload.options = rawOptions;

      const generation = state.generated;
      setSubmitting(true);
      try {
        const data = await api('/api/admin/surveys', { method: 'POST', body: payload });
        state.createDraft = null;
        showToast('问卷已发布，可以分享二维码了。', 'success');
        await loadSurveys({ quiet: true });
        if (generation !== state.generated) return;
        if (data && data.survey && data.survey.id) {
          await openSurvey(data.survey.id, { skipDraft: true });
        }
      } catch (error) {
        if (error.sessionExpired) return;
        if (error.fields) {
          const fields = error.fields;
          if (fields.question) elements.questionError.textContent = fields.question;
          if (fields.question) elements.questionError.hidden = false;
          if (fields.options) {
            elements.optionsError.textContent = fields.options;
            elements.optionsError.hidden = false;
          }
          elements.formError.textContent = error.message || '请检查表单内容后再发布。';
          elements.formError.hidden = false;
          if (fields.question) elements.questionInput.focus();
          else if (fields.options) {
            const firstInput = elements.optionList.querySelector('.option-input');
            if (firstInput) firstInput.focus();
          }
        } else {
          elements.formError.textContent = error.message || '发布失败，请稍后再试。';
          elements.formError.hidden = false;
        }
      } finally {
        setSubmitting(false);
      }
    });
  }

  function elemSetQuestion(elements, draft) {
    elements.questionInput.value = (draft && draft.question) || '';
  }

  function openCreateView(options) {
    const opts = options || {};
    state.generated += 1;
    state.view = 'create';
    state.selectedId = null;
    state.detail = null;
    state.detailRevision = null;
    disposeCharts();
    if (opts.updateHash !== false) setHash(null);
    renderSurveyList();
    const template = document.getElementById('createTemplate');
    workspace.innerHTML = template ? template.innerHTML : '<div class="empty-state">未能加载创建表单，请刷新页面。</div>';
    initCreateForm(workspace);
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  // ------------------------------------------------------------------
  // Polling, global events and boot
  // ------------------------------------------------------------------
  async function pollTick() {
    if (state.sessionExpired || state.pollBusy || document.hidden) return;
    if (state.view !== 'detail' || !state.selectedId) return;
    state.pollBusy = true;
    const id = state.selectedId;
    const generated = state.generated;
    try {
      const detail = await api(`/api/admin/surveys/${encodeURIComponent(id)}`);
      if (state.sessionExpired || generated !== state.generated || state.selectedId !== id) return;
      applyDetail(detail);
      setLiveState('live');
      state.tick += 1;
      if (state.tick % LIST_POLL_EVERY === 0) {
        await loadSurveys({ quiet: true });
      }
    } catch (error) {
      if (generated !== state.generated) return;
      if (error.status === 404) {
        showToast('这份问卷已经不存在了。', 'error');
        await loadSurveys({ quiet: true });
        const next = state.surveys[0];
        if (next) openSurvey(next.id); else openCreateView();
      } else if (!error.sessionExpired) {
        setLiveState('error');
      }
    } finally {
      state.pollBusy = false;
    }
  }

  function startPolling() {
    if (state.pollTimer) return;
    state.pollTimer = window.setInterval(pollTick, POLL_INTERVAL_MS);
  }

  function bindGlobalEvents() {
    newSurveyBtn.addEventListener('click', () => {
      if (state.view === 'create') {
        const questionInput = document.getElementById('questionInput');
        if (questionInput) questionInput.focus();
        return;
      }
      openCreateView();
    });

    surveyListEl.addEventListener('click', (event) => {
      const item = event.target.closest('.survey-item');
      if (!item) return;
      const id = item.dataset.surveyId;
      if (!id) return;
      if (state.view === 'detail' && state.selectedId === id) return;
      history.replaceState(null, '', `#/survey/${id}`);
      openSurvey(id, { updateHash: false });
    });

    logoutBtn.addEventListener('click', async () => {
      logoutBtn.disabled = true;
      try {
        await api('/api/admin/logout', { method: 'POST' });
      } catch (error) {
        /* The session is being discarded locally either way. */
      }
      window.location.href = '/';
    });

    document.addEventListener('visibilitychange', () => {
      if (document.hidden || state.sessionExpired) return;
      if (state.view === 'detail') pollTick();
    });

    window.addEventListener('resize', () => {
      if (resizeTimer) window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        Object.keys(state.charts).forEach((key) => {
          const chart = state.charts[key];
          if (chart) {
            try { chart.resize(); } catch (error) { /* ignore */ }
          }
        });
      }, 180);
    });

    window.addEventListener('hashchange', () => {
      if (state.sessionExpired) return;
      const id = parseHashSurveyId();
      if (id && state.surveys.some((survey) => survey.id === id) && state.selectedId !== id) {
        openSurvey(id, { updateHash: false });
      } else if (window.location.hash === '#/new' && state.view !== 'create') {
        openCreateView({ updateHash: false });
      }
    });
  }

  async function init() {
    bindGlobalEvents();
    const loaded = await loadSurveys({ quiet: true });
    if (state.sessionExpired) return;
    if (!loaded) {
      renderErrorView('无法连接发布台', '请确认课堂快问程序仍在运行，然后重试。', '重新加载', () => window.location.reload());
      return;
    }

    if (!state.surveys.length) {
      openCreateView();
    } else if (window.location.hash === '#/new') {
      openCreateView({ updateHash: false });
    } else {
      const hashId = parseHashSurveyId();
      const target = state.surveys.find((survey) => survey.id === hashId) || state.surveys[0];
      openSurvey(target.id, { updateHash: true });
    }
    startPolling();
  }

  init();
})();
