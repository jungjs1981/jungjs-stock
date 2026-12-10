/* ==========================================================================
   quantum.js — ⚛️ 양자주 탭
   --------------------------------------------------------------------------
   public/data/quantum.json (scripts/quantum.py 가 생성) 을 읽어
   '보유 양자주 6종목', '추가 양자 관련주 4종목', '국내 양자보안 4종목'의
   저점·지지선 현황판을 세 섹션으로 나눠 그린다. (원화 종목은 '26,350원' 으로 표기)

   · 상단: 진입 가이드 한 줄 + 갱신 시각 + 요약 칩 + (로그인 시) 토스 보유 합산 평가손익
   · 카드는 '매수 타이밍 좋은 순'으로 놓는다 — 보유·추가 관련주·국내 세 섹션 모두
     (상태 buy → watch → wait → hot → avoid, 같으면 1차 예상 저점 가까운 순,
       거리가 비슷하면 2년 저점 백테이트 1달 승률 높은 순 — U.sortByTiming)
   · 카드에 2년 저점 타점 백테이트 한 줄(1달·2주 승률·평균 수익률·신호 횟수)을 붙인다
   · 토스 로그인(`jungjs1981@gmail.com`)이면 카드에 내 평단·수량·평가손익(수수료·세금 반영 후)을 붙인다.
     보유 정보는 오라클 제어 API `GET /api/toss-holdings`(holdings.js)에서 오고,
     없거나 실패하면 이 탭은 원래 화면(quantum.json) 그대로다 — 개인 계좌 정보는 저장하지 않는다.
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
    live: Object.create(null),   // symbol -> 실시간 시세(live.js /api/live-quotes)
    // 토스증권 실보유 — holdings.js 의 window.TossHoldings 가 채운다 (로그인한 브라우저만)
    toss: { status: 'idle', items: [], map: Object.create(null), totals: null, fx: null, at: null, error: '' },
  };

  const els = {};

  /* ─────────────────────────── 초기화 ─────────────────────────── */
  function init() {
    ['qHoldGrid', 'qWatchGrid', 'qKrGrid', 'qSummary', 'qUpdated', 'qGuide', 'qHoldCount', 'qWatchCount',
      'qKrCount', 'qLoading', 'qEmpty', 'quantumLayout', 'qTossBar', 'qLive'].forEach((id) => { els[id] = $(id); });
    if (!els.qHoldGrid) return;

    initToss();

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

  /* ─────────────────── 토스 실보유 (평단·평가손익) ─────────────────── */
  /** holdings.js 클라이언트에 붙는다 — app.js 도 같은 클라이언트를 쓴다(한 번만 받아 온다) */
  function initToss() {
    const api = global.TossHoldings;
    if (!api) return;
    if (typeof api.on === 'function') api.on(onTossChange);
    if (typeof api.init === 'function') api.init();
  }

  function onTossChange(snap) {
    if (!snap) return;
    const toss = state.toss;
    toss.status = snap.status;
    toss.items = snap.items || [];
    toss.map = Object.create(null);
    toss.items.forEach((h) => {
      const key = String((h && h.symbol) || '').toUpperCase();
      if (key) toss.map[key] = h;
    });
    toss.totals = snap.totals || null;
    toss.fx = snap.fx || null;
    toss.at = snap.at || null;
    toss.error = snap.error || '';
    if (state.items.length) render();      // 이미 그려 둔 카드에 보유 줄을 붙인다
  }

  /** 심볼로 내 보유 찾기 — 034020.KS 같은 사이트 표기와 토스의 034020 을 같이 본다 */
  function tossOf(symbol) {
    const key = String(symbol || '').toUpperCase();
    if (!key) return null;
    const map = state.toss.map;
    if (map[key]) return map[key];
    const base = key.split('.')[0];
    return map[base] || null;
  }

  function moneyText(v, currency, signed) {
    if (v === null || v === undefined || !isFinite(v)) return '—';
    const abs = Math.abs(v);
    const sign = v < 0 ? '−' : (signed && v > 0 ? '+' : '');
    if (currency === 'KRW') return sign + Math.round(abs).toLocaleString('ko-KR') + '원';
    const digits = signed ? 2 : (abs >= 1 ? 2 : 4);
    return sign + '$' + abs.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  /** 수량 — 107.165069 → '107.17주', 116 → '116주', 0.186634 → '0.1866주' */
  function qtyText(v) {
    if (v === null || v === undefined || !isFinite(v)) return '—';
    const abs = Math.abs(v);
    const digits = abs >= 1000 ? 0 : abs >= 1 ? 2 : 4;
    const text = v.toLocaleString('ko-KR', { minimumFractionDigits: 0, maximumFractionDigits: digits });
    return text + '주';
  }

  function clockText(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString('ko-KR', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hour12: false });
  }

  /** 카드 안 '내 평단·수량·평가손익' — 수수료·세금 차감 후(amountAfterCost·rateAfterCost) 기준 */
  function ownHtml(h) {
    const rate = h.profitRateAfterCost !== null && h.profitRateAfterCost !== undefined
      ? h.profitRateAfterCost : h.profitRate;
    const profit = h.profitAfterCost !== null && h.profitAfterCost !== undefined
      ? h.profitAfterCost : h.profit;
    const cls = U.dirClass(profit);
    const day = h.dayProfit == null ? ''
      : ` · 오늘 ${moneyText(h.dayProfit, h.currency, true)}${h.dayRate == null ? '' : ' (' + U.fmtPercent(h.dayRate) + ')'}`;
    const title = `토스증권 보유 · ${qtyText(h.qty)} · 평단 ${moneyText(h.avgPrice, h.currency, false)}`
      + ` · 평가손익 ${moneyText(profit, h.currency, true)}${rate == null ? '' : ' (' + U.fmtPercent(rate) + ')'}`
      + ' · 수수료·세금 차감 후' + day;
    return `<div class="qown" title="${U.escapeHtml(title)}">
        <div class="qown-top">
          <span class="qown-k">내 평단</span>
          <b>${moneyText(h.avgPrice, h.currency, false)}</b>
          <span class="qown-qty">${qtyText(h.qty)}</span>
        </div>
        <div class="qown-pnl ${cls}">
          <span class="qown-k">평가손익</span>
          <b>${moneyText(profit, h.currency, true)}</b>
          <em>${rate === null || rate === undefined ? '—' : U.fmtPercent(rate)}</em>
        </div>
      </div>`;
  }

  /** 양자주 탭 상단 요약 바 — 보유 양자주 전체 합산 평가손익(달러 + 원화 환산) */
  function renderTossBar(items) {
    const box = els.qTossBar;
    if (!box) return;
    const rows = items.map((i) => tossOf(i.symbol)).filter(Boolean);
    if (!rows.length) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    let usdProfit = 0, usdBasis = 0, krwProfit = 0, krwBasis = 0;
    let hasUsd = false, hasKrw = false;
    rows.forEach((h) => {
      const profit = h.profitAfterCost !== null && h.profitAfterCost !== undefined ? h.profitAfterCost : h.profit;
      if (h.currency === 'KRW') {
        hasKrw = true;
        if (isFinite(profit)) krwProfit += profit;
        if (isFinite(h.purchaseAmount)) krwBasis += h.purchaseAmount;
      } else {
        hasUsd = true;
        if (isFinite(profit)) usdProfit += profit;
        if (isFinite(h.purchaseAmount)) usdBasis += h.purchaseAmount;
      }
    });
    const usdRate = usdBasis > 0 ? (usdProfit / usdBasis) * 100 : null;
    const krwRate = krwBasis > 0 ? (krwProfit / krwBasis) * 100 : null;
    const mainRate = hasUsd ? usdRate : krwRate;
    const mainProfit = hasUsd ? usdProfit : krwProfit;
    const cls = U.dirClass(mainProfit);
    const fx = state.toss.fx && isFinite(state.toss.fx.usdkrw) ? state.toss.fx.usdkrw : null;
    const krwApprox = fx ? Math.round(usdProfit * fx) + (hasKrw ? Math.round(krwProfit) : 0) : null;

    const bits = [];
    bits.push(`<span class="qtoss-head">💼 토스 보유 <b>${rows.length}</b>종목</span>`);
    bits.push(`<span class="qtoss-pnl ${cls}"><span class="qtoss-k">합산</span>`
      + `<b>${moneyText(mainProfit, hasUsd ? 'USD' : 'KRW', true)}</b>`
      + `<em>${mainRate == null ? '—' : U.fmtPercent(mainRate)}</em></span>`);
    if (hasKrw && hasUsd) {
      bits.push(`<span class="qtoss-krw">${moneyText(krwProfit, 'KRW', true)}</span>`);
    }
    if (krwApprox !== null && (hasUsd || hasKrw)) {
      bits.push(`<span class="qtoss-krw">≈ ₩${Math.round(krwApprox).toLocaleString('ko-KR')}</span>`);
    }
    const at = state.toss.at ? clockText(state.toss.at) : '';
    if (at) bits.push(`<span class="qtoss-at">${U.escapeHtml(at)} 기준</span>`);
    box.innerHTML = bits.join('');
    box.title = `토스증권 실보유 ${rows.length}종목 합산 — 수수료·세금 차감 후 금액과 수익률`
      + (fx ? ` · 환율 ${Math.round(fx).toLocaleString('ko-KR')}원` : '');
    box.hidden = false;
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
    const holding = U.sortByTiming(items.filter((i) => i.holding));
    const kr = U.sortByTiming(items.filter((i) => !i.holding && isKr(i)));
    const extra = U.sortByTiming(items.filter((i) => !i.holding && !isKr(i)));

    if (els.qHoldGrid) els.qHoldGrid.innerHTML = holding.map((i) => cardHtml(i)).join('');
    if (els.qWatchGrid) els.qWatchGrid.innerHTML = extra.map((i) => cardHtml(i)).join('');
    if (els.qKrGrid) els.qKrGrid.innerHTML = kr.map((i) => cardHtml(i)).join('');
    if (els.qHoldCount) els.qHoldCount.textContent = String(holding.length);
    if (els.qWatchCount) els.qWatchCount.textContent = String(extra.length);
    if (els.qKrCount) els.qKrCount.textContent = String(kr.length);
    if (els.qWatchGrid && !extra.length) els.qWatchGrid.innerHTML = '<p class="muted q-grid-empty">추가 관련주가 없습니다.</p>';
    if (els.qKrGrid && !kr.length) els.qKrGrid.innerHTML = '<p class="muted q-grid-empty">국내 종목이 없습니다.</p>';

    if (els.qSummary) els.qSummary.innerHTML = summaryHtml(items, data.summary || {});
    renderTossBar(items);
    paintState();
    paintLive();
    requestLive();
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

  function levelHtml(kicker, sub, level, isAlt, currency, item, key) {
    if (!level || level.value === null || level.value === undefined) return '';
    const d = item ? distOf(level, item) : level.distPct;
    return `<div class="qlevel${isAlt ? ' is-alt' : ''}"${key ? ` data-lv="${key}"` : ''}>
        <span class="qk">${U.escapeHtml(kicker)}${sub ? `<small>${U.escapeHtml(sub)}</small>` : ''}</span>
        <span class="qv" title="${U.escapeHtml(distTitle(d))}">${U.fmtPrice(level.value, currency)}<em class="qdist">${distText(d)}</em></span>
      </div>`;
  }

  /* ─────────────────── 실시간 시세(live.js) 반영 ─────────────────── */

  /** 카드에 쓸 현재가 — 실시간 시세가 있으면 그 값 */
  function priceOf(item) {
    const q = item ? state.live[String(item.symbol).toUpperCase()] : null;
    return q && isFinite(q.price) ? Number(q.price) : (item ? item.price : null);
  }

  /** 카드에 쓸 등락률 */
  function pctOf(item) {
    const q = item ? state.live[String(item.symbol).toUpperCase()] : null;
    return q && isFinite(q.changePercent) ? Number(q.changePercent) : (item ? item.changePercent : null);
  }

  /** 지지선까지 거리(%) — 실시간 현재가 기준으로 다시 계산 */
  function distOf(level, item) {
    if (!level || level.value === null || level.value === undefined) return null;
    const p = priceOf(item);
    if (!p || !isFinite(p)) return level.distPct;
    return (Number(level.value) / p - 1) * 100;
  }

  function quoteHtml(item) {
    const pct = pctOf(item);
    return `<span class="qprice">${U.fmtPrice(priceOf(item), item.currency)}</span>`
      + `<span class="qchg ${U.dirClass(pct)}">${U.fmtPercent(pct)}</span>`;
  }

  /** 카드마다 현재가·등락률·지지선 거리만 새 값으로(카드 순서·스크롤은 그대로) */
  function patchCards() {
    [els.qHoldGrid, els.qWatchGrid, els.qKrGrid].forEach((grid) => {
      if (!grid) return;
      grid.querySelectorAll('.qcard').forEach((card) => {
        const sym = String(card.dataset.symbol || '').toUpperCase();
        if (!state.live[sym]) return;
        const item = state.items.find((i) => String(i.symbol).toUpperCase() === sym);
        if (!item) return;
        const box = card.querySelector('.qquote');
        if (box) box.innerHTML = quoteHtml(item);
        card.querySelectorAll('.qlevel[data-lv]').forEach((node) => {
          const key = node.getAttribute('data-lv');
          const level = key === 's2' ? item.support2
            : key === 's1alt' ? (item.support1 || {}).alt
            : item.support1;
          if (!level) return;
          const d = distOf(level, item);
          const em = node.querySelector('.qdist');
          if (em) em.textContent = distText(d);
          const qv = node.querySelector('.qv');
          if (qv) qv.title = distTitle(d);
        });
      });
    });
  }

  /** 상단 '● 실시간 HH:MM' */
  function paintLive() {
    const box = els.qLive;
    if (!box) return;
    const L = global.LiveQuotes;
    const has = state.items.some((i) => state.live[String(i.symbol).toUpperCase()]);
    if (!L || !has || !L.lastAt) {
      box.hidden = true;
      box.textContent = '';
      return;
    }
    box.textContent = L.label();
    box.title = L.title();
    box.hidden = false;
  }

  /** 지금 보이는 종목의 실시간 시세 받아 오기 */
  function requestLive(force) {
    const L = global.LiveQuotes;
    if (!L || !L.enabled || !state.loaded) return;
    const syms = state.items.map((i) => i.symbol);
    if (syms.length) L.refresh(syms, { force: !!force });
  }

  /** live.js 가 부른다 — 실시간 시세를 카드에 반영 */
  function applyLive(map) {
    if (!map) return 0;
    let n = 0;
    Object.keys(map).forEach((sym) => {
      const q = map[sym];
      if (!q || !isFinite(q.price) || Number(q.price) <= 0) return;
      state.live[String(sym).toUpperCase()] = q;
      n += 1;
    });
    if (n) {
      patchCards();
      paintLive();
    }
    return n;
  }

  function cardHtml(item) {
    const tone = toneOf(item);
    const st = item.status || {};
    const s1 = item.support1 || {};
    const s2 = item.support2 || {};
    const hold = !!item.holding;
    const own = tossOf(item.symbol);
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
          ${quoteHtml(item)}
        </div>
      </div>

      <div class="qstatus tone-${tone}" title="${U.escapeHtml(st.hint || '')}">
        <span class="qdot" aria-hidden="true"></span>${U.escapeHtml(st.label || '—')}
      </div>

      ${own ? ownHtml(own) : ''}
      ${item.backtest ? U.backtestHtml(item.backtest, 'q-bt') : ''}
      <div class="qlevels">
        ${levelHtml('1차 예상 저점', s1.label || 'MA20', s1, false, item.currency, item, 's1')}
        ${s1.alt ? levelHtml('└ 20일 저점', '', s1.alt, true, item.currency, item, 's1alt') : ''}
        ${levelHtml('2차 바닥', s2.label || '6개월 최저', s2, false, item.currency, item, 's2')}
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
    tossOf,
    applyLive,
    requestLive,
    get meta() { return state.meta; },
    get items() { return state.items.slice(); },
    get toss() {
      return { status: state.toss.status, count: state.toss.items.length,
               at: state.toss.at, fx: state.toss.fx };
    },
  };
})(window);
