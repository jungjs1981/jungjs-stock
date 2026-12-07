/* ==========================================================================
   quantum.js — ⚛️ 양자주 탭
   --------------------------------------------------------------------------
   public/data/quantum.json (scripts/quantum.py 가 생성) 을 읽어
   '보유 양자주 6종목', '추가 양자 관련주 4종목', '국내 양자보안 4종목'의
   저점·지지선 현황판을 세 섹션으로 나눠 그린다. (원화 종목은 '26,350원' 으로 표기)

   · 상단: 진입 가이드 한 줄 + 갱신 시각 + 요약 칩
   · 보유 종목 카드에는 '보유' 배지와 강조 테두리를 붙여 비보유 종목과 구분한다
   · 카드를 누르면 #stock=SYMBOL 상세 차트로 이동한다 (주식 탭이 그 화면을 그린다)
   ========================================================================== */
(function (global) {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const U = global.U;
  const CFG = global.APP_CONFIG || {};
  const DATA_URL = CFG.quantumDataUrl || 'data/quantum.json';

  const state = {
    items: [],
    meta: null,
    loaded: false,
    loading: false,
    error: null,
  };

  const els = {};

  /* ─────────────────────────── 초기화 ─────────────────────────── */
  function init() {
    ['qHoldGrid', 'qWatchGrid', 'qKrGrid', 'qSummary', 'qUpdated', 'qGuide', 'qHoldCount', 'qWatchCount',
      'qKrCount', 'qLoading', 'qEmpty', 'quantumLayout'].forEach((id) => { els[id] = $(id); });
    if (!els.qHoldGrid) return;

    [els.qHoldGrid, els.qWatchGrid, els.qKrGrid].forEach((grid) => {
      if (!grid) return;
      grid.addEventListener('click', (e) => {
        const card = e.target.closest('.qcard');
        if (card) openDetail(card.dataset.symbol);
      });
      grid.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        const card = e.target.closest('.qcard');
        if (!card) return;
        e.preventDefault();
        openDetail(card.dataset.symbol);
      });
    });
  }

  /* ─────────────────────────── 데이터 ─────────────────────────── */
  async function load(force) {
    if (state.loading) return state.meta;
    if (state.loaded && !force) return state.meta;
    state.loading = true;
    state.error = null;
    paintState();
    try {
      const res = await fetch(force ? `${DATA_URL}?_=${Date.now()}` : DATA_URL, { cache: force ? 'no-store' : 'default' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      state.items = Array.isArray(data.items) ? data.items : [];
      state.meta = data;
      state.loaded = true;
      render();
    } catch (e) {
      state.error = e && e.message ? e.message : 'unknown';
      paintState();
    } finally {
      state.loading = false;
    }
    return state.meta;
  }

  function paintState() {
    if (!els.qLoading) return;
    const hasItems = state.items.length > 0;
    els.qLoading.hidden = hasItems || !!state.error;
    if (state.error && !hasItems) {
      els.qEmpty.hidden = false;
      els.qEmpty.textContent = '양자주 데이터를 읽지 못했습니다. 잠시 후 새로고침(R)을 눌러 주세요.';
    } else {
      els.qEmpty.hidden = true;
    }
  }

  /* ─────────────────────────── 그리기 ─────────────────────────── */
  function render() {
    const data = state.meta || {};
    if (els.qGuide && data.guide) els.qGuide.innerHTML = guideHtml(data.guide);
    if (els.qUpdated) {
      els.qUpdated.textContent = data.generatedAt ? `갱신 ${U.fmtDateTime(data.generatedAt)}` : '—';
      els.qUpdated.title = data.source ? `출처: ${data.source}` : '';
    }

    const items = state.items.filter((i) => i && i.symbol);
    const holding = items.filter((i) => i.holding);
    const kr = items.filter((i) => !i.holding && isKr(i));
    const extra = items.filter((i) => !i.holding && !isKr(i));

    if (els.qHoldGrid) els.qHoldGrid.innerHTML = holding.map(cardHtml).join('');
    if (els.qWatchGrid) els.qWatchGrid.innerHTML = extra.map(cardHtml).join('');
    if (els.qKrGrid) els.qKrGrid.innerHTML = kr.map(cardHtml).join('');
    if (els.qHoldCount) els.qHoldCount.textContent = String(holding.length);
    if (els.qWatchCount) els.qWatchCount.textContent = String(extra.length);
    if (els.qKrCount) els.qKrCount.textContent = String(kr.length);
    if (els.qWatchGrid && !extra.length) els.qWatchGrid.innerHTML = '<p class="muted q-grid-empty">추가 관련주가 없습니다.</p>';
    if (els.qKrGrid && !kr.length) els.qKrGrid.innerHTML = '<p class="muted q-grid-empty">국내 종목이 없습니다.</p>';

    if (els.qSummary) els.qSummary.innerHTML = summaryHtml(items, data.summary || {});
    paintState();
  }

  /** 가이드 문구에서 강조 대상(<b>…)만 살린다 — 나머지는 이스케이프 */
  function guideHtml(text) {
    return String(text)
      .split(/(<b>.*?<\/b>)/g)
      .map((part) => (/^<b>.*<\/b>$/.test(part)
        ? '<b>' + U.escapeHtml(part.slice(3, -4)) + '</b>'
        : U.escapeHtml(part)))
      .join('');
  }

  /** 국내(KRX) 종목인지 — group 표시가 없으면 통화·심볼로 판단한다 */
  function isKr(item) {
    if (item.group) return item.group === 'kr';
    if (item.currency === 'KRW') return true;
    return /\.(KQ|KS)$/i.test(String(item.symbol || ''));
  }

  function toneOf(item) {
    const t = item.status && item.status.tone;
    return ['buy', 'hot', 'watch', 'wait', 'avoid'].indexOf(t) >= 0 ? t : 'wait';
  }

  function summaryHtml(items, s) {
    const chips = [];
    const near = Number(s.nearCount || 0);
    const hot = Number(s.overheatCount || 0);
    const over = Number(s.oversoldCount || 0);
    const down = Number(s.downtrendCount || 0);
    const buy = Number(s.buyCount || 0);
    if (buy) chips.push(`<span class="qchip tone-buy">분할 참고 <b>${buy}</b></span>`);
    if (over) chips.push(`<span class="qchip tone-buy">RSI 과매도 <b>${over}</b></span>`);
    if (near) chips.push(`<span class="qchip tone-watch">저점 근접 <b>${near}</b></span>`);
    if (hot) chips.push(`<span class="qchip tone-hot">과매수 주의 <b>${hot}</b></span>`);
    if (down) chips.push(`<span class="qchip tone-avoid">하락 추세 <b>${down}</b></span>`);
    chips.push(`<span class="qchip">총 <b>${items.length}</b>종목</span>`);
    return chips.join('');
  }

  function distText(v) {
    if (v === null || v === undefined || !isFinite(v)) return '—';
    const n = Number(v);
    const sign = n > 0 ? '+' : '';
    return sign + n.toFixed(1) + '%' + (n > 0 ? ' 위' : '');
  }

  /** 지지선까지 거리 설명 — 지지선이 현재가 위면(양수) 이미 깨졌다는 뜻 */
  function distTitle(v) {
    if (v === null || v === undefined || !isFinite(v)) return '';
    const n = Number(v);
    if (Math.abs(n) < 0.05) return '지지선과 현재가가 거의 같습니다';
    return n < 0
      ? `지지선이 현재가보다 ${Math.abs(n).toFixed(1)}% 아래`
      : `지지선이 현재가보다 ${n.toFixed(1)}% 위 — 이미 아래로 이탈`;
  }

  function levelHtml(kicker, sub, level, isAlt, currency) {
    if (!level || level.value === null || level.value === undefined) return '';
    const d = level.distPct;
    return `<div class="qlevel${isAlt ? ' is-alt' : ''}">
        <span class="qk">${U.escapeHtml(kicker)}${sub ? `<small>${U.escapeHtml(sub)}</small>` : ''}</span>
        <span class="qv" title="${U.escapeHtml(distTitle(d))}">${U.fmtPrice(level.value, currency)}<em class="qdist">${distText(d)}</em></span>
      </div>`;
  }

  function cardHtml(item) {
    const tone = toneOf(item);
    const st = item.status || {};
    const s1 = item.support1 || {};
    const s2 = item.support2 || {};
    const chgCls = U.dirClass(item.changePercent);
    const hold = !!item.holding;
    const badges = [];
    if (hold) badges.push('<span class="qtag qtag-hold">보유</span>');
    if (item.note) badges.push(`<span class="qtag qtag-note">${U.escapeHtml(item.note)}</span>`);

    return `<article class="qcard" role="listitem" tabindex="0" data-symbol="${U.escapeHtml(item.symbol)}"
        data-tone="${tone}" data-holding="${hold ? 'true' : 'false'}"
        aria-label="${U.escapeHtml(item.name || item.symbol)} ${U.escapeHtml(item.symbol)} 상세 차트 열기">
      <div class="qcard-top">
        <div class="qid">
          <span class="qname">${U.escapeHtml(item.nameKo || item.name || item.symbol)}</span>
          <span class="qticker">${U.escapeHtml(item.ticker || item.symbol)}</span>
          ${badges.join('')}
        </div>
        <div class="qquote">
          <span class="qprice">${U.fmtPrice(item.price, item.currency)}</span>
          <span class="qchg ${chgCls}">${U.fmtPercent(item.changePercent)}</span>
        </div>
      </div>

      <div class="qstatus tone-${tone}" title="${U.escapeHtml(st.hint || '')}">
        <span class="qdot" aria-hidden="true"></span>${U.escapeHtml(st.label || '—')}
      </div>

      <div class="qlevels">
        ${levelHtml('1차 예상 저점', s1.label || 'MA20', s1, false, item.currency)}
        ${s1.alt ? levelHtml('└ 20일 저점', '', s1.alt, true, item.currency) : ''}
        ${levelHtml('2차 바닥', s2.label || '6개월 최저', s2, false, item.currency)}
      </div>

      <div class="qinds">
        <span>MA5 <b>${U.fmtPriceShort(item.ma5, item.currency)}</b></span>
        <span>MA20 <b>${U.fmtPriceShort(item.ma20, item.currency)}</b></span>
        <span class="${item.rsi14 >= 70 ? 'hot' : item.rsi14 <= 30 ? 'cool' : ''}">RSI14 <b>${item.rsi14 == null ? '—' : Number(item.rsi14).toFixed(1)}</b></span>
      </div>
      <div class="qspark" aria-hidden="true">${spark(item.spark, item.changePercent)}</div>
    </article>`;
  }

  /** 최근 30일 종가 스파크라인 (폭은 카드에 맞춰 늘린다) */
  function spark(values, changePct) {
    const list = (values || []).filter((v) => isFinite(v));
    if (list.length < 2) return '';
    const w = 300;
    const h = 34;
    const min = Math.min.apply(null, list);
    const max = Math.max.apply(null, list);
    const span = max - min || 1;
    const pts = list.map((v, i) => {
      const x = (i / (list.length - 1)) * w;
      const y = h - 2 - ((v - min) / span) * (h - 4);
      return x.toFixed(1) + ',' + y.toFixed(1);
    }).join(' ');
    const up = (list[list.length - 1] - list[0]) >= 0;
    const color = up ? 'var(--up)' : 'var(--down)';
    return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" width="100%" height="${h}">
        <polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"
          stroke-linejoin="round" stroke-linecap="round" opacity="0.85"/></svg>`;
  }

  /* ─────────────────────────── 이동 ─────────────────────────── */
  function openDetail(symbol) {
    const sym = String(symbol || '').toUpperCase();
    if (!sym) return;
    if (global.AppShell && global.AppShell.openStock) {
      global.AppShell.openStock(sym);
      return;
    }
    location.hash = '#stock=' + encodeURIComponent(sym);
  }

  function show() {
    if (!state.loaded && !state.loading) load(false);
  }

  global.Quantum = {
    init,
    load,
    show,
    render,
    get meta() { return state.meta; },
    get items() { return state.items.slice(); },
  };
})(window);
