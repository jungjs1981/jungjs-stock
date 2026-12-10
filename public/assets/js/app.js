/* ==========================================================================
   app.js — 화면 조립과 상호작용
   --------------------------------------------------------------------------
   주식 탭은 두 화면으로 나뉜다.
     ① 전체 목록(#stockListView) — index.json 의 모든 종목을 카드로 보여 준다.
        필터(전체/국내/미국/★관심/💼보유/매수 우위/🔥스윙) · 정렬(매수 타이밍순/등락률순/기본순)
        매수 타이밍순(기본) = 스윙 추천·매수 우위 → 관망 → 매도 우위, 같은 묶음은 2년 승률·점수 높은 순
        한투 보유 종목(holdings.js)은 어떤 필터·정렬에서도 맨 위에 `보유` 배지로 온다.
     ② 종목 상세(#stockView)     — 카드를 누르면 #stock=SYMBOL 해시로 전환.
        브라우저 뒤로가기와 '← 전체 목록' 버튼이 모두 목록으로 돌아온다.
   코인(빗썸) 탭은 coinview.js 가 따로 조립하고 이 파일은 탭 전환만 담당한다.
   ========================================================================== */
(function (global) {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const U = global.U;
  const CFG = global.APP_CONFIG || {};
  const BASE_TITLE = '주식·코인 분석 대시보드 · 국내·미국·빗썸';

  const FILTERS = ['all', 'kr', 'us', 'watch', 'hold', 'buy', 'swing'];
  const SORTS = ['signal', 'change', 'default'];
  const SIGNAL_LABELS = { buy: '매수 우위', neutral: '중립', sell: '매도 주의' };
  const SWING_BADGE = { short: '🔥 단기', mid: '📈 중기' };

  const state = {
    selected: null,
    view: 'list',            // 'list' | 'detail'
    filter: 'all',
    sort: 'signal',
    range: '1y',
    interval: 'd',
    ma: { 5: true, 20: true, 60: true },
    signals: true,
    theme: 'dark',
    tab: 'stock',
    searchResults: [],
    searchIndex: -1,
    loadingSymbol: null,
    lastLive: null,
  };

  const els = {};
  let toastTimer = null;
  let pushedDetail = false;   // 이 페이지에서 상세를 history 에 쌓았는지 (뒤로가기 판단)

  /* ─────────────────────────── 초기화 ─────────────────────────── */
  document.addEventListener('DOMContentLoaded', main);

  async function main() {
    cacheEls();
    initTheme();
    bindEvents();

    Store.init();

    // 코인 탭 (빗썸) — 화면 조립은 coinview.js, 데이터는 coins.js
    if (global.CoinView) {
      global.CoinView.init({
        toast: (m, o) => toast(m, o),
        chip: setChip,
      });
    }
    // 양자주 탭 — 화면 조립은 quantum.js, 데이터는 data/quantum.json
    if (global.Quantum) global.Quantum.init();
    // ⭐ 종수 관심종목 탭 — 화면 조립은 watchlist.js, 데이터는 data/watchlist.json
    if (global.Watchlist) global.Watchlist.init();
    global.AppShell = { setTab, openStock, liveSymbols, applyLiveQuotes };
    const savedTab = Store.setting('tab', 'stock');
    const initialTab = savedTab === 'coin' || savedTab === 'quantum' || savedTab === 'watchlist' ? savedTab : 'stock';

    // (선택) Firestore 동기화 — config.js의 firebase.enabled=true 일 때만 동작
    if (CFG.firebase && CFG.firebase.enabled) {
      try {
        if (!global.firebase) throw new Error('Firebase SDK 미로드');
        global.firebase.initializeApp(CFG.firebase.config);
        const adapter = await StoreAdapters.FirestoreAdapter.init(global.firebase);
        await Store.setAdapter(adapter);
      } catch (e) {
        console.warn('Firestore 초기화 실패 — 이 브라우저 저장소를 사용합니다.', e);
      }
    }

    // 설정 복원 (좁은 화면에서는 6개월을 기본으로)
    // 좁은 화면은 봉이 뭉개지지 않도록 3개월을 기본값으로
    state.range = Store.setting('range', window.innerWidth < 700 ? '3m' : '1y');
    state.interval = Store.setting('interval', 'd');
    const ma = Store.setting('ma', null);
    if (ma && typeof ma === 'object') state.ma = { 5: ma[5] !== false, 20: ma[20] !== false, 60: ma[60] !== false };
    state.signals = Store.setting('signals', true) !== false;
    const f = Store.setting('listFilter', 'all');
    state.filter = FILTERS.indexOf(f) >= 0 ? f : 'all';
    const s = Store.setting('listSort', 'signal');
    state.sort = SORTS.indexOf(s) >= 0 ? s : 'signal';
    syncToolbar();
    syncListToolbar();

    Data.loadCatalog();

    try {
      await Data.loadBundled();
    } catch (e) {
      showFatal('데이터를 불러오지 못했습니다', 'public/data/stocks.json 을 읽을 수 없습니다. 로컬에서 열었다면 간단한 웹 서버로 실행해 주세요.<br><code>python3 -m http.server 8080 --directory public</code>');
      if (initialTab !== 'stock') setTab(initialTab);
      return;
    }
    // 나머지 종목 요약(검색·목록용)은 화면을 막지 않고 이어서 읽는다
    updateChip();

    // 최신 종목 목록(index.json)을 읽은 뒤 관심종목 기본값을 채운다.
    // 자동 관리(상승 추세 편입·하락 추세 제외)로 목록에서 빠진 종목은 새 관심종목에 넣지 않는다.
    try {
      await Data.loadIndex();
    } catch (e) {}
    // 한투 보유 종목 — 로그인한 브라우저에서만, 실패해도 화면은 그대로 동작한다
    initHoldings();
    // 토스증권 실보유 — ⚛️ 양자주 탭 카드와 종목 상세의 💼 보유 카드
    initTossHoldings();
    initWatchlist();
    renderList();

    // 첫 화면: 해시에 종목이 있으면 상세, 없으면 전체 목록
    setTab(initialTab);

    // 실시간 시세(오라클 /api/live-quotes) — 60초 자동 갱신 + 탭 전환 때
    if (global.LiveQuotes) {
      global.LiveQuotes.start();
      global.LiveQuotes.refresh(null);
    }

    if (CFG.autoRefreshOnLoad && state.view === 'detail') refreshCurrent({ silent: true });
  }

  /* ─────────────────────── 관심종목 초기값 ─────────────────────── */
  const FALLBACK_DEFAULTS = ['005930.KS', '000660.KS', 'AAPL', 'NVDA', 'TSLA'];
  const FALLBACK_QUANTUM = ['IONQ', 'RGTI', 'QBTS', 'QUBT', 'ARQQ', 'QTUM', 'IBM',
    '046970.KQ', '115500.KQ', '356680.KQ', '056360.KQ', '203650.KQ', '158430.KQ', '123010.KQ', '062970.KQ'];
  const MIGRATION_KEY = 'jungjs_quantum_v1_merged';

  /**
   * 관심종목 초기값.
   *  - 저장된 목록이 없으면 기본 20종목(기본 5 + 양자 15) 중 지금 목록에 있는 종목으로 시작한다.
   *  - 이미 목록이 있으면(예전 5종목만 저장된 경우) 양자 15종목을 1회만 뒤에 붙인다.
   *    병합 플래그를 localStorage에 남기므로, 사용자가 직접 삭제한 뒤에는 다시 붙지 않는다.
   *  - 자동 관리로 목록에서 빠진 종목은 새로 넣지 않는다(이미 들어 있던 것은 그대로 둔다).
   */
  function availableSeeds(list) {
    const out = [];
    (list || []).forEach((s) => {
      const sym = String(s).toUpperCase();
      if (!Data.has(sym)) return;
      if (out.indexOf(sym) < 0) out.push(sym);
    });
    return out;
  }

  function initWatchlist() {
    const defaults = CFG.defaultWatchlist || FALLBACK_DEFAULTS;
    const quantum = CFG.quantumSymbols || FALLBACK_QUANTUM;
    const key = CFG.watchlistMigrationKey || MIGRATION_KEY;

    let merged = false;
    try { merged = localStorage.getItem(key) === '1'; } catch (e) {}

    if (Store.watchlist.length === 0) {
      const seeds = availableSeeds(defaults);
      Store.seed(seeds.length ? seeds : Data.allSymbols().slice(0, 8));
      try { localStorage.setItem(key, '1'); } catch (e) {}
      return;
    }
    if (!merged) {
      const before = Store.watchlist.length;
      Store.seed(availableSeeds(quantum));
      try { localStorage.setItem(key, '1'); } catch (e) {}
      const added = Store.watchlist.length - before;
      if (added > 0) toast(`양자 관련주 ${added}종목을 관심종목에 추가했습니다.`);
    }
  }

  /* ───────────────────── 한투 보유 종목(💼) ─────────────────────
     holdings.js 가 오라클 제어 API(/api/kis-holdings)에서 받아 온 목록을
     목록·필터·정렬에 연결한다. 로그인하지 않았거나 불러오지 못하면
     holdState.status 만 바뀌고 기존 화면은 그대로 동작한다. */
  const holdState = { status: 'idle', items: [], map: {}, at: null, error: '' };

  function initHoldings() {
    const api = global.Holdings;
    if (!api) {
      holdState.status = 'disabled';
      return;
    }
    // 상태는 onChange 로만 받는다 (init 반환값을 덮어쓰면 로그아웃 판정보다 늦게 도착할 수 있다)
    api.init({ onChange: onHoldingsChange });
  }

  function onHoldingsChange(snap) {
    if (!snap) return;
    holdState.status = snap.status;
    holdState.items = snap.items || [];
    holdState.at = snap.at || null;
    holdState.error = snap.error || '';
    refreshHeldSymbols();
    if (state.tab === 'stock' && state.view === 'list') renderList();
    else updateListCounts();
  }

  /* ───────────────────── 토스증권 실보유(💼) ─────────────────────
     holdings.js 의 window.TossHoldings 가 오라클 제어 API(/api/toss-holdings)에서 받아 온
     보유(평단·수량·평가손익)를 종목 상세의 💼 보유 카드에 붙인다.
     양자주 탭 카드·요약은 quantum.js 가 같은 클라이언트를 함께 본다.
     로그인하지 않았거나 불러오지 못하면 이 카드는 숨겨지고 기존 화면은 그대로다. */
  const tossState = { status: 'idle', items: [], map: Object.create(null), fx: null, at: null, error: '' };

  function initTossHoldings() {
    const api = global.TossHoldings;
    if (!api) return;
    if (typeof api.on === 'function') api.on(onTossChange);
    if (typeof api.init === 'function') api.init();
  }

  function onTossChange(snap) {
    if (!snap) return;
    tossState.status = snap.status;
    tossState.items = snap.items || [];
    tossState.map = Object.create(null);
    tossState.items.forEach((h) => {
      const key = String((h && h.symbol) || '').toUpperCase();
      if (key) tossState.map[key] = h;
    });
    tossState.fx = snap.fx || null;
    tossState.at = snap.at || null;
    tossState.error = snap.error || '';
    if (state.view === 'detail' && state.selected) renderTossHoldCard(state.selected);
  }

  function tossHoldOf(symbol) {
    const key = String(symbol || '').toUpperCase();
    if (!key) return null;
    if (tossState.map[key]) return tossState.map[key];
    return tossState.map[key.split('.')[0]] || null;
  }

  function tossMoney(v, currency, signed) {
    if (v === null || v === undefined || !isFinite(v)) return '—';
    const abs = Math.abs(v);
    const sign = v < 0 ? '−' : (signed && v > 0 ? '+' : '');
    if (currency === 'KRW') return sign + Math.round(abs).toLocaleString('ko-KR') + '원';
    const digits = signed ? 2 : (abs >= 1 ? 2 : 4);
    return sign + '$' + abs.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  function tossQty(v) {
    if (v === null || v === undefined || !isFinite(v)) return '—';
    const abs = Math.abs(v);
    const digits = abs >= 1000 ? 0 : abs >= 1 ? 2 : 4;
    return v.toLocaleString('ko-KR', { minimumFractionDigits: 0, maximumFractionDigits: digits }) + '주';
  }

  function tossClock(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString('ko-KR', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hour12: false });
  }

  /** 종목 상세의 💼 토스 보유 카드 — 평단·수량·평가손익(수수료·세금 차감 후) · 오늘 손익 */
  function renderTossHoldCard(symbol) {
    const box = els.tossHoldCard;
    if (!box) return;
    const h = tossHoldOf(symbol);
    if (!h) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    const cur = h.currency || 'USD';
    const profit = h.profitAfterCost !== null && h.profitAfterCost !== undefined ? h.profitAfterCost : h.profit;
    const rate = h.profitRateAfterCost !== null && h.profitRateAfterCost !== undefined ? h.profitRateAfterCost : h.profitRate;
    const cls = U.dirClass(profit);
    const dayCls = U.dirClass(h.dayProfit);
    const day = h.dayProfit == null ? '—'
      : `${tossMoney(h.dayProfit, cur, true)}${h.dayRate == null ? '' : ' (' + U.fmtPercent(h.dayRate) + ')'}`;
    const at = tossState.at ? tossClock(tossState.at) : '';
    const cell = (k, v, extra) => `<div class="th-cell">` +
      `<span class="th-k">${U.escapeHtml(k)}</span>` +
      `<b class="th-v ${extra || ''}">${v}</b></div>`;
    box.innerHTML =
      `<div class="th-head">` +
        `<span class="th-title">💼 토스 보유</span>` +
        (at ? `<span class="th-at">${U.escapeHtml(at)} 기준</span>` : '') +
      `</div>` +
      `<div class="th-grid">` +
        cell('수량', tossQty(h.qty)) +
        cell('내 평단', tossMoney(h.avgPrice, cur, false)) +
        cell('평가금액', tossMoney(h.marketValueAfterCost, cur, false)) +
        cell('평가손익', tossMoney(profit, cur, true), cls) +
        cell('수익률', rate == null ? '—' : U.fmtPercent(rate), cls) +
        cell('오늘', day, dayCls) +
      `</div>` +
      `<p class="th-note muted">수수료·세금 차감 후 기준 · 현재가 ${tossMoney(h.lastPrice, cur, false)}` +
        `${isFinite(h.purchaseAmount) ? ' · 매입 ' + tossMoney(h.purchaseAmount, cur, false) : ''} · 토스증권 실보유</p>`;
    box.hidden = false;
  }

  /** 서버가 준 한투 보유 종목의 심볼(011200)을 사이트 심볼(011200.KS)로 맞춤다 */
  function resolveHoldingSymbol(h) {
    const raw = String((h && h.symbol) || '').toUpperCase();
    if (!h || h.market !== 'KR') return raw;
    const code = raw.replace(/[^0-9]/g, '').slice(0, 6);
    if (!code) return raw;
    const inIndex = Data.indexList.find((s) => s.split('.')[0] === code);
    if (inIndex) return inIndex;
    if (Data.has(code + '.KS')) return code + '.KS';
    if (Data.has(code + '.KQ')) return code + '.KQ';
    return code + (/KOSDAQ/i.test(String(h.exchange || '')) ? '.KQ' : '.KS');
  }

  function refreshHeldSymbols() {
    const map = {};
    holdState.items.forEach((h) => {
      const sym = resolveHoldingSymbol(h);
      if (sym) map[sym] = h;
    });
    holdState.map = map;
  }

  function heldSymbols() {
    return Object.keys(holdState.map);
  }

  function holdOf(symbol) {
    return holdState.map[String(symbol || '').toUpperCase()] || null;
  }

  /** 목록에 보여 줄 보유 종목 카드 — 사이트 목록에 없어도(예: WMB) 현재가와 함께 보여 준다 */
  function heldStockNode(sym) {
    const st = Data.get(sym);
    if (st) return st;
    const h = holdState.map[sym] || {};
    return {
      symbol: sym,
      ticker: sym,
      name: h.name || sym,
      market: h.market || (U.isKR(sym) ? 'KR' : 'US'),
      currency: h.currency || (U.isKR(sym) ? 'KRW' : 'USD'),
      price: h.lastPrice == null ? null : h.lastPrice,
      changePercent: null,
      heldOnly: true,
    };
  }

  function fmtHoldQty(qty) {
    if (qty == null) return '—';
    const n = Number(qty);
    if (!isFinite(n)) return '—';
    return Number.isInteger(n) ? String(n) : String(Number(n.toFixed(4)));
  }

  /** 카드 아래 한 줄 — '보유 1주 · 평단 24,500원' */
  function holdLineText(h) {
    const bits = [];
    if (h.qty != null) bits.push(`보유 ${fmtHoldQty(h.qty)}주`);
    if (h.entryPrice != null) bits.push(`평단 ${U.fmtPrice(h.entryPrice, h.currency)}`);
    return bits.join(' · ');
  }

  function cacheEls() {
    [
      'searchInput', 'searchResults', 'searchWrap', 'dataChip', 'dataChipText', 'dataChipShort', 'dataDot', 'refreshBtn', 'themeBtn',
      'stockListView', 'stockGrid', 'listCount', 'listEmpty', 'listNote', 'filterSeg', 'sortSeg',
      'cntAll', 'cntKr', 'cntUs', 'cntWatch', 'cntHold', 'cntBuy', 'cntSwing', 'addBtn', 'exportBtn', 'importBtn', 'importFile',
      'detailWrap', 'backToListBtn', 'detailStarBtn', 'emptyState', 'stockView', 'mainPanel', 'stockLayout', 'coinLayout', 'quantumLayout', 'watchlistLayout', 'tabNav',
      'stockName', 'stockTicker', 'stockMarket', 'stockSwing', 'stockSource', 'stockPrice', 'stockChange', 'stockSub',
      'metrics', 'swingCard', 'analysisCard', 'tossHoldCard', 'rangeSeg', 'intervalSeg', 'maSeg', 'signalSeg', 'signalToggle', 'signalBadge',
      'priceChart', 'volumeChart', 'rsiChart', 'chartStack', 'chartNotice',
      'rsiValue', 'volumeNote', 'chartFallback', 'memo', 'memoStatus', 'memoMeta', 'memoCount', 'sourceNote',
      'toast',
    ].forEach((id) => { els[id] = $(id); });
  }

  /* ─────────────────────────── 테마 ─────────────────────────── */
  function initTheme() {
    let t = 'dark';
    try { t = localStorage.getItem('sajong.theme') || 'dark'; } catch (e) {}
    applyTheme(t);
  }

  function applyTheme(t) {
    state.theme = t;
    document.documentElement.setAttribute('data-theme', t);
    try { localStorage.setItem('sajong.theme', t); } catch (e) {}
    const meta = document.getElementById('metaTheme');
    if (meta) meta.setAttribute('content', t === 'light' ? '#f4f6fb' : '#0a0d13');
    if (global.Charts && global.Charts.applyTheme) global.Charts.applyTheme(t);
  }

  function toggleTheme() {
    applyTheme(state.theme === 'dark' ? 'light' : 'dark');
  }

  /* ─────────────────────────── 이벤트 ─────────────────────────── */
  function bindEvents() {
    els.themeBtn.addEventListener('click', toggleTheme);
    els.refreshBtn.addEventListener('click', () => refreshCurrent({}));
    els.addBtn.addEventListener('click', () => focusSearch(true));
    els.exportBtn.addEventListener('click', exportBackup);
    els.importBtn.addEventListener('click', () => els.importFile.click());
    els.importFile.addEventListener('change', importBackup);

    if (els.tabNav) {
      els.tabNav.addEventListener('click', (e) => {
        const b = e.target.closest('.tab');
        if (b) setTab(b.dataset.tab);
      });
      els.tabNav.addEventListener('keydown', (e) => {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
        const tabs = Array.prototype.slice.call(els.tabNav.querySelectorAll('.tab'));
        const i = tabs.indexOf(document.activeElement);
        if (i < 0) return;
        e.preventDefault();
        const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
        setTab(next.dataset.tab);
        next.focus();
      });
    }

    // 목록: 카드 클릭 → 상세 / 별 클릭 → 관심종목 토글
    els.stockGrid.addEventListener('click', (e) => {
      const star = e.target.closest('.sc-star');
      if (star) {
        const card = star.closest('.stock-card');
        if (card) toggleStar(card.dataset.symbol);
        return;
      }
      const card = e.target.closest('.stock-card');
      if (card) openStock(card.dataset.symbol);
    });
    els.stockGrid.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const card = e.target.closest('.stock-card');
      if (!card || e.target.closest('.sc-star')) return;
      e.preventDefault();
      openStock(card.dataset.symbol);
    });

    els.filterSeg.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-filter]');
      if (!b) return;
      if (b.dataset.filter === 'hold' && holdState.status !== 'ready') {
        onHoldFilterClick();
        return;
      }
      state.filter = b.dataset.filter;
      Store.setSetting('listFilter', state.filter);
      syncListToolbar();
      renderList();
    });
    els.sortSeg.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-sort]');
      if (!b) return;
      state.sort = b.dataset.sort;
      Store.setSetting('listSort', state.sort);
      syncListToolbar();
      renderList();
    });

    els.backToListBtn.addEventListener('click', () => goList());
    els.detailStarBtn.addEventListener('click', () => {
      if (state.selected) toggleStar(state.selected);
    });

    els.searchInput.addEventListener('input', onSearchInput);
    els.searchInput.addEventListener('focus', () => { if (els.searchInput.value.trim()) onSearchInput(); });
    els.searchInput.addEventListener('keydown', onSearchKey);
    document.addEventListener('click', (e) => {
      if (!els.searchWrap.contains(e.target) && !e.target.closest('#addBtn')) hideSearch();
    });

    els.rangeSeg.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-range]');
      if (!b) return;
      state.range = b.dataset.range;
      Store.setSetting('range', state.range);
      syncToolbar();
      renderChart();
    });

    els.intervalSeg.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-interval]');
      if (!b) return;
      state.interval = b.dataset.interval;
      Store.setSetting('interval', state.interval);
      syncToolbar();
      renderChart();
    });

    els.maSeg.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-ma]');
      if (!b) return;
      const p = b.dataset.ma;
      state.ma[p] = !state.ma[p];
      Store.setSetting('ma', state.ma);
      syncToolbar();
      renderChart();
    });

    els.signalToggle.addEventListener('click', () => {
      state.signals = !state.signals;
      Store.setSetting('signals', state.signals);
      syncToolbar();
      renderChart();
      toast(state.signals ? '매수·매도 신호를 표시합니다.' : '신호 표시를 꺼습니다.');
    });

    els.searchResults.addEventListener('mousedown', (e) => e.preventDefault());

    els.memo.addEventListener('input', onMemoInput);
    els.memo.addEventListener('blur', flushMemoNow);

    const debouncedResize = U.debounce(() => global.Charts && global.Charts.resize(), 120);
    window.addEventListener('resize', debouncedResize);

    // 뒤로가기/앞으로가기: 해시(#stock=SYMBOL)에 따라 목록과 상세를 오간다
    window.addEventListener('popstate', route);
    window.addEventListener('hashchange', route);

    document.addEventListener('keydown', (e) => {
      const tag = (e.target.tagName || '').toLowerCase();
      const typing = tag === 'input' || tag === 'textarea' || e.target.isContentEditable;
      if (e.key === '/' && !typing) {
        e.preventDefault();
        if (state.tab === 'coin') focusCoinSearch();
        else {
          if (state.tab !== 'stock') setTab('stock');
          focusSearch(true);
        }
      }
      else if ((e.key === 'r' || e.key === 'R') && !typing && !e.metaKey && !e.ctrlKey) refreshCurrent({});
      else if ((e.key === 't' || e.key === 'T') && !typing && !e.metaKey && !e.ctrlKey) toggleTheme();
      else if (e.key === 'Escape') {
        if (!els.searchResults.hidden) { hideSearch(); els.searchInput.blur(); }
        else if (!typing && state.tab === 'stock' && state.view === 'detail') goList();
      }
    });
  }

  /* ─────────────────────────── 탭(주식 / 코인 / 양자주 / 종수 관심종목) ─────────────────────────── */
  /**
   * 탭 전환 — 주식·코인·양자주·관심종목 레이아웃을 번갈아 보여준다.
   * 코인 탭은 처음 열 때 목록(coins.json)을, 양자주 탭은 quantum.json,
   * 관심종목 탭은 watchlist.json 을 읽는다.
   */
  function setTab(tab) {
    const t = tab === 'coin' || tab === 'quantum' || tab === 'watchlist' ? tab : 'stock';
    state.tab = t;
    Store.setSetting('tab', t);
    document.body.setAttribute('data-tab', t);
    if (els.stockLayout) els.stockLayout.hidden = t !== 'stock';
    if (els.coinLayout) els.coinLayout.hidden = t !== 'coin';
    if (els.quantumLayout) els.quantumLayout.hidden = t !== 'quantum';
    if (els.watchlistLayout) els.watchlistLayout.hidden = t !== 'watchlist';
    if (els.tabNav) {
      els.tabNav.querySelectorAll('.tab').forEach((b) => {
        const on = b.dataset.tab === t;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-selected', String(on));
        b.tabIndex = on ? 0 : -1;
      });
    }

    if (t === 'coin') {
      hideSearch();
      if (global.CoinView) global.CoinView.show();
    } else if (t === 'quantum') {
      hideSearch();
      if (global.CoinView) global.CoinView.hide();
      if (global.Quantum) global.Quantum.show();
      updateChip();
    } else if (t === 'watchlist') {
      hideSearch();
      if (global.CoinView) global.CoinView.hide();
      if (global.Watchlist) global.Watchlist.show();
      updateChip();
    } else {
      if (global.CoinView) global.CoinView.hide();
      updateChip();
      route();
    }
    // 숨겨졌던 차트 컨테이너의 크기가 바뀌므로 한 번 정렬한다
    setTimeout(() => { if (global.Charts) global.Charts.resize(); }, 80);
    // 탭을 열 때마다 그 탭의 종목을 실시간 시세로 맞춘다(20초 안에 받은 종목은 건너뜀)
    setTimeout(() => { if (global.LiveQuotes) global.LiveQuotes.refresh(null); }, 0);
  }

  /** `💼 보유` — 아직 보유 목록이 없으면 로그인을 안내하고, 성공하면 보유만 모아 본다 */
  function onHoldFilterClick() {
    if (holdState.status === 'loading' || holdState.status === 'idle') {
      toast('한투 보유 종목을 불러오는 중입니다. 잠시만 기다려 주세요.');
      return;
    }
    const api = global.Holdings;
    if (!api || !api.enabled()) {
      toast('한투 보유 종목 연동이 설정되지 않았습니다.');
      return;
    }
    if (holdState.status === 'error') {
      toast('한투 보유 종목을 다시 불러옵니다…');
      api.refresh();
      return;
    }
    toast('한투 보유 종목을 보려면 구글 로그인이 필요합니다. 로그인 창을 엽니다…');
    api.signIn().then((res) => {
      if (res && res.ok) {
        state.filter = 'hold';
        Store.setSetting('listFilter', state.filter);
        syncListToolbar();
        renderList();
        toast('한투 보유 종목을 불러왔습니다.');
        return;
      }
      toast((res && res.message) || '구글 로그인에 실패했습니다.', {
        label: '자동매매',
        onAction: () => { location.href = 'auto'; },
        duration: 7000,
      });
    });
  }

  function syncToolbar() {
    els.rangeSeg.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.range === state.range));
    els.intervalSeg.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.interval === state.interval));
    els.maSeg.querySelectorAll('button').forEach((b) => {
      const on = !!state.ma[b.dataset.ma];
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', String(on));
    });
    if (els.signalToggle) {
      els.signalToggle.classList.toggle('active', state.signals);
      els.signalToggle.setAttribute('aria-pressed', String(!!state.signals));
    }
  }

  function syncListToolbar() {
    if (els.filterSeg) {
      els.filterSeg.querySelectorAll('button[data-filter]').forEach((b) => {
        const on = b.dataset.filter === state.filter;
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', String(on));
      });
    }
    if (els.sortSeg) {
      els.sortSeg.querySelectorAll('button[data-sort]').forEach((b) => {
        b.classList.toggle('active', b.dataset.sort === state.sort);
      });
    }
  }

  /* ─────────────────────────── 주소(해시) ─────────────────────────── */
  /**
   * 해시 해석
   *   '' 또는 '#stocks'      → 목록
   *   '#stock=SYMBOL'        → 그 종목 상세
   *   그 밖의 앵커(#mainPanel 등) → null (화면을 바꾸지 않는다)
   */
  function hashRoute() {
    const h = String(location.hash || '').replace(/^#/, '');
    if (!h || h === 'stocks') return { kind: 'list' };
    const m = h.match(/^stock=([A-Za-z0-9.\-]+)$/);
    if (!m) return null;
    let sym = m[1];
    try { sym = decodeURIComponent(sym); } catch (e) {}
    return { kind: 'detail', symbol: sym.toUpperCase() };
  }

  /** 해시·탭 상태에 맞춰 목록/상세를 그린다 */
  function route() {
    if (state.tab !== 'stock') return;
    const r = hashRoute();
    if (!r) { if (state.view === 'detail') showList(); return; }
    if (r.kind === 'list') {
      if (state.view !== 'list') showList();
      else pushedDetail = false;
      return;
    }
    if (state.selected === r.symbol && state.view === 'detail') { showDetail(); renderChart(); return; }
    selectSymbol(r.symbol, { silent: true });
  }

  /**
   * 목록에서 종목 상세로.
   *  · 목록 → 상세: history 에 쌓아 브라우저 뒤로가기로 목록에 돌아온다.
   *  · 상세 → 다른 상세(검색 등): 현재 항목을 바꿔, '← 전체 목록' 뒤로가기가 목록으로 가게 한다.
   */
  function openStock(symbol) {
    const sym = String(symbol || '').toUpperCase();
    if (!sym) return;
    if (state.tab !== 'stock') setTab('stock');   // 양자주·코인 탭에서 눌렀을 때
    hideSearch();
    els.searchInput.value = '';
    const h = '#stock=' + encodeURIComponent(sym);
    if (location.hash !== h) {
      try {
        if (state.view === 'detail') {
          history.replaceState({ stock: sym }, '', h);
        } else {
          history.pushState({ stock: sym }, '', h);
          pushedDetail = true;
        }
      } catch (e) {
        location.hash = 'stock=' + encodeURIComponent(sym);
      }
    }
    selectSymbol(sym, { silent: true });
  }

  /** 전체 목록으로 */
  function goList() {
    flushMemoNow();
    if (pushedDetail) {
      pushedDetail = false;
      history.back();          // popstate → route() → showList()
      return;
    }
    if (location.hash) {
      try { history.replaceState({}, '', location.pathname + location.search); } catch (e) { location.hash = ''; }
    }
    showList();
  }

  function showList() {
    flushMemoNow();
    state.view = 'list';
    state.selected = null;
    pushedDetail = false;
    els.detailWrap.hidden = true;
    els.stockListView.hidden = false;
    els.emptyState.hidden = true;
    els.stockView.hidden = true;
    document.title = BASE_TITLE;
    renderList();
  }

  function showDetail() {
    state.view = 'detail';
    els.stockListView.hidden = true;
    els.detailWrap.hidden = false;
  }

  /* ─────────────────────────── 전체 종목 목록 ─────────────────────────── */
  /** 카드에 표시할 신호 — 차트가 있으면 같은 규칙으로 계산하고, 없으면 서버가 보낸 trend 를 쓴다 */
  function signalOf(st) {
    if (!st) return null;
    if (st.candles && st.candles.length) return U.signalState(st.candles);
    const t = st.trend;
    if (t && t.signal) {
      const level = t.signal;
      return {
        level,
        label: SIGNAL_LABELS[level] || '중립',
        score: t.score == null ? 0 : t.score,
        reason: t.reason || t.label || '',
      };
    }
    if (t && t.state) {
      // 예전 index.json(점수 없음) 호환
      const level = t.state === 'up' ? 'buy' : (t.state === 'down' || t.state === 'hot') ? 'sell' : 'neutral';
      return { level, label: SIGNAL_LABELS[level], score: level === 'buy' ? 2 : level === 'sell' ? -2 : 0, reason: t.reason || t.label || '' };
    }
    return null;
  }

  /** 목록에 보여 줄 종목 배열 (필터 적용 전) */
  function sourceRows() {
    if (state.filter === 'hold') return heldSymbols().map(heldStockNode);
    const out = [];
    if (state.filter === 'watch') {
      Store.watchlist.forEach(({ symbol }) => {
        const st = Data.get(symbol);
        if (st) out.push(st);
        else out.push({ symbol, name: symbol, ticker: symbol.split('.')[0], market: U.isKR(symbol) ? 'KR' : 'US', price: null, changePercent: null, outside: true, noData: true });
      });
      return out;
    }
    Data.indexList.forEach((sym) => {
      const st = Data.get(sym);
      if (st) out.push(st);
    });
    // 한투 보유 종목 중 사이트 목록(index.json)에 없는 종목도 함께 보여 준다
    if (state.filter !== 'buy' && state.filter !== 'swing') {
      heldSymbols().forEach((sym) => {
        if (out.some((s) => s.symbol === sym)) return;
        out.push(heldStockNode(sym));
      });
    }
    if (state.filter === 'kr') return out.filter((s) => s.market === 'KR');
    if (state.filter === 'us') return out.filter((s) => s.market === 'US');
    if (state.filter === 'buy') return out.filter((s) => { const g = signalOf(s); return g && g.level === 'buy'; });
    if (state.filter === 'swing') return out.filter((s) => !!Data.swingOf(s.symbol));
    return out;
  }

  /** 기본 정렬용 묶음 — 0 스윙 추천·매수 우위 · 1 관망/중립 · 2 매도 우위 */
  function timingGroup(st) {
    if (Data.swingOf(st.symbol)) return 0;
    const g = signalOf(st);
    if (g && g.level === 'buy') return 0;
    if (g && g.level === 'sell') return 2;
    return 1;
  }

  /** 같은 묶음 안 순서 — 스윙 단기(0) → 스윙 중기(1) → 매수 우위만(2) */
  function swingRank(st) {
    const sw = Data.swingOf(st.symbol);
    if (!sw) return 2;
    return sw.type === 'mid' ? 1 : 0;
  }

  /** 2년 신호 승률 — 스윙 추천이면 그 승률, 아니면 과거 신호 승률(없으면 -1) */
  function winOf(st) {
    const sw = Data.swingOf(st.symbol);
    if (sw && isFinite(sw.winRate)) return Number(sw.winRate);
    if (isFinite(st.signalWinRate)) return Number(st.signalWinRate);
    return -1;
  }

  /** 정렬용 점수 — 스윙 점수가 있으면 그 값, 아니면 신호 점수 */
  function scoreOf(st) {
    const sw = Data.swingOf(st.symbol);
    if (sw && isFinite(sw.score)) return Number(sw.score);
    const g = signalOf(st);
    return g ? g.score : -99;
  }

  /**
   * 정렬 — 신호점수순(기본)은 이제 '매수 타이밍 우선'이다.
   *   ① 스윙 추천(단기→중기)·매수 우위 → ② 관망/보통 → ③ 매도 우위
   *   같은 묶음 안에서는 2년 신호 승률(스윙은 스윙 승률) → 점수 → 등락률 순.
   *   등락률순·기본순은 예전 그대로이고, 한투 보유 종목은 어떤 정렬에서도 맨 위에 온다.
   */
  function sortRows(rows) {
    const list = rows.slice();
    if (state.sort === 'change') {
      list.sort((a, b) => (b.changePercent == null ? -Infinity : b.changePercent) - (a.changePercent == null ? -Infinity : a.changePercent));
    } else if (state.sort === 'signal') {
      list.sort((a, b) => {
        const d = timingGroup(a) - timingGroup(b);
        if (d) return d;
        const s = swingRank(a) - swingRank(b);
        if (s) return s;
        const w = winOf(b) - winOf(a);              // 2년 승률 높은 순
        if (w) return w;
        const p = scoreOf(b) - scoreOf(a);          // 스윙 점수·신호 점수 높은 순
        if (p) return p;
        const c = (b.changePercent == null ? -Infinity : b.changePercent) - (a.changePercent == null ? -Infinity : a.changePercent);
        if (c) return c;
        return String(a.name).localeCompare(String(b.name), 'ko');
      });
    }
    if (!heldSymbols().length) return list;
    const held = list.filter((s) => !!holdOf(s.symbol));
    if (!held.length) return list;
    const rest = list.filter((s) => !holdOf(s.symbol));
    return held.concat(rest);
  }

  /** 미국 종목의 긴 법인명을 카드에 맞게 줄인다 ('Apple Inc.' → 'Apple') */
  function displayName(st) {
    const raw = String((st && (st.name || st.symbol)) || '');
    if (!st || st.market === 'KR') return raw;
    const short = raw
      .replace(/,\s*(Inc|Incorporated|Corp|Corporation|Company|Ltd|Limited|PLC|Co)\.?$/i, '')
      .replace(/\s+(Corporation|Incorporated|Company|Limited|PLC)$/i, '')
      .replace(/\s+(Inc|Corp|Co|Ltd)\.$/i, '');
    return short || raw;
  }

  function sparkSvg(st) {
    let closes = Array.isArray(st.spark) && st.spark.length ? st.spark : null;
    if (!closes && st.candles && st.candles.length) closes = st.candles.map((c) => c.c);
    if (!closes || closes.length < 2) {
      // 일봉이 한 개뿐인 종목도 카드 모양이 깨지지 않도록 흐린 자리표시선을 그린다.
      return (
        '<svg width="62" height="22" viewBox="0 0 62 22" aria-hidden="true" focusable="false">' +
        '<line x1="2" y1="11" x2="60" y2="11" stroke="currentColor" stroke-width="1.5" ' +
        'stroke-linecap="round" stroke-dasharray="3 3" opacity="0.3" /></svg>'
      );
    }
    const up = closes[closes.length - 1] >= closes[0];
    return U.sparkline(closes.map((c) => ({ c })), 62, 22, up);
  }

  function updateListCounts() {
    let kr = 0;
    let us = 0;
    let buy = 0;
    let swing = 0;
    let swingShort = 0;
    let swingMid = 0;
    Data.indexList.forEach((sym) => {
      const st = Data.get(sym);
      if (!st) return;
      if (st.market === 'KR') kr++;
      else if (st.market === 'US') us++;
      const g = signalOf(st);
      if (g && g.level === 'buy') buy++;
      const sw = Data.swingOf(sym);
      if (sw) {
        swing++;
        if (sw.type === 'short') swingShort++;
        else if (sw.type === 'mid') swingMid++;
      }
    });
    // 사이트 목록에 없는 보유 종목(예: 한투 미국 스윙이 산 WMB)도 카드로 보이므로 개수에 넣는다
    let extraKr = 0;
    let extraUs = 0;
    if (Data.indexReady) {
      heldSymbols().forEach((sym) => {
        if (Data.indexList.indexOf(sym) >= 0) return;
        if ((holdState.map[sym] || {}).market === 'KR') extraKr++;
        else extraUs++;
      });
    }
    kr += extraKr;
    us += extraUs;
    const total = Data.indexList.length + extraKr + extraUs;
    const heldN = heldSymbols().length;
    if (els.listCount) els.listCount.textContent = String(total);
    if (els.cntAll) els.cntAll.textContent = String(total);
    if (els.cntKr) els.cntKr.textContent = String(kr);
    if (els.cntUs) els.cntUs.textContent = String(us);
    if (els.cntWatch) els.cntWatch.textContent = String(Store.watchlist.length);
    if (els.cntHold) {
      const ready = holdState.status === 'ready';
      els.cntHold.textContent = ready ? String(heldN) : '';
      els.cntHold.hidden = !ready;
      const btn = els.cntHold.closest('button');
      if (btn) btn.classList.toggle('is-on-hold', ready && heldN > 0);
    }
    if (els.cntBuy) els.cntBuy.textContent = String(buy);
    if (els.cntSwing) els.cntSwing.textContent = String(swing);

    if (els.listNote) {
      const gen = Data.generatedAt;
      const bits = [`국내 ${kr} · 미국 ${us}종목`];
      if (gen) bits.push(`데이터 ${U.fmtDateTime(gen)} (KST)`);
      if (swing) bits.push(`스윙 추천 🔥단기 ${swingShort} · 📈중기 ${swingMid}`);
      if (holdState.status === 'ready' && heldN) bits.push(`한투 보유 ${heldN}종목은 맨 위 고정`);
      const cur = Data.curation;
      if (cur && cur.updatedAt) {
        bits.push(`자동 관리: 상승 추세 ${cur.addedCount || 0}종목 편입 · 하락 추세 ${cur.removedCount || 0}종목 제외`);
      }
      els.listNote.textContent = bits.join(' · ');
      els.listNote.hidden = false;
    }
  }

  function cardNode(st) {
    const sym = st.symbol;
    const price = st.price == null ? '—' : U.fmtPrice(st.price, st.currency);
    const chg = st.changePercent == null ? '—' : U.fmtPercent(st.changePercent);
    const cls = U.dirClass(st.changePercent);
    const sig = signalOf(st);
    const watched = Store.has(sym);
    const hold = holdOf(sym);
    const outside = !hold && (st.outside || st.noData || (Data.indexReady && Data.inIndex(sym) === false));
    const name = displayName(st);
    const marketTag = st.market === 'KR' ? '국내' : '미국';
    const ticker = st.ticker || String(sym).split('.')[0];

    const node = document.createElement('article');
    node.className = 'stock-card' + (state.selected === sym ? ' is-active' : '') + (outside ? ' is-outside' : '') +
      (hold ? ' is-held' : '');
    node.dataset.symbol = sym;
    if (hold) node.dataset.holding = 'true';
    node.tabIndex = 0;
    node.setAttribute('role', 'button');
    node.setAttribute('aria-label',
      `${st.name} ${ticker} ${price} ${chg}${hold ? ', 한투 보유 중 ' + holdLineText(hold) : ''}${sig ? ', ' + sig.label : ''} — 상세 보기`);
    if (outside) node.title = '상승 추세 자동 목록 밖 종목입니다. 직접 담아 둔 관심종목은 그대로 유지됩니다.';
    if (hold) {
      const bits = [holdLineText(hold)];
      if (hold.returnPct != null) bits.push(`수익률 ${U.fmtPercent(hold.returnPct)}`);
      if (hold.botLabel) bits.push(hold.botLabel);
      node.title = '한투 자동매매 보유 종목 — ' + bits.join(' · ');
    }

    const sigHtml = sig
      ? `<span class="sig-badge is-${sig.level}" title="${U.escapeHtml(sig.reason)} (참고용, 투자 권유 아님)"><i></i>${sig.label}</span>`
      : '<span class="sig-badge is-none"><i></i>신호 없음</span>';
    const bt = st.signalBacktest;
    const btChip = bt && bt.enough && bt.winRate != null
      ? `<span class="bt-chip" title="과거 신호 ${bt.trades}회 · 평균 ${U.fmtPercent(bt.avgReturn)} · 누적 ${U.fmtPercent(bt.totalReturn)} (${U.escapeHtml(bt.from || '')}~${U.escapeHtml(bt.to || '')})">승률 ${U.fmtNum(bt.winRate, 0)}%</span>`
      : '';
    const sw = Data.swingOf(sym);
    const swTag = sw
      ? `<span class="swing-tag is-${sw.type}" title="${U.escapeHtml(`${sw.label || ''} (${sw.period || ''}) — ${sw.reason || ''}`)}">${SWING_BADGE[sw.type] || '스윙'}</span>`
      : '';

    node.innerHTML =
      `<div class="sc-top">` +
        `<span class="sc-name" title="${U.escapeHtml(st.name || sym)}">${U.escapeHtml(name)}</span>` +
        `<button class="sc-star${watched ? ' is-on' : ''}" type="button" aria-pressed="${watched}" ` +
          `title="${watched ? '관심종목에서 빼기' : '관심종목에 담기'}" ` +
          `aria-label="${U.escapeHtml(st.name || sym)} ${watched ? '관심종목에서 빼기' : '관심종목에 담기'}">${watched ? '★' : '☆'}</button>` +
      `</div>` +
      `<div class="sc-meta">` +
        `<span class="tag ${st.market === 'KR' ? 'kr' : 'us'}">${marketTag}</span>` +
        `<span class="ticker">${U.escapeHtml(ticker)}</span>` +
        (hold ? '<span class="qtag qtag-hold sc-hold-tag">보유</span>' : '') +
        swTag +
        (outside ? '<span class="outside-tag">목록 밖</span>' : '') +
      `</div>` +
      `<div class="sc-quote"><span class="sc-price">${U.escapeHtml(price)}</span>` +
        `<span class="sc-chg ${cls}">${U.escapeHtml(chg)}</span></div>` +
      (hold ? `<div class="sc-hold" title="한투 자동매매가 들고 있는 수량과 평균 매수 단가">${U.escapeHtml(holdLineText(hold))}</div>` : '') +
      `<div class="sc-foot"><span class="sc-foot-left">${sigHtml}${btChip}</span><span class="sc-spark">${sparkSvg(st)}</span></div>`;
    return node;
  }

  function renderList() {
    if (!els.stockGrid) return;
    updateListCounts();
    const rows = sortRows(sourceRows());
    els.stockGrid.innerHTML = '';
    rows.forEach((st) => els.stockGrid.appendChild(cardNode(st)));
    if (els.listNote && state.filter !== 'all') {
      els.listNote.textContent += ` · 표시 ${rows.length}종목`;
    }
    if (els.listEmpty) {
      if (rows.length) {
        els.listEmpty.hidden = true;
      } else {
        els.listEmpty.hidden = false;
        els.listEmpty.innerHTML = emptyListMessage();
      }
    }
  }

  function emptyListMessage() {
    if (state.filter === 'hold') {
      if (holdState.status === 'ready') {
        return '한투에 지금 들고 있는 종목이 없습니다.<br />봇이 사면 자동으로 맨 위에 <b>보유</b>로 올라옵니다.';
      }
      if (holdState.status === 'loading' || holdState.status === 'idle') return '한투 보유 종목을 불러오는 중입니다…';
      if (holdState.status === 'disabled') return '한투 보유 종목 연동을 쓸 수 없습니다.<br /><code>config.js</code>의 <code>controlApiBase</code>를 확인해 주세요.';
      if (holdState.status === 'error') {
        return '한투 보유 종목을 불러오지 못했습니다.<br />' +
          (holdState.error ? `<span class="muted">${U.escapeHtml(holdState.error)}</span><br />` : '') +
          '잠시 후 <b>↻</b> 새로고침을 누르거나 <b>💼 보유</b>를 다시 눌러 주세요.';
      }
      return '한투 보유 종목을 보려면 구글 로그인이 필요합니다.<br />' +
        '<a href="auto">자동매매 페이지</a>에서 <b>jungjs1981@gmail.com</b>으로 로그인하면 여기에 바로 나타납니다.';
    }
    if (state.filter === 'watch') return '관심종목이 비어 있습니다.<br />카드의 <b>☆</b>를 누르거나 위 검색창에서 종목을 찾아 담아 보세요.';
    if (state.filter === 'buy') return '지금은 <b>매수 우위</b> 신호인 종목이 없습니다.<br />필터를 <b>전체</b>로 바꿔 확인해 보세요.';
    if (state.filter === 'swing') return '지금은 <b>스윙 추천</b> 조건을 넘는 종목이 없습니다.<br />필터를 <b>전체</b>로 바꿔 확인해 보세요.';
    if (!Data.indexList.length) return '종목 목록을 불러오지 못했습니다.<br />잠시 후 <b>↻</b> 새로고침을 눌러 주세요.';
    return '조건에 맞는 종목이 없습니다.';
  }

  /** 관심종목 담기/빼기 */
  function toggleStar(symbol) {
    const sym = String(symbol).toUpperCase();
    const st = Data.get(sym);
    const label = st ? st.name : sym;
    if (Store.has(sym)) {
      const idx = Store.watchlist.findIndex((w) => w.symbol === sym);
      const removed = Store.remove(sym);
      updateDetailStar();
      renderList();
      toast(`${label} — 관심종목에서 뺐습니다.`, {
        label: '실행 취소',
        onAction: () => {
          Store.restore(removed, idx);
          updateDetailStar();
          renderList();
        },
        duration: 6000,
      });
    } else {
      Store.add(sym);
      updateDetailStar();
      renderList();
      toast(`${label} — 관심종목에 담았습니다.`);
    }
  }

  function updateDetailStar() {
    const btn = els.detailStarBtn;
    if (!btn) return;
    const sym = state.selected;
    const on = !!sym && Store.has(sym);
    btn.textContent = on ? '★ 관심종목' : '☆ 관심 담기';
    btn.setAttribute('aria-pressed', String(on));
    btn.title = on ? '관심종목에서 빼기' : '관심종목에 담기';
  }

  function markActive() {
    if (!els.stockGrid) return;
    els.stockGrid.querySelectorAll('.stock-card').forEach((card) => {
      card.classList.toggle('is-active', card.dataset.symbol === state.selected);
    });
  }

  /* ─────────────────────────── 검색 ─────────────────────────── */
  function focusSearch(showList) {
    els.searchInput.focus();
    els.searchInput.select();
    if (showList) showPopular();
  }

  function focusCoinSearch() {
    const input = document.getElementById('coinSearchInput');
    if (!input) return;
    input.focus();
    input.select();
  }

  function onSearchInput() {
    const q = els.searchInput.value;
    if (!q.trim()) { showPopular(); return; }
    state.searchResults = Data.search(q, 8);
    state.searchIndex = -1;
    renderSearchResults(state.searchResults, q);
  }

  function showPopular() {
    const syms = Data.allSymbols();
    const seen = new Set();
    const items = [];
    syms.forEach((sym) => {
      const st = Data.get(sym);
      if (!st || seen.has(st.name)) return;
      seen.add(st.name);
      items.push({ symbol: sym, name: st.name, market: st.market });
    });
    state.searchResults = items.slice(0, 8);
    state.searchIndex = -1;
    renderSearchResults(state.searchResults, '');
  }

  function renderSearchResults(items, query) {
    const box = els.searchResults;
    box.innerHTML = '';
    if (!items.length) {
      box.innerHTML = `<div class="search-empty">검색 결과가 없습니다.<br />티커를 직접 입력하면 바로 열 수 있습니다. (예: 005930, AAPL)</div>`;
      box.hidden = false;
      els.searchInput.setAttribute('aria-expanded', 'true');
      return;
    }
    if (!query) {
      const t = document.createElement('div');
      t.className = 'group-title';
      t.textContent = '추천 종목';
      box.appendChild(t);
    } else if (Data.keywordSymbols(query).length) {
      const t = document.createElement('div');
      t.className = 'group-title';
      t.textContent = `‘${query}’ 관련 종목 ${items.length}개`;
      box.appendChild(t);
    }
    items.forEach((it, i) => {
      const added = Store.has(it.symbol);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'search-item' + (i === state.searchIndex ? ' active' : '');
      btn.setAttribute('role', 'option');
      btn.dataset.symbol = it.symbol;
      const tag = added ? '<span class="tag">관심</span>'
        : it.direct ? '<span class="tag add">티커로 열기</span>' : '';
      btn.innerHTML =
        `<span class="nm"><strong>${U.escapeHtml(it.name || it.symbol)}</strong>` +
        `<small>${U.escapeHtml(it.symbol)} · ${U.escapeHtml(it.market === 'KR' ? '국내' : '미국')}</small></span>` + tag;
      btn.addEventListener('click', () => openStock(it.symbol));
      box.appendChild(btn);
    });
    box.hidden = false;
    els.searchInput.setAttribute('aria-expanded', 'true');
  }

  function onSearchKey(e) {
    const box = els.searchResults;
    if (box.hidden) {
      if (e.key === 'Enter') {
        const syms = Data.normalizeInput(els.searchInput.value);
        if (syms.length) openStock(syms[0]);
      }
      return;
    }
    const items = box.querySelectorAll('.search-item');
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!items.length) return;
      state.searchIndex = e.key === 'ArrowDown'
        ? Math.min(state.searchIndex + 1, items.length - 1)
        : Math.max(state.searchIndex - 1, 0);
      items.forEach((b, i) => b.classList.toggle('active', i === state.searchIndex));
      if (items[state.searchIndex]) items[state.searchIndex].scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (state.searchIndex >= 0 && state.searchResults[state.searchIndex]) {
        openStock(state.searchResults[state.searchIndex].symbol);
      } else {
        const syms = Data.normalizeInput(els.searchInput.value);
        if (syms.length) openStock(syms[0]);
        else if (state.searchResults[0]) openStock(state.searchResults[0].symbol);
      }
    } else if (e.key === 'Escape') {
      hideSearch();
    }
  }

  function hideSearch() {
    els.searchResults.hidden = true;
    els.searchInput.setAttribute('aria-expanded', 'false');
    state.searchIndex = -1;
  }

  /* ─────────────────────────── 종목 선택 ─────────────────────────── */
  async function selectSymbol(symbol, opts) {
    const o = opts || {};
    const sym = String(symbol).toUpperCase();
    state.selected = sym;
    showDetail();
    markActive();
    updateDetailStar();
    if (!o.silent) hideSearch();

    const st = Data.get(sym);
    if (st) renderStock(st);
    else showLoading(sym);
    document.title = (st ? st.name : sym) + ' · 주식·코인 분석';
    // 상세 화면도 실시간 현재가 — 받아 둔 값이 있으면 즉시, 없으면 오라클에 한 번 더 요청
    if (global.LiveQuotes) global.LiveQuotes.refresh([sym]);

    if (!Data.hasFull(sym)) {
      state.loadingSymbol = sym;
      const full = await Data.ensureFull(sym);
      state.loadingSymbol = null;
      if (state.selected !== sym || state.view !== 'detail') return;
      if (full) {
        renderStock(full);
        if (full.live) updateChip();
        renderList();
      } else if (!st) {
        showMissing(sym);
      }
    }
  }

  /* ─────────────────────────── 화면: 종목 ─────────────────────────── */
  function renderStock(stock) {
    showDetail();
    els.emptyState.hidden = true;
    els.stockView.hidden = false;

    const cur = stock.currency;
    const cls = U.dirClass(stock.changePercent);

    els.stockName.textContent = stock.name;
    els.stockTicker.textContent = stock.ticker;
    els.stockMarket.textContent = U.marketLabel(stock);
    els.stockSource.textContent = stock.live ? '실시간 시세' : '내장 데이터';
    els.stockPrice.textContent = U.fmtPrice(stock.price, cur);
    els.stockChange.className = 'quote-change ' + cls;
    els.stockChange.innerHTML = stock.changePercent == null
      ? '—'
      : `<span class="pill-chg ${cls}">${U.fmtChange(stock.change, cur)} (${U.fmtPercent(stock.changePercent)})</span>`;
    const parts = [];
    if (stock.prevClose != null) parts.push(`전일 ${U.fmtPriceShort(stock.prevClose, cur)}`);
    if (stock.open != null) parts.push(`시가 ${U.fmtPriceShort(stock.open, cur)}`);
    if (stock.high != null && stock.low != null) parts.push(`고가 ${U.fmtPriceShort(stock.high, cur)} · 저가 ${U.fmtPriceShort(stock.low, cur)}`);
    els.stockSub.textContent = parts.join('   ') || '일봉 기준';

    renderMetrics(stock);
    renderTossHoldCard(stock.symbol);
    renderSwingCard(stock);
    renderAnalysisCard(stock);
    renderChart();
    loadMemo(stock.symbol);
    renderSourceNote(stock);
    updateDetailStar();
    markActive();
    document.title = stock.name + ' · 주식·코인 분석';
  }

  function renderMetrics(stock) {
    const cur = stock.currency;
    const box = els.metrics;
    box.innerHTML = '';

    const card = (k, v, sub, opts) => {
      const div = document.createElement('div');
      div.className = 'metric' + (opts && opts.wide ? ' wide' : '');
      div.innerHTML =
        `<div class="k">${U.escapeHtml(k)}${opts && opts.info ? `<span class="info" title="${U.escapeHtml(opts.info)}">?</span>` : ''}</div>` +
        `<div class="v">${v}</div>` +
        (sub ? `<div class="s">${sub}</div>` : '');
      box.appendChild(div);
      return div;
    };

    const pctFromHigh = stock.high52w && stock.price ? ((stock.price / stock.high52w - 1) * 100) : null;
    const pctFromLow = stock.low52w && stock.price ? ((stock.price / stock.low52w - 1) * 100) : null;

    renderBacktestMetric(stock, box);

    card('시가총액', U.fmtMarketCap(stock.marketCap, cur), cur === 'KRW' ? '원화 기준' : '달러 기준');

    card(
      'PER',
      U.fmtRatio(stock.per),
      stock.eps != null ? `EPS ${U.fmtPriceShort(stock.eps, cur)}` : undefined,
      { info: '주가를 주당순이익으로 나눈 값. 낮을수록 이익 대비 저평가로 봅니다.' }
    );

    card(
      'PBR',
      U.fmtRatio(stock.pbr),
      stock.bps != null ? `BPS ${U.fmtPriceShort(stock.bps, cur)}` : undefined,
      { info: '주가를 주당순자산으로 나눈 값. 1배 미만이면 장부가치보다 낮게 거래 중입니다.' }
    );

    card(
      '배당수익률',
      stock.dividendYield == null ? '—' : U.fmtNum(stock.dividendYield, 2) + '%',
      stock.dividendPerShare != null ? `주당 ${U.fmtPriceShort(stock.dividendPerShare, cur)}` : undefined
    );

    card(
      '52주 최고',
      stock.high52w ? U.fmtPriceShort(stock.high52w, cur) : '—',
      pctFromHigh == null ? undefined : `<span class="${U.dirClass(pctFromHigh)}">현재가 ${U.fmtPercent(pctFromHigh)}</span>`
    );

    card(
      '52주 최저',
      stock.low52w ? U.fmtPriceShort(stock.low52w, cur) : '—',
      pctFromLow == null ? undefined : `<span class="${U.dirClass(pctFromLow)}">현재가 ${U.fmtPercent(pctFromLow)}</span>`
    );

    card('거래량', U.fmtVolume(stock.volume), stock.live ? '실시간' : '최근 거래일');

    // 52주 범위 게이지
    if (stock.high52w && stock.low52w && stock.price != null && stock.high52w > stock.low52w) {
      const pos = Math.min(100, Math.max(0, ((stock.price - stock.low52w) / (stock.high52w - stock.low52w)) * 100));
      const div = document.createElement('div');
      div.className = 'metric wide';
      div.innerHTML =
        `<div class="k">52주 범위</div>` +
        `<div class="range-bar"><span class="marker" style="left:${pos.toFixed(1)}%"></span></div>` +
        `<div class="range-ends"><span>${U.fmtPriceShort(stock.low52w, cur)}</span>` +
        `<span>현재 ${U.fmtPriceShort(stock.price, cur)}</span>` +
        `<span>${U.fmtPriceShort(stock.high52w, cur)}</span></div>`;
      box.appendChild(div);
    }
  }

  /**
   * 신호 백테스트 카드 — 차트에 찍히는 매수(▲)·매도(▼) 신호를 그대로 따라
   * 과거에 사고팔았다면 어땠는지를 승률·평균·누적으로 보여 준다.
   * (계산은 scripts/backtest.py, 신호 규칙은 차트와 동일)
   */
  function renderBacktestMetric(stock, box) {
    const bt = stock.signalBacktest;
    const info =
      '차트의 매수(▲)·매도(▼) 신호와 같은 규칙(5·20일선 교차, RSI(14) 30·70 반전)으로 과거 일봉을 매매한 결과입니다. ' +
      '신호 발생일 종가에 사고팔았으며 수수료·세금은 반영하지 않았습니다. 과거 성적이 미래 수익을 보장하지 않습니다.';
    const div = document.createElement('div');
    div.className = 'metric wide bt-card';
    const title =
      '<div class="k">신호 백테스트' +
      `<span class="info" title="${U.escapeHtml(info)}">?</span></div>`;
    const period = bt && bt.bars && bt.from && bt.to
      ? `<div class="s bt-span">${U.escapeHtml(bt.from)}~${U.escapeHtml(bt.to)} · 일봉 ${bt.bars}개</div>`
      : '';

    if (!bt || !bt.bars || !bt.enough) {
      const n = (bt && bt.trades) || 0;
      const value = !bt || !bt.bars ? '—' : '표본 부족';
      const sub = !bt || !bt.bars
        ? '계산할 일봉이 없습니다'
        : `${n ? `완결 매매 ${n}회 — ` : ''}${(bt && bt.minTrades) || 3}회 이상부터 승률 표시`;
      div.innerHTML = title +
        `<div class="bt-body"><div class="bt-main">` +
        `<div class="v">${value}</div><div class="s">${sub}</div>${period}` +
        '</div></div>';
      box.appendChild(div);
      return;
    }

    const wrText = Number.isInteger(bt.winRate) ? String(bt.winRate) : Number(bt.winRate).toFixed(1);
    const bits = [
      `평균 <span class="${U.dirClass(bt.avgReturn)}">${U.fmtPercent(bt.avgReturn)}</span>`,
      `누적 <span class="${U.dirClass(bt.totalReturn)}">${U.fmtPercent(bt.totalReturn)}</span>`,
    ];
    if (bt.open) {
      bits.push(`보유 중 <span class="${U.dirClass(bt.open.return)}">${U.fmtPercent(bt.open.return)}</span>`);
    }
    const wins = bt.wins != null ? bt.wins : Math.round((bt.winRate / 100) * bt.trades);
    const losses = Math.max(0, bt.trades - wins);
    const barLabel = `${bt.trades}회 중 ${wins}승 ${losses}패`;
    const bar =
      `<div class="bt-bar" role="img" aria-label="${barLabel}" title="${barLabel}">` +
      `<span class="bt-win" style="width:${Math.max(2, Math.min(98, bt.winRate)).toFixed(1)}%"></span></div>`;
    div.innerHTML = title +
      `<div class="bt-body"><div class="bt-main">` +
      `<div class="v">승률 ${wrText}% <small>(${bt.trades}회 · ${wins}승 ${losses}패)</small></div>` +
      `<div class="s">${bits.join(' · ')}</div>${period}` +
      `</div>${bar}</div>`;
    box.appendChild(div);
  }

  /** 헤더 종합 신호 배지 — 화면에 보이는 봉(일/주) 기준 최근 상태를 점수화해 표시한다. */
  function renderSignalBadge(stock, computed) {
    const box = els.signalBadge;
    if (!box) return;
    const hasBars = !!(stock && stock.candles && stock.candles.length);
    const sig = computed || (hasBars ? U.signalState(stock.candles) : null);
    if (!sig) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    const unitKo = sig.unit === 'w' ? '주봉' : '일봉';
    box.hidden = false;
    box.className = 'signal-badge is-' + sig.level;
    box.innerHTML =
      `<span class="sb-dot" aria-hidden="true"></span>` +
      `<span class="sb-level">${U.escapeHtml(sig.label)}</span>` +
      `<span class="sb-reason">${U.escapeHtml(sig.reason)}</span>`;
    const tip = `${sig.label} — ${sig.reason}\n${unitKo}·이동평균·RSI 기반 참고용 기술적 지표이며 투자 권유가 아닙니다.`;
    box.title = tip;
    box.setAttribute('aria-label', `기술적 신호 ${sig.label}. ${sig.reason}. ${unitKo} 참고용 지표이며 투자 권유가 아닙니다.`);
  }

  /**
   * 스윙 관점 요약 카드 — 추천 종목이면 유형(단기/중기)·이유·참고 매수 구간·이탈(손절)
   * 기준선을, 추천이 아니면 사유 한 줄을 보여 준다. (값은 index.json 의 swing · swingSkip)
   */
  function renderSwingCard(stock) {
    const box = els.swingCard;
    const head = els.stockSwing;
    if (!box) return;
    const sym = stock.symbol;
    const cur = stock.currency;
    const sw = Data.swingOf(sym);

    if (head) {
      if (sw) {
        head.className = 'swing-badge is-' + sw.type;
        head.textContent = (sw.type === 'short' ? '🔥 ' : '📈 ') + (sw.label || '스윙') +
          (sw.period ? ' · ' + sw.period : '');
        head.title = `${sw.label || '스윙'} (${sw.period || ''}) — ${sw.reason || ''}`;
        head.hidden = false;
      } else {
        head.hidden = true;
        head.textContent = '';
        head.title = '';
      }
    }

    if (!sw) {
      const skip = Data.swingSkipOf(sym);
      if (!skip) {
        box.hidden = true;
        box.innerHTML = '';
        return;
      }
      box.className = 'card swing-card is-skip';
      box.hidden = false;
      box.innerHTML =
        `<p class="swing-skip"><span class="swing-skip-k">스윙 추천 아님</span>` +
        `<span>${U.escapeHtml(skip)}</span></p>`;
      return;
    }

    box.className = 'card swing-card is-' + sw.type;
    box.hidden = false;

    const range = (sw.entryLow != null && sw.entryHigh != null)
      ? `${U.fmtPrice(sw.entryLow, cur)} ~ ${U.fmtPrice(sw.entryHigh, cur)}`
      : '—';
    // 현재가가 참고 매수 구간 안/위/아래 어디인지 (구간 경계 기준)
    const price = stock.price;
    let posText = '—';
    let posCls = '';
    if (price != null && sw.entryLow != null && sw.entryHigh != null) {
      if (price > sw.entryHigh) {
        posText = `구간 위 ${U.fmtPercent((price / sw.entryHigh - 1) * 100)}`;
      } else if (price < sw.entryLow) {
        posText = `구간 아래 ${U.fmtPercent((price / sw.entryLow - 1) * 100)}`;
      } else {
        posText = '구간 안';
        posCls = 'is-in';
      }
    }
    const risk = sw.riskPct != null ? `손실 ${U.fmtPercent(-Math.abs(sw.riskPct))}` : '';
    const badge = (sw.type === 'short' ? '🔥' : '📈') + ' ' + (sw.label || '스윙');

    box.innerHTML =
      `<header class="swing-head">` +
        `<span class="swing-badge is-${U.escapeHtml(sw.type)}">${U.escapeHtml(badge)}</span>` +
        `<span class="swing-period">예상 기간 ${U.escapeHtml(sw.period || '—')}</span>` +
        (sw.winRate != null ? `<span class="swing-wr" title="차트 신호(5·20일 교차, RSI)로 과거 2년을 매매한 승률">과거 승률 ${U.fmtNum(sw.winRate, 1)}%</span>` : '') +
      `</header>` +
      `<p class="swing-reason">${U.escapeHtml(sw.reason || '')}</p>` +
      `<div class="swing-grid">` +
        `<div class="swing-item"><span class="k">참고 매수 구간</span>` +
          `<strong>${U.escapeHtml(range)}</strong>` +
          `<span class="s">${U.escapeHtml(sw.entryBasis || '')}</span></div>` +
        `<div class="swing-item"><span class="k">이탈(손절) 기준선</span>` +
          `<strong>${sw.stop != null ? U.escapeHtml(U.fmtPrice(sw.stop, cur)) : '—'}</strong>` +
          `<span class="s">${U.escapeHtml(sw.stopBasis || '')}${risk ? ' · ' + risk : ''}</span></div>` +
        `<div class="swing-item"><span class="k">현재가 위치</span>` +
          `<strong class="${posCls}">${U.escapeHtml(posText)}</strong>` +
          `<span class="s">${U.escapeHtml(U.fmtPrice(stock.price, cur))}</span></div>` +
      `</div>` +
      `<p class="swing-note">이동평균·RSI·과거 신호 승률로 계산한 참고 기준입니다. 손절선은 종가 기준이며 투자 권유가 아닙니다.</p>`;
  }

  /**
   * 📋 종목 분석 카드 — 스윙 추천 · 한투 보유 · ⭐ 관심종목만 data/analysis.json 에 있다.
   * 네 항목(무슨 회사 / 최근 재료 / 실적·재무 / 주의할 리스크)과 최근 뉴스 링크를 보여 준다.
   * 분석이 없는 종목(그 밖의 목록 종목)은 카드를 숨긴다.
   */
  const ANALYSIS_TAGS = {
    'swing-short': '🔥 단기 스윙', 'swing-mid': '📈 중기 스윙',
    watch: '⭐ 관심종목', holding: '💼 보유', recent: '🕘 최근 보유', quantum: '⚛️ 양자주',
  };

  function renderAnalysisCard(stock) {
    const box = els.analysisCard;
    if (!box) return;
    const sym = stock.symbol;
    box.hidden = true;
    box.innerHTML = '';
    const paint = () => {
      if (state.selected !== sym || state.view !== 'detail') return;
      const a = Data.analysisOf(sym);
      if (!a) return;
      box.innerHTML = analysisCardHtml(a);
      box.hidden = false;
    };
    if (typeof Data.loadAnalysis === 'function') {
      Data.loadAnalysis().then(paint).catch(() => {});
    }
  }

  function analysisCardHtml(a) {
    const esc = U.escapeHtml;
    const company = a.company || {};
    const news = (a.news || []).slice(0, 4);
    const fin = a.financialLines || [];
    const risks = a.risks || [];
    const tags = (a.tags || []).map((t) => ANALYSIS_TAGS[t]).filter(Boolean);
    const updated = a.updatedAt ? U.fmtDateTime(a.updatedAt) : '';

    const tagChips = tags.length
      ? tags.map((t) => `<span class="an-tag">${esc(t)}</span>`).join('')
      : '';

    const companyHtml =
      `<p class="an-p${company.text ? '' : ' an-empty'}">${company.text ? esc(company.text) : '—'}</p>` +
      (company.original ? `<p class="an-orig">${esc(company.original)}</p>` : '') +
      (company.source
        ? `<p class="an-src">출처 ${esc(company.source)}` +
          (company.url ? ` · <a href="${esc(company.url)}" target="_blank" rel="noopener noreferrer">원문 보기</a>` : '') +
          '</p>'
        : '');

    const newsHtml = news.length
      ? `<ul class="an-news">` + news.map((n) =>
          `<li><a href="${esc(n.url || '#')}" target="_blank" rel="noopener noreferrer">${esc(n.title || '')}</a>` +
          `<span class="an-news-meta">${[n.date, n.press].filter(Boolean).map(esc).join(' · ')}</span></li>`
        ).join('') + `</ul>`
      : '<p class="an-p an-empty">최근 확인된 관련 뉴스가 없습니다.</p>';
    const newsSource = a.newsSource || (a.market === 'KR'
      ? '네이버 증권 종목 뉴스 · 구글 뉴스 RSS'
      : '구글 뉴스 RSS');

    const listHtml = (items, cls) => items.length
      ? `<ul class="an-list${cls ? ' ' + cls : ''}">` + items.map((t) => `<li>${esc(t)}</li>`).join('') + '</ul>'
      : '<p class="an-p an-empty">—</p>';

    return (
      `<header class="an-head">` +
        `<h3>📋 종목 분석</h3>` +
        `<div class="an-head-right">${tagChips}` +
          `<span class="an-updated" title="이 분석을 만든 시각">${updated ? updated + ' 갱신' : ''}</span></div>` +
      `</header>` +
      `<section class="an-sec">` +
        `<h4><span class="an-no">1</span>무슨 회사인가</h4>${companyHtml}` +
      `</section>` +
      `<section class="an-sec">` +
        `<h4><span class="an-no">2</span>최근 재료 · 이슈</h4>${newsHtml}` +
        `<p class="an-src">출처 ${newsSource} · 기사 제목과 날짜만 옮겼습니다</p>` +
      `</section>` +
      `<section class="an-sec">` +
        `<h4><span class="an-no">3</span>실적 · 재무</h4>${listHtml(fin)}` +
        `<p class="an-src">${a.market === 'KR' ? '네이버 증권 연간 재무(확정치)' : '야후 파이낸스 TTM'} · 조회된 값만 표시</p>` +
      `</section>` +
      `<section class="an-sec">` +
        `<h4><span class="an-no">4</span>주의할 리스크</h4>${listHtml(risks, 'an-risk')}` +
      `</section>` +
      `<p class="an-foot">공개 데이터를 자동으로 정리한 참고 자료입니다. 투자 권유가 아니며, 판단 전 증권사 공시·시세를 확인하세요.</p>`
    );
  }

  function renderChart() {
    if (state.view !== 'detail') return;
    const stock = state.selected ? Data.get(state.selected) : null;
    if (!stock) return;
    const hasCandles = !!(stock.candles && stock.candles.length);
    els.chartStack.hidden = !hasCandles;
    els.chartNotice.hidden = hasCandles || !(global.Charts && global.Charts.isAvailable());
    if (!hasCandles) {
      els.chartNotice.textContent = '차트 데이터를 불러오는 중입니다…';
      if (global.Charts) global.Charts.reset();
      renderSignalBadge(stock, null);
      return;
    }
    if (!global.Charts || !global.Charts.isAvailable()) {
      els.chartFallback.hidden = false;
      renderSignalBadge(stock, null);
      return;
    }
    els.chartFallback.hidden = true;

    const res = global.Charts.render(stock, { range: state.range, interval: state.interval, ma: state.ma, signals: state.signals });
    renderSignalBadge(stock, res.signal || null);

    // RSI 표시
    const rsi = res.rsiLast;
    if (rsi == null) {
      els.rsiValue.textContent = '—';
      els.rsiValue.className = 'rsi-value';
    } else {
      els.rsiValue.textContent = rsi.toFixed(1) + (rsi >= 70 ? ' · 과매수' : rsi <= 30 ? ' · 과매도' : ' · 중립');
      els.rsiValue.className = 'rsi-value' + (rsi >= 70 ? ' over' : rsi <= 30 ? ' under' : '');
    }
    els.volumeNote.textContent = res.avgVolume
      ? `최근 20${state.interval === 'w' ? '주' : '일'} 평균 ${U.fmtVolume(res.avgVolume)}`
      : '';
  }

  function renderSourceNote(stock) {
    const gen = Data.generatedAt;
    const bits = [];
    bits.push('시세·일봉: Yahoo Finance');
    if (stock.market === 'KR') bits.push('국내 밸류에이션: 네이버 증권');
    bits.push('갱신: ' + (gen ? U.fmtDateTime(gen) + ' (KST)' : '—'));
    bits.push(stock.live ? '이 종목은 실시간으로 다시 받은 데이터입니다.' : 'GitHub Actions가 주기적으로 갱신하는 내장 데이터입니다.');
    const cur = Data.curation;
    if (cur && cur.updatedAt) {
      bits.push(
        `종목 목록 자동 관리: 상승 추세 ${cur.addedCount || 0}종목 편입 · 하락 추세 ${cur.removedCount || 0}종목 제외` +
        ` (${U.fmtDateTime(cur.updatedAt)} 기준)`
      );
    }
    els.sourceNote.textContent = bits.join(' · ');
  }

  /* ─────────────────────────── 메모 ─────────────────────────── */
  let memoPending = null;

  function loadMemo(symbol) {
    flushMemoNow();
    els.memo.value = Store.getMemo(symbol);
    updateMemoMeta(symbol);
    els.memoStatus.textContent = '자동 저장';
    els.memoStatus.classList.remove('saved');
  }

  function onMemoInput() {
    const symbol = state.selected;
    if (!symbol) return;
    const value = els.memo.value;
    els.memoCount.textContent = value.length.toLocaleString('ko-KR') + '자';
    els.memoStatus.textContent = '입력 중…';
    els.memoStatus.classList.remove('saved');
    if (memoPending) clearTimeout(memoPending.timer);
    memoPending = {
      symbol,
      value,
      timer: setTimeout(() => {
        const at = Store.setMemo(symbol, value);
        memoPending = null;
        if (at && state.selected === symbol) {
          els.memoStatus.textContent = '저장됨 ' + new Date(at).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
          els.memoStatus.classList.add('saved');
          updateMemoMeta(symbol);
        }
      }, CFG.memoDebounceMs || 600),
    };
  }

  function flushMemoNow() {
    if (!memoPending) return;
    clearTimeout(memoPending.timer);
    Store.setMemo(memoPending.symbol, memoPending.value);
    memoPending = null;
  }

  function updateMemoMeta(symbol) {
    const meta = Store.getMemoMeta(symbol);
    els.memoCount.textContent = (meta.length || 0).toLocaleString('ko-KR') + '자';
    els.memoMeta.textContent = meta.updatedAt ? '마지막 저장 ' + U.fmtDateTime(meta.updatedAt) : '아직 저장된 메모가 없습니다';
  }

  /* ─────────────────────────── 상태 화면 ─────────────────────────── */
  function showLoading(symbol) {
    showDetail();
    els.stockView.hidden = true;
    els.emptyState.hidden = false;
    els.emptyState.innerHTML =
      `<div class="empty-icon">⏳</div><h2>${U.escapeHtml(symbol)} 데이터를 불러오는 중…</h2>` +
      '<p>실시간 시세를 시도하고 있습니다. 잠시만 기다려 주세요.</p>';
  }

  function showMissing(symbol) {
    showDetail();
    els.stockView.hidden = true;
    els.emptyState.hidden = false;
    els.emptyState.innerHTML =
      `<div class="empty-icon">🔍</div><h2>${U.escapeHtml(symbol)} 데이터가 없습니다</h2>` +
      '<p>실시간 조회에 실패했습니다. 종목 코드를 확인하거나, 저장소의 <code>scripts/symbols.json</code>에 종목을 추가해 데이터를 갱신하면 항상 표시됩니다.</p>' +
      `<p style="margin-top:12px"><button class="ghost-btn" id="retryBtn" type="button">다시 시도</button></p>`;
    const btn = document.getElementById('retryBtn');
    if (btn) btn.addEventListener('click', () => selectSymbol(symbol));
    toast(liveFailMessage('실시간 시세를 받지 못했습니다.'), { duration: 5000 });
  }

  function showFatal(title, html) {
    els.stockListView.hidden = true;
    els.detailWrap.hidden = false;
    els.stockView.hidden = true;
    els.emptyState.hidden = false;
    els.emptyState.innerHTML = `<div class="empty-icon">⚠️</div><h2>${U.escapeHtml(title)}</h2><p>${html}</p>`;
    updateChip(true);
  }

  /* ───────────────────── 실시간 시세(live.js) 반영 ───────────────────── */

  /** 지금 화면에서 실시간으로 보여 줄 종목 — 상세면 그 종목, 목록이면 지금 보이는 상위 30종목 */
  function liveSymbols() {
    if (state.tab !== 'stock') return [];
    if (state.view === 'detail' && state.selected) return [state.selected];
    return sortRows(sourceRows()).slice(0, 30).map((st) => st && st.symbol).filter(Boolean);
  }

  /** 목록 카드의 현재가·등락률만 바꿔 끼운다 (카드 순서·스크롤은 그대로) */
  function patchListQuotes(map) {
    if (!els.stockGrid) return;
    els.stockGrid.querySelectorAll('.stock-card').forEach((card) => {
      const sym = String(card.dataset.symbol || '').toUpperCase();
      const q = map[sym];
      if (!q || !isFinite(q.price)) return;
      const st = Data.get(sym);
      const cur = q.currency || (st && st.currency) || 'USD';
      const price = card.querySelector('.sc-price');
      const chg = card.querySelector('.sc-chg');
      if (price) price.textContent = U.fmtPrice(q.price, cur);
      if (chg) {
        chg.textContent = q.changePercent == null ? '—' : U.fmtPercent(q.changePercent);
        chg.className = 'sc-chg ' + U.dirClass(q.changePercent);
      }
    });
  }

  /** 상세 화면의 현재가·등락률을 실시간 값으로 덮어쓴다 (차트·메모는 건드리지 않는다) */
  function patchDetailQuote(map) {
    if (state.view !== 'detail' || !state.selected) return false;
    const q = map[state.selected];
    if (!q || !isFinite(q.price)) return false;
    const st = Data.get(state.selected);
    const cur = q.currency || (st && st.currency) || 'USD';
    const cls = U.dirClass(q.changePercent);
    if (els.stockPrice) els.stockPrice.textContent = U.fmtPrice(q.price, cur);
    if (els.stockChange) {
      els.stockChange.className = 'quote-change ' + cls;
      els.stockChange.innerHTML = `<span class="pill-chg ${cls}">${U.fmtChange(q.change, cur)} (${U.fmtPercent(q.changePercent)})</span>`;
    }
    if (els.stockSource) els.stockSource.textContent = '실시간 시세';
    if (els.stockSub) {
      const parts = [];
      const prev = q.change != null ? q.price - q.change : (st ? st.prevClose : null);
      if (prev != null) parts.push(`전일 ${U.fmtPriceShort(prev, cur)}`);
      if (st && st.open != null) parts.push(`시가 ${U.fmtPriceShort(st.open, cur)}`);
      if (st && st.high != null && st.low != null) parts.push(`고가 ${U.fmtPriceShort(st.high, cur)} · 저가 ${U.fmtPriceShort(st.low, cur)}`);
      els.stockSub.textContent = parts.join('   ') || '일봉 기준';
    }
    return true;
  }

  /** live.js 가 부른다 — 카드·상세에 실시간 시세를 반영하고 상단 칩을 '실시간'으로 */
  function applyLiveQuotes(map) {
    if (!map) return 0;
    let n = 0;
    Object.keys(map).forEach((sym) => { if (map[sym]) n += 1; });
    if (!n) return 0;
    patchListQuotes(map);
    patchDetailQuote(map);
    state.lastLive = Date.now();
    updateChip();
    return n;
  }

  /* ─────────────────────────── 새로고침 ─────────────────────────── */
  async function refreshCurrent(opts) {
    const o = opts || {};
    // 코인 탭에서는 빗썸 공개 API로 시세·일봉을 다시 받는다.
    if (state.tab === 'coin') {
      if (!global.CoinView) return;
      els.refreshBtn.classList.add('spin');
      try {
        await global.CoinView.refresh(o);
      } finally {
        els.refreshBtn.classList.remove('spin');
      }
      return;
    }

    // 양자주 탭에서는 quantum.json 을 다시 읽는다 (워크되가 방금 갱신했을 수 있다)
    if (state.tab === 'quantum') {
      if (!global.Quantum) return;
      els.refreshBtn.classList.add('spin');
      try {
        const meta = await global.Quantum.load(true);
        if (global.LiveQuotes) global.LiveQuotes.refresh(null, { force: true });
        updateChip();
        if (!o.silent) toast(meta ? '양자주 현황을 새로 읽었습니다.' : '양자주 데이터를 읽지 못했습니다.');
      } finally {
        els.refreshBtn.classList.remove('spin');
      }
      return;
    }

    // 관심종목 탭에서는 watchlist.json 을 다시 읽는다
    if (state.tab === 'watchlist') {
      if (!global.Watchlist) return;
      els.refreshBtn.classList.add('spin');
      try {
        const meta = await global.Watchlist.load(true);
        if (global.LiveQuotes) global.LiveQuotes.refresh(null, { force: true });
        updateChip();
        if (!o.silent) toast(meta ? '관심종목 현황을 새로 읽었습니다.' : '관심종목 데이터를 읽지 못했습니다.');
      } finally {
        els.refreshBtn.classList.remove('spin');
      }
      return;
    }

    // 목록 화면: 최신 index.json 을 다시 읽어 전체 목록을 갱신한다.
    if (state.view !== 'detail' || !state.selected) {
      els.refreshBtn.classList.add('spin');
      try {
        await Data.loadIndex();
        updateChip();
        renderList();
        if (global.Holdings) global.Holdings.refresh();
        if (global.LiveQuotes) await global.LiveQuotes.refresh(null, { force: true });
        if (!o.silent) toast('전체 종목 목록을 새로 읽었습니다.');
      } catch (e) {
        if (!o.silent) toast('목록을 새로 읽지 못했습니다. 잠시 후 다시 시도해 주세요.');
      } finally {
        els.refreshBtn.classList.remove('spin');
      }
      return;
    }

    const symbol = state.selected;
    els.refreshBtn.classList.add('spin');
    // 둘을 함께 보낸다 — 서버 실시간 현재가(빠름)를 먼저 보여 주고, 프록시(차트까지)는 늦게 와도 된다.
    const livePromise = global.LiveQuotes
      ? global.LiveQuotes.refresh([symbol], { force: true })
      : Promise.resolve(null);
    const resPromise = Data.fetchLive(symbol);
    await livePromise;
    els.refreshBtn.classList.remove('spin');
    updateChip();
    const res = await resPromise;

    if (res) {
      state.lastLive = Date.now();
      renderStock(res);
      renderList();
      if (!o.silent) toast(`${res.name} 실시간 시세로 갱신했습니다.`);
    } else if (!o.silent) {
      toast(liveFailMessage('실시간 시세를 받지 못했습니다. 저장된 데이터를 표시합니다.'), { duration: 5000 });
    }
  }

  /** 실시간 조회 실패 안내 문구 — 프록시가 설정되어 있으면 원인을 단정하지 않는다 */
  function liveFailMessage(base) {
    const hasProxy = (CFG.proxyUrls || []).some((p) => p && p.indexOf('{url}') >= 0);
    return hasProxy ? base + ' 잠시 후 다시 시도해 주세요.' : base + ' (CORS 프록시 미설정)';
  }

  function updateChip(fatal) {
    if (fatal) {
      setChip({ mode: 'error', text: '데이터 없음' });
      return;
    }
    const gen = Data.generatedAt;
    if (!gen) {
      setChip({ mode: 'error', text: '데이터 없음' });
      return;
    }
    const ageDays = (Date.now() - new Date(gen).getTime()) / 86400000;
    const stale = ageDays > (CFG.staleDays || 4);

    if (state.lastLive && Date.now() - state.lastLive < 10 * 60 * 1000) {
      const t = new Date(state.lastLive).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
      setChip({
        mode: 'live',
        text: `실시간 · ${t}`,
        short: '실시간',
        title: `실시간 시세를 받아 표시 중입니다 (${t} 기준).`,
      });
      return;
    }
    setChip({
      mode: stale ? 'stale' : 'bundled',
      text: `${stale ? '오래된 데이터' : '내장 데이터'} · ${U.fmtRelative(gen)}`,
      short: `${U.fmtRelative(gen)}${stale ? ' · 오래됨' : ''}`,
      title: `출처: ${Data.source || 'Yahoo Finance'}\n갱신: ${U.fmtDateTime(gen)} (KST)${stale ? '\n데이터가 오래되었습니다. GitHub Actions 워크플로를 확인하세요.' : ''}`,
    });
  }

  /** 상단 데이터 칩 — 모드(live·bundled·stale·error)와 문구를 밖에서도 바꿀 수 있다(코인 탭) */
  function setChip(o) {
    const chip = els.dataChip;
    const text = els.dataChipText;
    if (!chip || !text) return;
    chip.classList.remove('is-live', 'is-bundled', 'is-stale', 'is-error');
    const modes = { live: 'is-live', bundled: 'is-bundled', stale: 'is-stale', error: 'is-error' };
    if (o && modes[o.mode]) chip.classList.add(modes[o.mode]);
    text.textContent = (o && o.text) || '—';
    if (els.dataChipShort) els.dataChipShort.textContent = (o && (o.short || o.text)) || '—';
    chip.title = (o && o.title) || '';
  }

  /* ─────────────────────────── 백업 ─────────────────────────── */
  function exportBackup() {
    const data = Store.exportAll();
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    const d = new Date();
    const stamp = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
    a.href = URL.createObjectURL(blob);
    a.download = `stock-dashboard-backup-${stamp}.json`;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
    toast('관심종목·메모를 파일로 내보냈습니다.');
  }

  function importBackup(e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const data = JSON.parse(String(reader.result));
        const res = Store.importAll(data, 'merge');
        renderList();
        if (state.selected) {
          const st = Data.get(state.selected);
          if (st) renderStock(st);
          updateDetailStar();
        }
        toast(`가져오기 완료 — 관심종목 ${res.watchlist}개, 메모 ${res.memos}개`);
      } catch (err) {
        toast('파일을 읽지 못했습니다. 백업 파일이 맞는지 확인해 주세요.');
      }
      els.importFile.value = '';
    };
    reader.readAsText(file);
  }

  /* ─────────────────────────── 토스트 ─────────────────────────── */
  function toast(message, opts) {
    const o = opts || {};
    clearTimeout(toastTimer);
    els.toast.innerHTML = U.escapeHtml(message);
    if (o.label && o.onAction) {
      const btn = document.createElement('button');
      btn.className = 'undo';
      btn.type = 'button';
      btn.textContent = o.label;
      btn.addEventListener('click', () => {
        o.onAction();
        els.toast.classList.remove('show');
      });
      els.toast.appendChild(btn);
    }
    els.toast.classList.add('show');
    toastTimer = setTimeout(() => els.toast.classList.remove('show'), o.duration || 3400);
  }
})(window);
