/* ==========================================================================
   watchlist.js — ⭐ 종수 관심종목 탭
   --------------------------------------------------------------------------
   public/data/watchlist.json (scripts/watchlist.py 가 생성) 을 읽어
   사용자가 직접 고른 관심종목의 '저점·지지선 현황'을 그린다.
   카드 모양·계산 기준은 ⚛️ 양자주 탭(quantum.js / quantum.py)과 같고,
   스파크라인만 최근 6개월(약 126거래일) 종가로 그린다.

   · 상단: 진입 가이드 한 줄 + 갱신 시각 + 시장 필터(전체 / 🇰🇷 국내 / 🇺🇸 미국) + 요약 칩
     — 필터는 주식 탭의 시장 필터 칩과 같은 모양(seg)이고, 보유·지켜보는 섹션과
       요약 칩 숫자가 모두 지금 고른 시장 기준으로 다시 계산된다.
       국내/미국 구분은 group("kr"·"us") → 심볼(.KS·.KQ) → currency(KRW) 순으로 본다.
   · 💼 보유 종목 / 👀 지켜보는 종목 두 섹션 (해당 종목이 없으면 섹션을 숨긴다)
   · 두 섹션 모두 '매수 타이밍 좋은 순'으로 정렬한다 (U.sortByTiming)
     — 상태 buy → watch → wait → hot → avoid, 같으면 1차 예상 저점(MA20)에 가까운 순,
       거리가 비슷하면 2년 저점 백테스트 1달 승률이 높은 순
   · 카드에 2년 저점 타점 백테스트 한 줄(1달·2주 승률·평균 수익률·신호 횟수)을 붙인다
   · 보유 카드에는 '보유' 배지와 강조 테두리
   · 카드를 누르면 #stock=SYMBOL 상세 차트로 이동한다 (주식 탭이 그 화면을 그린다)
   · 카드의 × (w-del) 는 관심종목에서 빼기 — 로그인·서버 저장은 watchlist-admin.js 가 맡는다.
   · 로그인한 브라우저에서는 서버가 합친 목록(기본 − 뺀 것 + 넣은 것)을 applyRemote 로 받아 그린다.
   ========================================================================== */
(function (global) {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const U = global.U;
  const CFG = global.APP_CONFIG || {};
  const DATA_URL = CFG.watchlistDataUrl || 'data/watchlist.json';

  /** 시장 필터 — 주식 탭의 전체·국내·미국과 같은 세 가지 */
  const MARKETS = ['all', 'kr', 'us'];
  const MARKET_NAME = { all: '전체', kr: '국내', us: '미국' };

  const state = {
    items: [],
    meta: null,
    loaded: false,
    loading: false,
    error: null,
    remote: false,        // 로그인해 서버 목록(기본 − 뺀 것 + 넣은 것)을 쓰는 중인지
    loadSeq: 0,           // 경합 방지 — 늦게 도착한 정적 목록이 서버 목록을 덮지 않게
    market: 'all',        // 전체 / kr / us — 지난번에 고른 값은 Store 설정에 남긴다
    live: Object.create(null),   // symbol -> 실시간 시세(live.js /api/live-quotes)
  };

  /** 로그인 상태에서 서버 관심종목을 받아 오는 함수 (watchlist-admin.js 가 꽂는다) */
  let remoteLoader = null;

  const els = {};

  /* ─────────────────────────── 초기화 ─────────────────────────── */
  function init() {
    ['wHoldGrid', 'wWatchGrid', 'wSummary', 'wUpdated', 'wGuide', 'wHoldCount', 'wWatchCount',
      'wHoldSection', 'wWatchSection', 'wLoading', 'wEmpty', 'watchlistLayout', 'wMarketSeg', 'wLive',
      'wTossBar'].forEach((id) => { els[id] = $(id); });
    if (!els.wHoldGrid) return;

    state.market = savedMarket();
    if (els.wMarketSeg) {
      els.wMarketSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-market]');
        if (b) setMarket(b.dataset.market);
      });
      paintMarket(state.items);        // 데이터가 오기 전에도 전체/국내/미국 버튼 모양은 맞춰 둔다
    }

    [els.wHoldGrid, els.wWatchGrid].forEach((grid) => {
      if (!grid) return;
      grid.addEventListener('click', (e) => {
        if (e.target.closest('.w-del')) return;      // 빼기 버튼은 watchlist-admin.js 가 처리한다
        const card = e.target.closest('.qcard');
        if (card) openDetail(card.dataset.symbol);
      });
      grid.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        if (e.target.closest('.w-del')) return;
        const card = e.target.closest('.qcard');
        if (!card) return;
        e.preventDefault();
        openDetail(card.dataset.symbol);
      });
    });
  }

  /* ─────────────────────── 시장 구분·필터 ─────────────────────── */

  /** 종목이 국내(kr)인지 미국(us)인지 — group → 심볼(.KS/.KQ) → currency 순으로 본다 */
  function marketOf(item) {
    if (!item) return 'us';
    const g = String(item.group || '').toLowerCase();
    if (g === 'kr' || g === 'us') return g;
    if (U.isKR(item.symbol)) return 'kr';
    const cur = String(item.currency || '').toUpperCase();
    if (cur === 'KRW') return 'kr';
    if (cur === 'USD') return 'us';
    return String(item.market || '').toUpperCase() === 'KR' ? 'kr' : 'us';
  }

  /** 지금 고른 시장에 맞는 종목만 */
  function visibleItems(list) {
    const all = list || state.items;
    if (state.market === 'all') return all;
    return all.filter((i) => marketOf(i) === state.market);
  }

  function savedMarket() {
    let v = 'all';
    try {
      const st = global.Store;
      v = st && st.setting ? st.setting('watchMarket', 'all') : localStorage.getItem('sajong.watchMarket');
    } catch (e) { v = 'all'; }
    return MARKETS.indexOf(v) >= 0 ? v : 'all';
  }

  /** 필터 버튼 — 선택 표시와 시장별 개수(전체 12 · 국내 2 · 미국 10) */
  function paintMarket(list) {
    const seg = els.wMarketSeg;
    if (!seg) return;
    const items = list || [];
    const counts = { all: items.length, kr: 0, us: 0 };
    items.forEach((i) => { counts[marketOf(i)] += 1; });
    seg.querySelectorAll('button[data-market]').forEach((b) => {
      const key = MARKETS.indexOf(b.dataset.market) >= 0 ? b.dataset.market : 'all';
      const on = key === state.market;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      const n = b.querySelector('.n');
      if (n) n.textContent = String(counts[key]);
    });
  }

  /** 필터 바꾸기 — 기억해 두고(폰·PC 각자) 화면을 다시 그린다 */
  function setMarket(market) {
    const next = MARKETS.indexOf(market) >= 0 ? market : 'all';
    state.market = next;
    try {
      if (global.Store && global.Store.setSetting) global.Store.setSetting('watchMarket', next);
      else localStorage.setItem('sajong.watchMarket', next);
    } catch (e) { /* 저장이 안 되어도 화면은 바뀐다 */ }
    if (state.loaded) render();
    else paintMarket(state.items);
  }

  /** 새로 담은 종목이 지금 필터에 가려지면 '전체'로 되돌려 보이게 한다 */
  function revealSymbol(symbol) {
    const sym = String(symbol || '').toUpperCase();
    const hit = state.items.find((i) => String(i.symbol).toUpperCase() === sym);
    if (!hit) return false;
    if (state.market !== 'all' && marketOf(hit) !== state.market) {
      setMarket('all');
      return true;
    }
    return false;
  }

  /* ─────────────────────────── 데이터 ─────────────────────────── */
  async function load(force) {
    // 로그인 상태 — 서버가 합친 목록을 다시 받는다 (새로고침 버튼도 이 길로 온다)
    if (state.remote && remoteLoader) {
      try {
        await remoteLoader(force);
        requestLive();
      } catch (e) {
        state.error = e && e.message ? e.message : 'unknown';
        paintState();
      }
      return state.meta;
    }
    if (state.loading) return state.meta;
    if (state.loaded && !force) return state.meta;
    state.loading = true;
    state.error = null;
    paintState();
    const seq = ++state.loadSeq;
    try {
      const res = await fetch(force ? `${DATA_URL}?_=${Date.now()}` : DATA_URL, { cache: force ? 'no-store' : 'default' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      // 응답을 기다리는 사이 로그인 목록(토스 보유 포함)이 먼저 도착했으면 이 정적 응답은 버린다.
      if (state.remote || seq !== state.loadSeq) return state.meta;
      state.items = Array.isArray(data.items) ? data.items : [];
      state.meta = data;
      state.loaded = true;
      render();
    } catch (e) {
      if (state.remote || seq !== state.loadSeq) return state.meta;
      state.error = e && e.message ? e.message : 'unknown';
      paintState();
    } finally {
      state.loading = false;
    }
    return state.meta;
  }

  function paintState(visible) {
    if (!els.wLoading) return;
    const list = visible || state.items;
    const hasItems = list.length > 0;
    els.wLoading.hidden = hasItems || state.loaded || !!state.error;
    if (state.error && !state.items.length) {
      els.wEmpty.hidden = false;
      els.wEmpty.textContent = '관심종목 데이터를 읽지 못했습니다. 잠시 후 새로고침(R)을 눌러 주세요.';
    } else if (state.loaded && !hasItems) {
      els.wEmpty.hidden = false;
      els.wEmpty.textContent = state.market === 'all'
        ? '관심종목이 비었습니다. 위 검색창에서 종목을 찾아 넣어 보세요.'
        : `${MARKET_NAME[state.market]} 관심종목이 아직 없습니다. 필터를 “전체”로 바꿔 보세요.`;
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

    const all = state.items.filter((i) => i && i.symbol);
    const items = visibleItems(all);            // 지금 고른 시장(전체/국내/미국)만
    const holding = sortByTiming(items.filter((i) => i.holding));
    const watching = sortByTiming(items.filter((i) => !i.holding));

    fillSection(els.wHoldSection, els.wHoldGrid, els.wHoldCount, holding,
      state.market === 'all' ? '보유 종목이 없습니다.' : `${MARKET_NAME[state.market]} 보유 종목이 없습니다.`);
    fillSection(els.wWatchSection, els.wWatchGrid, els.wWatchCount, watching,
      state.market === 'all' ? '지켜보는 종목이 없습니다.' : `${MARKET_NAME[state.market]} 지켜보는 종목이 없습니다.`);
    if (els.wSummary) els.wSummary.innerHTML = summaryHtml(items, summarize(items));
    if (els.wTossBar) {
      const html = tossBarHtml(data.toss);
      els.wTossBar.innerHTML = html;
      els.wTossBar.hidden = !html;
    }
    paintMarket(all);
    paintState(items);
    paintLive();
    requestLive();
  }

  /* ─────────────────── 내 토스 보유(평단·수량·평가손익) ───────────────────
     토스증권 계좌에서 산 종목은 오라클 서버가 item.toss 에 값(숫자)을 담아 보낸다.
     양자주 탭(quantum.js)의 보유 줄과 같은 모양으로 그린다. */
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
    return v.toLocaleString('ko-KR', { minimumFractionDigits: 0, maximumFractionDigits: digits }) + '주';
  }

  /** 카드의 '내 평단 · 평가손익' 줄 — 토스 값이 없으면 빈 문자열 */
  function ownHtml(h) {
    if (!h || (h.avgPrice == null && h.profit == null)) return '';
    const rate = h.profitRate;
    const profit = h.profit;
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

  /** 'HH:MM' — 토스 응답 시각(ISO)을 짧게 */
  function clockText(iso) {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    const p = (n) => String(n).padStart(2, '0');
    return p(d.getHours()) + ':' + p(d.getMinutes());
  }

  /** 상단 토스 보유 합산 바 — 서버 payload.toss (로그인 + 보유가 있을 때만) */
  function tossBarHtml(toss) {
    if (!toss || !toss.available || !Number(toss.count)) return '';
    const t = toss.totals || {};
    const num = (v) => {
      if (v === null || v === undefined || v === '') return null;
      const n = Number(v);
      return isFinite(n) ? n : null;
    };
    const bits = [`<span class="qtoss-head">💼 토스 보유 <b>${Number(toss.count)}</b>종목</span>`];
    const krw = num(t.profit_loss_after_cost_krw) !== null ? num(t.profit_loss_after_cost_krw) : num(t.profit_loss_krw);
    const usd = num(t.profit_loss_after_cost_usd) !== null ? num(t.profit_loss_after_cost_usd) : num(t.profit_loss_usd);
    if (krw !== null) {
      bits.push(`<span class="qtoss-pnl ${U.dirClass(krw)}"><span class="qtoss-k">평가손익</span>`
        + `<b>${moneyText(krw, 'KRW', true)}</b></span>`);
    }
    if (usd !== null) {
      bits.push(`<span class="qtoss-pnl ${U.dirClass(usd)}"><b>${moneyText(usd, 'USD', true)}</b></span>`);
    }
    if (toss.at) bits.push(`<span class="qtoss-at">${U.escapeHtml(clockText(toss.at))} 기준</span>`);
    return bits.join('');
  }

  /** 요약 칩 숫자 — 서버 summary 와 같은 규칙을 지금 보이는 종목으로 다시 센다 */
  function summarize(items) {
    const s = { holdingCount: 0, extraCount: 0, buyCount: 0, nearCount: 0,
      oversoldCount: 0, overheatCount: 0, downtrendCount: 0 };
    (items || []).forEach((i) => {
      const st = (i && i.status) || {};
      if (i && i.holding) s.holdingCount += 1; else s.extraCount += 1;
      if (['near_ma20', 'ma_recovery', 'rsi_rebound'].indexOf(st.code) >= 0) s.nearCount += 1;
      if (st.code === 'rsi_oversold') s.oversoldCount += 1;
      if (st.code === 'downtrend') s.downtrendCount += 1;
      if (st.tone === 'buy') s.buyCount += 1;
      if (st.tone === 'hot') s.overheatCount += 1;
    });
    return s;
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

  /** 매수 타이밍 순서 — utils.js 의 U.sortByTiming (상태 → 저점 근접 → 2년 승률) 을 그대로 쓴다 */
  const sortByTiming = (list) => U.sortByTiming(list);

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

  /** 카드에 쓸 등락률 — 실시간 시세가 있으면 그 값 */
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

  /** 카드마다 현재가·등락률과 1차/2차 지지선 거리만 새 값으로 바꾼다(순서·스크롤 유지) */
  function patchCards() {
    [els.wHoldGrid, els.wWatchGrid].forEach((grid) => {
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

  /** 상단 '● 실시간 HH:MM' — 실시간 값이 하나라도 붙었을 때만 */
  function paintLive() {
    const box = els.wLive;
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

  /** 지금 보이는 종목의 실시간 시세를 받아 온다(20초 안에 받은 종목은 건너뜀) */
  function requestLive(force) {
    const L = global.LiveQuotes;
    if (!L || !L.enabled || !state.loaded) return;
    const syms = visibleItems(state.items).map((i) => i.symbol);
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
    const own = item.tossHolding ? item.toss : null;
    const badges = [];
    if (hold) badges.push('<span class="qtag qtag-hold">보유</span>');
    if (item.tossHolding) {
      badges.push('<span class="qtag qtag-toss" title="토스증권 계좌에서 자동으로 들어온 종목 — 전량 매도하면 빠집니다">토스</span>');
    }
    if (item.note) badges.push(`<span class="qtag qtag-note">${U.escapeHtml(item.note)}</span>`);

    return `<article class="qcard" role="listitem" tabindex="0" data-symbol="${U.escapeHtml(item.symbol)}"
        data-tone="${tone}" data-holding="${hold ? 'true' : 'false'}" data-toss="${item.tossHolding ? 'true' : 'false'}"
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

      <div class="w-statusrow">
        <div class="qstatus tone-${tone}" title="${U.escapeHtml(st.hint || '')}">
          <span class="qdot" aria-hidden="true"></span>${U.escapeHtml(st.label || '—')}
        </div>
        ${item.tossHolding ? '' : `<button type="button" class="w-del" data-remove="${U.escapeHtml(item.symbol)}"
          aria-label="${U.escapeHtml(item.name || item.symbol)} 관심종목에서 빼기" title="관심종목에서 빼기">×</button>`}
      </div>

      ${ownHtml(own)}
      ${item.pick ? `<p class="w-pick"><span class="w-pick-k">추천 사유</span>${U.escapeHtml(item.pick)}</p>` : ''}
      ${item.backtest ? U.backtestHtml(item.backtest, 'w-bt') : ''}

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
    if (state.remote && remoteLoader) {
      load(false);                     // 탭에 들어올 때 최신 값으로 (내부에서 15초 스로틀)
      return;
    }
    if (!state.loaded && !state.loading) load(false);
  }

  /** 로그인 서버(오라클)가 합친 목록으로 갈아 끼운다 */
  function applyRemote(payload) {
    if (!payload || !Array.isArray(payload.items)) return false;
    state.remote = true;
    state.loadSeq += 1;            // 진행 중이던 정적 목록 요청은 무효로
    state.items = payload.items.filter((i) => i && i.symbol);
    state.meta = payload;
    state.loaded = true;
    state.error = null;
    render();
    return true;
  }

  /** 서버 목록을 쓰는 중인지 (로그인/로그아웃에 따라) */
  function setRemoteMode(on) {
    const next = !!on;
    if (state.remote === next) return;
    state.remote = next;
    if (!next) {
      // 로그아웃 — 다시 정적 watchlist.json 으로 (읽는 동안 기존 카드는 그대로 둔다)
      state.loaded = false;
      state.meta = null;
      load(true);
    }
  }

  function setRemoteLoader(fn) {
    remoteLoader = typeof fn === 'function' ? fn : null;
  }

  global.Watchlist = {
    init,
    load,
    show,
    render,
    sortByTiming,
    applyRemote,
    setRemoteMode,
    setRemoteLoader,
    setMarket,
    revealSymbol,
    marketOf,
    summarize,
    applyLive,
    requestLive,
    get meta() { return state.meta; },
    get items() { return state.items.slice(); },
    get remote() { return state.remote; },
    get market() { return state.market; },
    get visible() { return visibleItems(state.items).slice(); },
  };
})(window);
