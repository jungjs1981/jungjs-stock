/* ==========================================================================
   watchlist.js — ⭐ 종수 관심종목 탭
   --------------------------------------------------------------------------
   public/data/watchlist.json (scripts/watchlist.py 가 생성) 을 읽어
   사용자가 직접 고른 관심종목의 '저점·지지선 현황'을 그린다.
   카드 모양·계산 기준은 ⚛️ 양자주 탭(quantum.js / quantum.py)과 같고,
   스파크라인만 최근 6개월(약 126거래일) 종가로 그린다.

   · 상단: 진입 가이드 한 줄 + 갱신 시각 + 요약 칩
   · 💼 보유 종목 / 👀 지켜보는 종목 두 섹션 (해당 종목이 없으면 섹션을 숨긴다)
   · 보유 카드에는 '보유' 배지와 강조 테두리
   · 카드를 누르면 #stock=SYMBOL 상세 차트로 이동한다 (주식 탭이 그 화면을 그린다)
   ========================================================================== */
(function (global) {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const U = global.U;
  const CFG = global.APP_CONFIG || {};
  const DATA_URL = CFG.watchlistDataUrl || 'data/watchlist.json';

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
    ['wHoldGrid', 'wWatchGrid', 'wSummary', 'wUpdated', 'wGuide', 'wHoldCount', 'wWatchCount',
      'wHoldSection', 'wWatchSection', 'wLoading', 'wEmpty', 'watchlistLayout'].forEach((id) => { els[id] = $(id); });
    if (!els.wHoldGrid) return;

    [els.wHoldGrid, els.wWatchGrid].forEach((grid) => {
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
    if (!els.wLoading) return;
    const hasItems = state.items.length > 0;
    els.wLoading.hidden = hasItems || !!state.error;
    if (state.error && !hasItems) {
      els.wEmpty.hidden = false;
      els.wEmpty.textContent = '관심종목 데이터를 읽지 못했습니다. 잠시 후 새로고침(R)을 눌러 주세요.';
    } else {
      els.wEmpty.hidden = true;
    }
  }

  /* ─────────────────────────── 그리기 ─────────────────────────── */
  function render() {
    const data = state.meta || {};
    if (els.wGuide && data.guide) els.wGuide.textContent = data.guide;
    if (els.wUpdated) {
      els.wUpdated.textContent = data.generatedAt ? `갱신 ${U.fmtDateTime(data.generatedAt)}` : '—';
      els.wUpdated.title = data.source ? `출처: ${data.source}` : '';
    }

    const items = state.items.filter((i) => i && i.symbol);
    const holding = items.filter((i) => i.holding);
    const watching = items.filter((i) => !i.holding);

    fillSection(els.wHoldSection, els.wHoldGrid, els.wHoldCount, holding, '보유 종목이 없습니다.');
    fillSection(els.wWatchSection, els.wWatchGrid, els.wWatchCount, watching, '지켜보는 종목이 없습니다.');
    if (els.wSummary) els.wSummary.innerHTML = summaryHtml(items, data.summary || {});
    paintState();
  }

  /** 한 섹션 채우기 — 종목이 없으면 섹션 자체를 숨긴다 */
  function fillSection(section, grid, count, list, emptyText) {
    if (count) count.textContent = String(list.length);
    if (grid) grid.innerHTML = list.length ? list.map(cardHtml).join('') : `<p class="muted q-grid-empty">${U.escapeHtml(emptyText)}</p>`;
    if (section) section.hidden = list.length === 0;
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

      ${item.pick ? `<p class="w-pick"><span class="w-pick-k">추천 사유</span>${U.escapeHtml(item.pick)}</p>` : ''}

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

  /** 최근 6개월 종가 스파크라인 (폭은 카드에 맞춰 늘린다) */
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

  global.Watchlist = {
    init,
    load,
    show,
    render,
    get meta() { return state.meta; },
    get items() { return state.items.slice(); },
  };
})(window);
