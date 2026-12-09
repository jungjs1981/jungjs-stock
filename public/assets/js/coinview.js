/* ==========================================================================
   coinview.js — 코인(빗썸·업비트) 탭 화면
   --------------------------------------------------------------------------
   · 목록: 선별된 공통 대형주 80~100개를 주식 탭과 같은 카드 그리드로
     (필터 전체/매수 우위/🔥 스윙 · 정렬 신호점수/거래대금/등락률)
   · 상세: 시세·지표(신호 백테스트 Wide 카드·스윙 추천 카드·빗썸/업비트 거래대금)
     · 차트 · 개인 메모. 주식 탭과 같은 '목록 ↔ 상세' 전환.
   · 새로고침(R)은 빗썸 공개 API를 직접 조회해 시세와 선택 코인의 일봉을 갱신한다.
   ========================================================================== */
(function (global) {
  'use strict';

  const U = global.U;
  const CFG = global.APP_CONFIG || {};
  const C = () => global.Coins;

  const els = {};
  const state = {
    selected: null,
    range: '6m',
    interval: 'd',
    ma: { 5: true, 20: true, 60: true },
    signals: true,
    filter: 'all',
    sort: 'signal',
    auto: false,
    timer: null,
    loaded: false,
    loading: null,
    searchResults: [],
    searchIndex: -1,
    lastLive: null,
    memoPending: null,
    view: 'list',
    // 빗썸·업비트 보유 코인 — holdings.js 의 CoinHoldings 가 채운다 (로그인한 브라우저만)
    holds: { status: 'idle', items: [], map: Object.create(null), at: null, error: '' },
  };

  const SIGNAL_LABELS = { buy: '매수 우위', neutral: '중립', sell: '매도 주의' };
  const SWING_BADGE = { short: '🔥 단기', mid: '📈 중기' };
  const MOBILE_QUERY = '(max-width: 860px)';
  const isMobile = () => window.matchMedia(MOBILE_QUERY).matches;

  let toastFn = null;
  let chipFn = null;
  let listScrollY = 0;
  let pushedDetail = false;

  function $(id) { return document.getElementById(id); }
  function toast(message, opts) { if (toastFn) toastFn(message, opts); }

  /* ─────────────────────────── 초기화 ─────────────────────────── */
  function init(ui) {
    toastFn = (ui && ui.toast) || null;
    chipFn = (ui && ui.chip) || null;
    [
      'coinLayout', 'coinListView', 'coinDetailWrap', 'coinGrid', 'coinCount', 'coinFilterSeg', 'coinSortSeg',
      'coinCntAll', 'coinCntBuy', 'coinCntSwing', 'coinCntHold', 'coinListEmpty', 'coinListNote',
      'coinSearchInput', 'coinSearchResults', 'coinView', 'coinEmpty', 'coinName', 'coinTicker',
      'coinSwing', 'coinSource', 'coinPrice', 'coinChange', 'coinSub', 'coinSignalBadge', 'coinMetrics',
      'coinSwingCard', 'coinRangeSeg', 'coinIntervalSeg', 'coinMaSeg', 'coinSignalToggle',
      'coinPriceChart', 'coinVolumeChart', 'coinRsiChart', 'coinChartStack', 'coinChartNotice', 'coinChartFallback',
      'coinRsiValue', 'coinVolumeNote', 'coinMemo', 'coinMemoStatus', 'coinMemoMeta', 'coinMemoCount', 'coinSourceNote',
      'coinBackBtn', 'coinAutoBtn', 'coinAutoBtn2', 'coinHoldCard',
    ].forEach((id) => { els[id] = $(id); });

    state.range = global.Store.setting('coinRange', window.innerWidth < 700 ? '3m' : '6m');
    state.interval = global.Store.setting('coinInterval', 'd');
    const ma = global.Store.setting('coinMa', null);
    if (ma && typeof ma === 'object') state.ma = { 5: ma[5] !== false, 20: ma[20] !== false, 60: ma[60] !== false };
    state.signals = global.Store.setting('coinSignals', true) !== false;
    state.filter = global.Store.setting('coinFilter', 'all');
    state.sort = global.Store.setting('coinSort', 'signal');
    state.auto = global.Store.setting('coinAuto', false) === true;
    state.view = global.Store.setting('coinView', 'list') === 'detail' ? 'detail' : 'list';
    syncToolbar();
    syncAutoBtn();
    bindEvents();
    initHoldings();
  }

  function bindEvents() {
    if (els.coinFilterSeg) {
      els.coinFilterSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-filter]');
        if (!b) return;
        if (b.dataset.filter === 'hold' && state.holds.status !== 'ready') {
          onHoldFilterClick();
          return;
        }
        state.filter = b.dataset.filter;
        global.Store.setSetting('coinFilter', state.filter);
        syncToolbar();
        renderList();
      });
    }

    if (els.coinSortSeg) {
      els.coinSortSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-sort]');
        if (!b) return;
        state.sort = b.dataset.sort;
        global.Store.setSetting('coinSort', state.sort);
        syncToolbar();
        renderList();
      });
    }

    if (els.coinRangeSeg) {
      els.coinRangeSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-range]');
        if (!b) return;
        state.range = b.dataset.range;
        global.Store.setSetting('coinRange', state.range);
        syncToolbar();
        renderChart();
      });
    }

    if (els.coinIntervalSeg) {
      els.coinIntervalSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-interval]');
        if (!b) return;
        state.interval = b.dataset.interval;
        global.Store.setSetting('coinInterval', state.interval);
        syncToolbar();
        renderChart();
      });
    }

    if (els.coinMaSeg) {
      els.coinMaSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-ma]');
        if (!b) return;
        const p = b.dataset.ma;
        state.ma[p] = !state.ma[p];
        global.Store.setSetting('coinMa', state.ma);
        syncToolbar();
        renderChart();
      });
    }

    if (els.coinSignalToggle) {
      els.coinSignalToggle.addEventListener('click', () => {
        state.signals = !state.signals;
        global.Store.setSetting('coinSignals', state.signals);
        syncToolbar();
        renderChart();
        toast(state.signals ? '매수·매도 신호를 표시합니다.' : '신호 표시를 꺼습니다.');
      });
    }

    if (els.coinGrid) {
      els.coinGrid.addEventListener('click', (e) => {
        const card = e.target.closest('.coin-card');
        if (card) selectCoin(card.dataset.market, { user: true });
      });
      els.coinGrid.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          const card = e.target.closest('.coin-card');
          if (card) { e.preventDefault(); selectCoin(card.dataset.market, { user: true }); }
        }
      });
    }

    if (els.coinBackBtn) els.coinBackBtn.addEventListener('click', goList);

    window.addEventListener('popstate', () => {
      if (document.body.getAttribute('data-tab') !== 'coin') return;
      if (state.view !== 'detail') return;
      pushedDetail = false;
      setView('list', { fromHistory: true });
    });

    if (els.coinSearchInput) {
      els.coinSearchInput.addEventListener('input', onSearchInput);
      els.coinSearchInput.addEventListener('focus', () => { if (els.coinSearchInput.value.trim()) onSearchInput(); });
      els.coinSearchInput.addEventListener('keydown', onSearchKey);
      els.coinSearchResults.addEventListener('mousedown', (e) => e.preventDefault());
      document.addEventListener('click', (e) => {
        if (els.coinSearchInput && !els.coinSearchInput.parentNode.contains(e.target)) hideSearch();
      });
    }

    [els.coinAutoBtn, els.coinAutoBtn2].forEach((btn) => {
      if (!btn) return;
      btn.addEventListener('click', () => {
        setAuto(!state.auto);
        toast(state.auto ? '코인 시세를 30초마다 자동으로 갱신합니다.' : '자동 갱신을 껐습니다.');
      });
    });

    if (els.coinMemo) {
      els.coinMemo.addEventListener('input', onMemoInput);
      els.coinMemo.addEventListener('blur', flushMemoNow);
    }
  }

  function syncToolbar() {
    if (els.coinFilterSeg) {
      els.coinFilterSeg.querySelectorAll('button').forEach((b) => {
        b.classList.toggle('active', b.dataset.filter === state.filter);
        b.setAttribute('aria-pressed', String(b.dataset.filter === state.filter));
      });
    }
    if (els.coinSortSeg) els.coinSortSeg.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.sort === state.sort));
    if (els.coinRangeSeg) els.coinRangeSeg.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.range === state.range));
    if (els.coinIntervalSeg) els.coinIntervalSeg.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.interval === state.interval));
    if (els.coinMaSeg) {
      els.coinMaSeg.querySelectorAll('button').forEach((b) => {
        const on = !!state.ma[b.dataset.ma];
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', String(on));
      });
    }
    if (els.coinSignalToggle) {
      els.coinSignalToggle.classList.toggle('active', state.signals);
      els.coinSignalToggle.setAttribute('aria-pressed', String(!!state.signals));
    }
  }

  function syncAutoBtn() {
    [els.coinAutoBtn, els.coinAutoBtn2].forEach((btn) => {
      if (!btn) return;
      btn.classList.toggle('is-on', !!state.auto);
      btn.setAttribute('aria-pressed', String(!!state.auto));
      btn.textContent = state.auto ? '자동 갱신 중 (30초)' : '자동 갱신 30초';
    });
  }

  /* ───────────────────── 목록 ↔ 상세 전환 ───────────────────── */
  function setView(view, opts) {
    const o = opts || {};
    const next = view === 'detail' ? 'detail' : 'list';
    const changed = state.view !== next;
    state.view = next;
    try { global.Store.setSetting('coinView', next); } catch (e) {}
    if (els.coinListView) els.coinListView.hidden = next !== 'list';
    if (els.coinDetailWrap) els.coinDetailWrap.hidden = next !== 'detail';
    if (next === 'list') {
      if (els.coinEmpty) els.coinEmpty.hidden = true;
      if (els.coinView) els.coinView.hidden = true;
      const toList = () => window.scrollTo(0, listScrollY);
      toList();
      setTimeout(toList, 0);
      setTimeout(toList, 120);
      if (pushedDetail && !o.fromHistory) {
        pushedDetail = false;
        try { history.back(); } catch (e) {}
      }
    } else {
      if (changed) {
        listScrollY = window.scrollY || window.pageYOffset || 0;
        window.scrollTo(0, 0);
        if (!pushedDetail && !o.fromHistory) {
          try {
            history.pushState({ coinDetail: state.selected || '' }, '', location.href);
            pushedDetail = true;
          } catch (e) {}
        }
      }
    }
    setTimeout(() => { if (global.Charts) global.Charts.resize(); }, 60);
  }

  function goList() {
    flushMemoNow();
    setView('list');
    if (isMobile()) window.scrollTo(0, listScrollY);
  }

  /* ─────────────────────────── 표시 ─────────────────────────── */
  async function show() {
    if (!state.loaded) {
      showLoadingMessage();
      try {
        await C().loadIndex();
      } catch (e) {
        showFatal('코인 데이터를 불러오지 못했습니다', 'public/data/coins.json 을 읽을 수 없습니다. 잠시 후 새로고침하거나 관리자(GitHub Actions) 실행을 확인해 주세요.');
        return;
      }
      state.loaded = true;
    }
    const last = global.Store.setting('coinSelected', null);
    if (last && C().get(last)) state.selected = last;

    if (state.view === 'detail' && state.selected) {
      setView('detail', { fromHistory: true });
      renderList();
      await selectCoin(state.selected, { silent: true, keepView: true });
    } else {
      setView('list', { fromHistory: true });
      renderList();
    }
    resumeAuto();
    if (global.Charts && global.Charts.instances.coin) global.Charts.instances.coin.resize();
  }

  function hide() {
    pauseAuto();
    flushMemoNow();
  }

  /* ───────────────── 빗썸·업비트 보유 코인(💼) ─────────────────
     holdings.js 의 CoinHoldings 가 오라클 제어 API(/api/coin-holdings)에서 받아 온
     보유 코인을 목록·필터·정렬에 연결한다. 로그인하지 않았거나 불러오지 못하면
     state.holds.status 만 바뀌고 기존 화면은 그대로 동작한다. */
  function initHoldings() {
    const api = global.CoinHoldings;
    if (!api) {
      state.holds.status = 'disabled';
      return;
    }
    // 상태는 onChange 로만 받는다 (init 반환값을 덮어쓰면 로그아웃 판정보다 늦게 도착할 수 있다)
    api.init({ onChange: onHoldingsChange });
  }

  function onHoldingsChange(snap) {
    if (!snap) return;
    state.holds.status = snap.status;
    state.holds.items = snap.items || [];
    state.holds.at = snap.at || null;
    state.holds.error = snap.error || '';
    refreshHeldMarkets();
    // 목록은 화면에 보이지 않아도 다시 그려 둔다 — 저장된 필터(💼 보유)로 다시 열었을 때
    // '불러오는 중' 같은 지난 안내가 남지 않게.
    renderList();
    renderHoldCard(current());
  }

  /** 마켓(KRW-ESP) 하나에 빗썸·업비트 보유가 함께 있을 수 있어 배열로 묶는다 */
  function refreshHeldMarkets() {
    const map = Object.create(null);
    state.holds.items.forEach((h) => {
      const key = String(h.market || '').toUpperCase();
      if (!key) return;
      if (!map[key]) map[key] = [];
      map[key].push(h);
    });
    state.holds.map = map;
  }

  function holdListOf(market) {
    return state.holds.map[String(market || '').toUpperCase()] || [];
  }

  function heldMarkets() {
    return Object.keys(state.holds.map);
  }

  function heldCount() {
    return heldMarkets().length;
  }

  function holdQtyText(q) {
    if (q == null) return '—';
    return U.fmtCoinQty(q);
  }

  /** 거래소 코드 → 칩 색 클래스 (빗썸 = 주황·코랄, 업비트 = 파랑·인디고) */
  function exchangeClass(h) {
    const raw = String((h && (h.exchange || h.exchangeLabel)) || '').toLowerCase();
    if (raw.indexOf('bithumb') >= 0 || raw.indexOf('빗썸') >= 0) return 'is-bithumb';
    if (raw.indexOf('upbit') >= 0 || raw.indexOf('업비트') >= 0) return 'is-upbit';
    return 'is-other';
  }

  /** 거래소 컬러 칩 — 어느 거래소 보유분인지 한눈에 보이게 */
  function exchangeChip(h, extraClass) {
    const label = (h && h.exchangeLabel) || '';
    if (!label) return '';
    return '<span class="ex-chip ' + exchangeClass(h) + (extraClass ? ' ' + extraClass : '') + '">' +
      U.escapeHtml(label) + '</span>';
  }

  /** 카드 한 줄 — '빗썸 · 평단 133원 · 단기' (툴팁·aria-label·테스트용 텍스트) */
  function holdLineText(h) {
    const bits = [];
    if (h.exchangeLabel) bits.push(h.exchangeLabel);
    if (h.entryPrice != null) bits.push('평단 ' + fmtPx(h.entryPrice));
    if (h.strategy) bits.push(h.strategy);
    return bits.join(' · ');
  }

  /** 카드 한 줄(HTML) — [빗썸 칩] 평단 133원 · 단기 */
  function holdLineHtml(h) {
    const bits = [];
    if (h.entryPrice != null) bits.push('평단 ' + fmtPx(h.entryPrice));
    if (h.strategy) bits.push(h.strategy);
    return exchangeChip(h) +
      (bits.length ? '<span class="hold-rest">' + U.escapeHtml(bits.join(' · ')) + '</span>' : '');
  }

  /** 툴팁 — 수량·수익률·봇까지 */
  function holdTitle(h) {
    const bits = [];
    if (h.qty != null) bits.push(holdQtyText(h.qty) + '개');
    if (h.entryPrice != null) bits.push('평단 ' + fmtPx(h.entryPrice));
    if (h.returnPct != null) bits.push('수익률 ' + U.fmtPercent(h.returnPct));
    if (h.botLabel) bits.push(h.botLabel);
    return bits.join(' · ');
  }

  /** coins.json 선별 목록(data/coins.json items)에 있는 마켓인가 (검색 전용 목록은 제외) */
  function inCoinList(market) {
    const key = String(market || '').toUpperCase();
    return C().items.some((it) => it.market === key);
  }

  function heldOnlyMarkets() {
    return heldMarkets().filter((m) => !inCoinList(m));
  }

  /** 사이트 코인 목록(coins.json)에 없는 보유 코인도 카드로 보여 준다 */
  function heldCoinNode(market) {
    const it = C().get(market);
    const listed = it && inCoinList(market) && it.price != null;
    if (listed) return it;
    const h = holdListOf(market)[0] || {};
    const base = it || {};
    const symbol = h.symbol || base.symbol || String(market).split('-').pop();
    return {
      market,
      symbol,
      ticker: h.ticker || base.ticker || symbol,
      name: h.name || base.name || symbol,
      price: h.lastPrice != null ? h.lastPrice : (base.price == null ? null : base.price),
      changePercent: null,
      heldOnly: true,
      outside: true,
    };
  }

  /** `💼 보유` — 아직 보유 목록이 없으면 로그인을 안내하고, 성공하면 보유만 모아 본다 */
  function onHoldFilterClick() {
    if (state.holds.status === 'loading' || state.holds.status === 'idle') {
      toast('코인 보유 종목을 불러오는 중입니다. 잠시만 기다려 주세요.');
      return;
    }
    const api = global.CoinHoldings;
    if (!api || !api.enabled()) {
      toast('코인 보유 종목 연동이 설정되지 않았습니다.');
      return;
    }
    if (state.holds.status === 'error') {
      toast('코인 보유 종목을 다시 불러옵니다…');
      api.refresh();
      return;
    }
    toast('코인 보유 종목을 보려면 구글 로그인이 필요합니다. 로그인 창을 엽니다…');
    api.signIn().then((res) => {
      if (res && res.ok) {
        state.filter = 'hold';
        global.Store.setSetting('coinFilter', state.filter);
        syncToolbar();
        renderList();
        toast('코인 보유 종목을 불러왔습니다.');
        return;
      }
      toast((res && res.message) || '구글 로그인에 실패했습니다.', {
        label: '자동매매',
        onAction: () => { location.href = 'auto'; },
        duration: 7000,
      });
    });
  }

  /* ─────────────────────────── 카드 ─────────────────────────── */
  function signalOf(coin) {
    if (!coin) return null;
    if (coin.candles && coin.candles.length) return U.signalState(coin.candles);
    const t = coin.trend;
    if (t && t.signal) {
      const level = t.signal;
      return { level, label: SIGNAL_LABELS[level] || '중립', score: t.score == null ? 0 : t.score, reason: t.reason || t.label || '' };
    }
    if (t && t.state) {
      const level = t.state === 'up' ? 'buy' : (t.state === 'down' || t.state === 'hot') ? 'sell' : 'neutral';
      return { level, label: SIGNAL_LABELS[level], score: level === 'buy' ? 2 : level === 'sell' ? -2 : 0, reason: t.reason || t.label || '' };
    }
    return null;
  }

  function fmtPx(v) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    return U.fmtPriceShort(v, 'KRW', U.coinDigits(v)) + '원';
  }

  function sparkSvg(coin) {
    let closes = Array.isArray(coin.spark) && coin.spark.length ? coin.spark : null;
    if (!closes && coin.candles && coin.candles.length) closes = coin.candles.map((c) => c.c);
    if (!closes || closes.length < 2) {
      return (
        '<svg width="62" height="22" viewBox="0 0 62 22" aria-hidden="true" focusable="false">' +
        '<line x1="2" y1="11" x2="60" y2="11" stroke="currentColor" stroke-width="1.5" ' +
        'stroke-linecap="round" stroke-dasharray="3 3" opacity="0.3" /></svg>'
      );
    }
    const up = closes[closes.length - 1] >= closes[0];
    return U.sparkline(closes.map((c) => ({ c })), 62, 22, up);
  }

  function cardNode(coin) {
    const price = fmtPx(coin.price);
    const chg = coin.changePercent == null ? '—' : U.fmtPercent(coin.changePercent);
    const cls = U.dirClass(coin.changePercent);
    const sig = signalOf(coin);
    const sw = coin.swing;
    const holds = holdListOf(coin.market);
    const held = holds.length > 0;

    const node = document.createElement('article');
    node.className = 'stock-card coin-card' + (state.selected === coin.market ? ' is-active' : '') +
      (held ? ' is-held' : '') + (coin.heldOnly || coin.outside ? ' is-outside' : '');
    node.dataset.market = coin.market;
    if (held) node.dataset.holding = 'true';
    node.tabIndex = 0;
    node.setAttribute('role', 'button');
    node.setAttribute('aria-label',
      `${coin.name} ${coin.ticker} ${price} ${chg}${held ? ', 보유 ' + holds.map(holdLineText).join(', ') : ''}${sig ? ', ' + sig.label : ''}${sw ? ', ' + (sw.label || '스윙') : ''} — 상세 보기`);
    if (held) node.title = '빗썸·업비트 자동매매 보유 코인 — ' + holds.map(holdTitle).join(' / ');

    const sigHtml = sig
      ? `<span class="sig-badge is-${sig.level}" title="${U.escapeHtml(sig.reason)} (참고용, 투자 권유 아님)"><i></i>${sig.label}</span>`
      : '<span class="sig-badge is-none"><i></i>신호 없음</span>';
    const bt = coin.signalBacktest;
    const btChip = bt && bt.enough && bt.winRate != null
      ? `<span class="bt-chip" title="과거 신호 ${bt.trades}회 · 평균 ${U.fmtPercent(bt.avgReturn)} · 누적 ${U.fmtPercent(bt.totalReturn)} (${U.escapeHtml(bt.from || '')}~${U.escapeHtml(bt.to || '')})">승률 ${U.fmtNum(bt.winRate, 0)}%</span>`
      : '';
    const swTag = sw
      ? `<span class="swing-tag is-${sw.type}" title="${U.escapeHtml(`${sw.label || ''} (${sw.period || ''}) — ${sw.reason || ''}`)}">${SWING_BADGE[sw.type] || '스윙'}</span>`
      : '';
    const share = (coin.bithumbSharePct != null && coin.upbitSharePct != null)
      ? `<span class="cv-split">빗썸 ${U.fmtNum(coin.bithumbSharePct, 0)}% · 업비트 ${U.fmtNum(coin.upbitSharePct, 0)}%</span>`
      : '';

    const holdHtml = held
      ? `<div class="sc-hold sc-hold-coin">` +
          holds.map((h) => `<span class="hold-line" title="${U.escapeHtml(holdLineText(h) + ' — ' + holdTitle(h))}">${holdLineHtml(h)}</span>`).join('') +
        '</div>'
      : '';

    node.innerHTML =
      '<div class="sc-top">' +
        `<span class="sc-name" title="${U.escapeHtml(coin.name)}">${U.escapeHtml(coin.name)}</span>` +
        (coin.rank ? `<span class="coin-rank" title="두 거래소 합산 24시간 거래대금 순위">${coin.rank}위</span>` : '') +
      '</div>' +
      '<div class="sc-meta">' +
        '<span class="tag coin">빗썸·업비트</span>' +
        `<span class="ticker">${U.escapeHtml(coin.ticker)}</span>` +
        (held ? '<span class="qtag qtag-hold sc-hold-tag">보유</span>' : '') +
        swTag +
        (coin.heldOnly ? '<span class="outside-tag">목록 밖</span>' : '') +
      '</div>' +
      `<div class="sc-quote"><span class="sc-price">${U.escapeHtml(price)}</span>` +
        `<span class="sc-chg ${cls}">${U.escapeHtml(chg)}</span></div>` +
      holdHtml +
      `<div class="coin-value" title="빗썸·업비트 합산 24시간 거래대금">합산 ${U.escapeHtml(U.fmtTradeValue(coin.tradeValue24h))} ${share}</div>` +
      `<div class="sc-foot"><span class="sc-foot-left">${sigHtml}${btChip}</span><span class="sc-spark">${sparkSvg(coin)}</span></div>`;
    return node;
  }

  function filteredItems() {
    if (state.filter === 'hold') {
      return sortCoinRows(heldMarkets().map((m) => heldCoinNode(m)));
    }
    const list = C().items.filter((it) => {
      if (state.filter === 'buy') return (signalOf(it) || {}).level === 'buy';
      if (state.filter === 'swing') return !!it.swing;
      return true;
    });
    return pinHeld(sortCoinRows(withHeldOnly(list)));
  }

  /** 사이트 코인 목록(coins.json)에 없는 보유 코인도 카드로 보여 준다 */
  function withHeldOnly(list) {
    if (!heldCount()) return list;
    if (state.filter === 'buy' || state.filter === 'swing') return list;   // 신호·스윙 필터는 그 기준만
    const extra = heldOnlyMarkets().map(heldCoinNode);
    return extra.length ? list.concat(extra) : list;
  }

  /** 어떤 정렬·필터에서도 보유 코인은 맨 위 (보유끼리는 고른 정렬 순서를 그대로 지킨다) */
  function pinHeld(list) {
    if (!heldCount()) return list;
    const held = list.filter((it) => holdListOf(it.market).length);
    if (!held.length) return list;
    return held.concat(list.filter((it) => !holdListOf(it.market).length));
  }

  /**
   * 기본 정렬(매수 타이밍순) — ① 스윙 추천(단기→중기)·매수 우위 → ② 관망/보통 → ③ 매도 우위
   *   같은 묶음 안에서는 스윙(과거 신호) 승률 → 점수 → 등락률 순. 거래대금순·등락률순은 그대로.
   */
  function sortCoinRows(list) {
    const score = (it) => { const g = signalOf(it); return g ? g.score : -99; };
    const group = (it) => {
      if (it.swing) return 0;
      const g = signalOf(it);
      if (g && g.level === 'buy') return 0;
      if (g && g.level === 'sell') return 2;
      return 1;
    };
    const swingFirst = (it) => (it.swing ? (it.swing.type === 'mid' ? 1 : 0) : 2);
    const win = (it) => {
      if (it.swing && isFinite(it.swing.winRate)) return Number(it.swing.winRate);
      const bt = it.signalBacktest;
      if (bt && isFinite(bt.winRate)) return Number(bt.winRate);
      return -1;
    };
    const swScore = (it) => (it.swing && isFinite(it.swing.score) ? Number(it.swing.score) : score(it));
    if (state.sort === 'value') {
      list.sort((a, b) => ((b.tradeValue24h || -1) - (a.tradeValue24h || -1)) || ((a.rank || 999) - (b.rank || 999)));
    } else if (state.sort === 'change') {
      list.sort((a, b) => ((b.changePercent == null ? -Infinity : b.changePercent) - (a.changePercent == null ? -Infinity : a.changePercent)));
    } else {
      list.sort((a, b) => (group(a) - group(b))
        || (swingFirst(a) - swingFirst(b))
        || (win(b) - win(a))
        || (swScore(b) - swScore(a))
        || (b.changePercent == null ? -Infinity : b.changePercent) - (a.changePercent == null ? -Infinity : a.changePercent)
        || String(a.name).localeCompare(String(b.name), 'ko'));
    }
    return list;
  }

  function updateCounts() {
    let buy = 0;
    let swing = 0;
    let shortN = 0;
    let midN = 0;
    C().items.forEach((it) => {
      if ((signalOf(it) || {}).level === 'buy') buy++;
      if (it.swing) {
        swing++;
        if (it.swing.type === 'short') shortN++;
        else if (it.swing.type === 'mid') midN++;
      }
    });
    const extraN = state.holds.status === 'ready' ? heldOnlyMarkets().length : 0;
    const totalN = C().items.length + extraN;
    if (els.coinCount) els.coinCount.textContent = String(totalN);
    if (els.coinCntAll) els.coinCntAll.textContent = String(totalN);
    if (els.coinCntBuy) els.coinCntBuy.textContent = String(buy);
    if (els.coinCntSwing) els.coinCntSwing.textContent = String(swing);
    const heldN = heldCount();
    if (els.coinCntHold) {
      const ready = state.holds.status === 'ready';
      els.coinCntHold.textContent = ready ? String(heldN) : '';
      els.coinCntHold.hidden = !ready;
      const btn = els.coinCntHold.closest('button');
      if (btn) btn.classList.toggle('is-on-hold', ready && heldN > 0);
    }

    if (els.coinListNote) {
      const gen = C().generatedAt;
      const sel = C().selection;
      const bits = ['빗썸·업비트 공통'];
      if (gen) bits.push(`데이터 ${U.fmtDateTime(gen)} (KST)`);
      bits.push(`스윙 추천 🔥단기 ${shortN} · 📈중기 ${midN}`);
      if (state.holds.status === 'ready' && heldN) bits.push(`보유 ${heldN}종목은 맨 위 고정`);
      if (sel && sel.commonMarkets) bits.push(`공통 ${sel.commonMarkets}개 중 합산 거래대금 상위 ${C().items.length}개`);
      els.coinListNote.textContent = bits.join(' · ');
      els.coinListNote.hidden = false;
    }
  }

  function emptyMessage() {
    if (state.filter === 'hold') {
      if (state.holds.status === 'ready') {
        return '빗썸·업비트에 지금 들고 있는 코인이 없습니다.<br />봇이 사면 자동으로 맨 위에 <b>보유</b>로 올라옵니다.';
      }
      if (state.holds.status === 'loading' || state.holds.status === 'idle') return '코인 보유 종목을 불러오는 중입니다…';
      if (state.holds.status === 'disabled') return '코인 보유 종목 연동을 쓸 수 없습니다.<br /><code>config.js</code>의 <code>controlApiBase</code>를 확인해 주세요.';
      if (state.holds.status === 'error') {
        return '코인 보유 종목을 불러오지 못했습니다.<br />' +
          (state.holds.error ? `<span class="muted">${U.escapeHtml(state.holds.error)}</span><br />` : '') +
          '잠시 후 <b>↻</b> 새로고침을 누르거나 <b>💼 보유</b>를 다시 눌러 주세요.';
      }
      return '코인 보유 종목을 보려면 구글 로그인이 필요합니다.<br />' +
        '<a href="auto">자동매매 페이지</a>에서 <b>jungjs1981@gmail.com</b>으로 로그인하면 여기에 바로 나타납니다.';
    }
    if (state.filter === 'buy') return '지금은 <b>매수 우위</b> 신호인 코인이 없습니다.<br />필터를 <b>전체</b>로 바꿔 확인해 보세요.';
    if (state.filter === 'swing') {
      const n = C().items.length;
      return `지금은 <b>스윙 추천</b> 조건을 넘는 코인이 없습니다.<br />` +
        `<span class="muted">선별 ${n}개 모두 60일선 위 매수 우위 조건을 통과하지 못했습니다 — 시장 전반이 하락 추세일 때는 추천이 비는 게 정상입니다.</span>`;
    }
    if (!C().items.length) return '코인 목록을 불러오지 못했습니다.<br />잠시 후 <b>↻</b> 새로고침을 눌러 주세요.';
    return '조건에 맞는 코인이 없습니다.';
  }

  function renderList() {
    if (!els.coinGrid) return;
    updateCounts();
    const rows = filteredItems();
    els.coinGrid.innerHTML = '';
    rows.forEach((it) => els.coinGrid.appendChild(cardNode(it)));
    if (els.coinListEmpty) {
      if (rows.length) {
        els.coinListEmpty.hidden = true;
      } else {
        els.coinListEmpty.hidden = false;
        els.coinListEmpty.innerHTML = emptyMessage();
      }
    }
    markActive();
  }

  function markActive() {
    if (!els.coinGrid) return;
    els.coinGrid.querySelectorAll('.coin-card').forEach((card) => {
      card.classList.toggle('is-active', card.dataset.market === state.selected);
    });
  }

  /* ─────────────────────────── 선택 ─────────────────────────── */
  async function selectCoin(market, opts) {
    const o = opts || {};
    const m = String(market || '').toUpperCase();
    if (!m || !C().get(m)) return;
    state.selected = m;
    global.Store.setSetting('coinSelected', m);
    if (!o.silent) hideSearch();
    if (o.user && !o.keepView) setView('detail');
    markActive();

    const item = C().get(m);
    const cached = C().state.details[m];
    renderDetail(C().toCoin(item, cached ? cached.candles : null));

    if (cached && cached.candles && cached.candles.length) return;
    state.loading = m;
    const detail = await C().ensureDetail(m);
    if (state.loading === m) state.loading = null;
    if (state.selected !== m) return;
    if (detail) {
      const merged = Object.assign({}, C().get(m) || {}, detail.item || {});
      renderDetail(C().toCoin(merged, detail.candles));
    } else {
      showChartNotice('차트 데이터를 불러오지 못했습니다. 새로고침(R)을 눌러 다시 시도해 주세요.');
    }
  }

  function current() {
    if (!state.selected) return null;
    const item = C().get(state.selected);
    if (!item) return null;
    const cached = C().state.details[state.selected];
    return C().toCoin(item, cached ? cached.candles : null);
  }

  /* ─────────────────────────── 상세 ─────────────────────────── */
  function renderDetail(coin) {
    if (!coin) {
      if (els.coinEmpty) els.coinEmpty.hidden = false;
      if (els.coinView) els.coinView.hidden = true;
      return;
    }
    if (els.coinEmpty) els.coinEmpty.hidden = true;
    if (els.coinView) els.coinView.hidden = false;

    const cls = U.dirClass(coin.changePercent);
    if (els.coinName) els.coinName.textContent = coin.name;
    if (els.coinTicker) els.coinTicker.textContent = coin.ticker;
    if (els.coinSource) els.coinSource.textContent = coin.live ? '실시간 시세' : '스냅샷';
    if (els.coinPrice) els.coinPrice.textContent = fmtPx(coin.price);
    if (els.coinChange) {
      els.coinChange.className = 'quote-change ' + cls;
      els.coinChange.innerHTML = coin.changePercent == null
        ? '—'
        : `<span class="pill-chg ${cls}">${coin.change == null ? '' : (coin.change > 0 ? '+' : coin.change < 0 ? '−' : '') + fmtPx(Math.abs(coin.change)) + ' '}(${U.fmtPercent(coin.changePercent)})</span>`;
    }

    const bits = [];
    if (coin.prevClose != null) bits.push(`전일 ${fmtPx(coin.prevClose)}`);
    if (coin.open != null) bits.push(`시가 ${fmtPx(coin.open)}`);
    if (coin.high != null && coin.low != null) bits.push(`고가 ${fmtPx(coin.high)} · 저가 ${fmtPx(coin.low)}`);
    if (els.coinSub) els.coinSub.textContent = bits.join('   ') || '일봉 기준';

    renderHoldCard(coin);
    renderSwingBadge(coin);
    renderMetrics(coin);
    renderSwingCard(coin);
    renderChart(coin);
    loadMemo(coin.symbol);
    renderSourceNote(coin);
    markActive();
  }

  /** 상세 맨 위 — 지금 들고 있는 곳(거래소·평단·단기/중기·수익률) */
  function renderHoldCard(coin) {
    const box = els.coinHoldCard;
    if (!box) return;
    const key = coin && String(coin.symbol || '').indexOf('-') >= 0 ? coin.symbol : (coin && coin.market);
    const holds = coin ? holdListOf(key) : [];
    if (!holds.length) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    const rows = holds.map((h) => {
      const cls = U.dirClass(h.returnPct);
      const ret = h.returnPct == null ? '' : `<span class="chc-ret ${cls}">${U.fmtPercent(h.returnPct)}</span>`;
      const bits = [];
      if (h.qty != null) bits.push(`${holdQtyText(h.qty)}개`);
      if (h.entryPrice != null) bits.push(`평단 ${fmtPx(h.entryPrice)}`);
      if (h.botLabel) bits.push(h.botLabel);
      return '<div class="chc-row">' +
        '<div class="chc-top">' +
          exchangeChip(h, 'chc-ex') +
          (h.strategy ? `<span class="chc-tag">${U.escapeHtml(h.strategyLabel || h.strategy)}</span>` : '') +
          ret +
        '</div>' +
        `<div class="chc-sub">${U.escapeHtml(bits.join(' · '))}</div>` +
      '</div>';
    }).join('');
    box.hidden = false;
    box.innerHTML =
      '<div class="chc-head">💼 보유 중' +
      `<span class="chc-count">${holds.length}곳</span>` +
      '</div>' + rows;
  }

  function renderSwingBadge(coin) {
    const box = els.coinSwing;
    if (!box) return;
    const sw = coin.swing;
    if (!sw) {
      box.hidden = true;
      box.textContent = '';
      box.title = '';
      return;
    }
    box.hidden = false;
    box.className = 'swing-badge is-' + sw.type;
    box.textContent = (sw.type === 'short' ? '🔥 ' : '📈 ') + (sw.label || '스윙') + (sw.period ? ' · ' + sw.period : '');
    box.title = `${sw.label || '스윙'} (${sw.period || ''}) — ${sw.reason || ''}`;
  }

  function renderMetrics(coin) {
    const box = els.coinMetrics;
    if (!box) return;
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

    card(
      '합산 24시간 거래대금',
      U.fmtTradeValue(coin.tradeValue),
      coin.rank ? `빗썸·업비트 합산 ${coin.rank}위` : '두 거래소 합산',
      { info: '빗썸과 업비트 원화 마켓에서 최근 24시간 동안 거래된 금액을 더한 값입니다. 이 값으로 선별·정렬합니다.' }
    );

    card(
      '빗썸 24시간',
      U.fmtTradeValue(coin.bithumbTradeValue),
      coin.bithumbSharePct != null ? `합산의 ${U.fmtNum(coin.bithumbSharePct, 1)}%${coin.bithumbChangePercent != null ? ' · ' + U.fmtPercent(coin.bithumbChangePercent) : ''}` : '빗썸 원화',
      { info: '빗썸 원화 마켓의 24시간 거래대금입니다.' }
    );

    card(
      '업비트 24시간',
      U.fmtTradeValue(coin.upbitTradeValue),
      coin.upbitSharePct != null ? `합산의 ${U.fmtNum(coin.upbitSharePct, 1)}%${coin.upbitChangePercent != null ? ' · ' + U.fmtPercent(coin.upbitChangePercent) : ''}` : '업비트 원화',
      { info: '업비트 원화 마켓의 24시간 거래대금입니다.' }
    );

    card('24시간 거래량', U.fmtCoinQty(coin.volume), `${coin.ticker} 기준`);

    card('52주 최고', coin.high52w ? fmtPx(coin.high52w) : '—', coin.high52wDate ? String(coin.high52wDate) : undefined);
    card('52주 최저', coin.low52w ? fmtPx(coin.low52w) : '—', coin.low52wDate ? String(coin.low52wDate) : undefined);

    // 변동성 돌파 기준가 (K=0.5)
    const vb = U.volatilityTarget(coin.candles, CFG.coinVolatilityK);
    if (vb) {
      const cls = vb.broken ? 'up' : 'flat';
      card(
        `변동성 돌파(K=${vb.k})`,
        fmtPx(vb.target),
        `시가 ${fmtPx(vb.base)} + 전일폭 ${fmtPx(vb.prevRange)}×${vb.k} · ` +
          `<span class="${cls}">${vb.broken ? '돌파' : '미돌파'} ${U.fmtPercent(vb.gapPercent)}</span>`,
        { info: '래리 윌리엄스 변동성 돌파 전략의 매수 기준가입니다. 오늘 시가 + (전일 고가−전일 저가)×K.' }
      );
    } else {
      card(`변동성 돌파(K=${CFG.coinVolatilityK || 0.5})`, '—', '일봉 2개 이상 필요');
    }

    const closes = (coin.candles || []).map((c) => c.c);
    let rsiLast = null;
    if (closes.length > 15) {
      const arr = U.rsi(closes, 14);
      rsiLast = arr[arr.length - 1];
    }
    card(
      'RSI (14)',
      rsiLast == null ? '—' : U.fmtNum(rsiLast, 1),
      rsiLast == null ? '일봉 15개 이상 필요' : (rsiLast >= 70 ? '과매수 구간' : rsiLast <= 30 ? '과매도 구간' : '중립 구간'),
      { info: '70 이상은 과매수, 30 이하는 과매도로 보는 참고 지표입니다. 코인 스윙은 과열 기준을 75로 조금 넓게 봅니다.' }
    );

    // 52주 범위 게이지
    if (coin.high52w && coin.low52w && coin.price != null && coin.high52w > coin.low52w) {
      const pos = Math.min(100, Math.max(0, ((coin.price - coin.low52w) / (coin.high52w - coin.low52w)) * 100));
      const div = document.createElement('div');
      div.className = 'metric wide';
      div.innerHTML =
        '<div class="k">52주 범위</div>' +
        `<div class="range-bar"><span class="marker" style="left:${pos.toFixed(1)}%"></span></div>` +
        `<div class="range-ends"><span>${fmtPx(coin.low52w)}</span>` +
        `<span>현재 ${fmtPx(coin.price)}</span>` +
        `<span>${fmtPx(coin.high52w)}</span></div>`;
      box.appendChild(div);
    }

    renderBacktestMetric(coin, box);
  }

  /** 신호 백테스트 — 차트의 매수·매도 신호를 과거 2년에 그대로 적용한 성적 */
  function renderBacktestMetric(coin, box) {
    const bt = coin.signalBacktest;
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
    if (bt.open) bits.push(`보유 중 <span class="${U.dirClass(bt.open.return)}">${U.fmtPercent(bt.open.return)}</span>`);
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

  /** 스윙 관점 요약 — 추천이면 유형·이유·매수 구간·손절선, 아니면 사유 한 줄 */
  function renderSwingCard(coin) {
    const box = els.coinSwingCard;
    if (!box) return;
    const sw = coin.swing;
    if (!sw) {
      const skip = coin.swingSkip;
      if (!skip) {
        box.hidden = true;
        box.innerHTML = '';
        return;
      }
      box.className = 'card swing-card is-skip';
      box.hidden = false;
      box.innerHTML =
        '<p class="swing-skip"><span class="swing-skip-k">스윙 추천 아님</span>' +
        `<span>${U.escapeHtml(skip)}</span></p>`;
      return;
    }

    box.className = 'card swing-card is-' + sw.type;
    box.hidden = false;

    const range = (sw.entryLow != null && sw.entryHigh != null)
      ? `${fmtPx(sw.entryLow)} ~ ${fmtPx(sw.entryHigh)}`
      : '—';
    const price = coin.price;
    let posText = '—';
    let posCls = '';
    if (price != null && sw.entryLow != null && sw.entryHigh != null) {
      if (price > sw.entryHigh) posText = `구간 위 ${U.fmtPercent((price / sw.entryHigh - 1) * 100)}`;
      else if (price < sw.entryLow) posText = `구간 아래 ${U.fmtPercent((price / sw.entryLow - 1) * 100)}`;
      else { posText = '구간 안'; posCls = 'is-in'; }
    }
    const risk = sw.riskPct != null ? `손실 ${U.fmtPercent(-Math.abs(sw.riskPct))}` : '';
    const badge = (sw.type === 'short' ? '🔥' : '📈') + ' ' + (sw.label || '스윙');

    box.innerHTML =
      '<header class="swing-head">' +
        `<span class="swing-badge is-${U.escapeHtml(sw.type)}">${U.escapeHtml(badge)}</span>` +
        `<span class="swing-period">예상 기간 ${U.escapeHtml(sw.period || '—')}</span>` +
        (sw.winRate != null ? `<span class="swing-wr" title="차트 신호(5·20일 교차, RSI)로 과거 2년을 매매한 승률">과거 승률 ${U.fmtNum(sw.winRate, 1)}%</span>` : '') +
      '</header>' +
      `<p class="swing-reason">${U.escapeHtml(sw.reason || '')}</p>` +
      '<div class="swing-grid">' +
        '<div class="swing-item"><span class="k">참고 매수 구간</span>' +
          `<strong>${U.escapeHtml(range)}</strong>` +
          `<span class="s">${U.escapeHtml(sw.entryBasis || '')}</span></div>` +
        '<div class="swing-item"><span class="k">이탈(손절) 기준선</span>' +
          `<strong>${sw.stop != null ? U.escapeHtml(fmtPx(sw.stop)) : '—'}</strong>` +
          `<span class="s">${U.escapeHtml(sw.stopBasis || '')}${risk ? ' · ' + risk : ''}</span></div>` +
        '<div class="swing-item"><span class="k">현재가 위치</span>' +
          `<strong class="${posCls}">${U.escapeHtml(posText)}</strong>` +
          `<span class="s">${U.escapeHtml(fmtPx(coin.price))}</span></div>` +
      '</div>' +
      '<p class="swing-note">이동평균·RSI·과거 신호 승률로 계산한 코인용 참고 기준입니다(손절선은 종가 기준, 주식보다 넓게 잡음). 투자 권유가 아닙니다.</p>';
  }

  function showChartNotice(text) {
    if (!els.coinChartNotice) return;
    els.coinChartNotice.textContent = text;
    els.coinChartNotice.hidden = false;
    if (els.coinChartStack) els.coinChartStack.hidden = true;
  }

  function renderChart(coin) {
    const c = coin || current();
    if (!c) return;
    const inst = global.Charts && global.Charts.instances && global.Charts.instances.coin;
    const has = !!(c.candles && c.candles.length);
    if (els.coinChartStack) els.coinChartStack.hidden = !has;
    if (els.coinChartNotice) {
      els.coinChartNotice.hidden = has;
      if (!has) els.coinChartNotice.textContent = '차트 데이터를 불러오는 중입니다…';
    }
    if (els.coinChartFallback) els.coinChartFallback.hidden = true;
    if (!has) {
      if (inst) inst.reset();
      renderSignalBadge(c, null);
      return;
    }
    if (!inst || !global.Charts.isAvailable()) {
      if (els.coinChartFallback) els.coinChartFallback.hidden = false;
      renderSignalBadge(c, null);
      return;
    }

    const res = inst.render(c, {
      range: state.range,
      interval: state.interval,
      ma: state.ma,
      signals: state.signals,
    });
    renderSignalBadge(c, res.signal || null);

    if (els.coinRsiValue) {
      const rsi = res.rsiLast;
      if (rsi == null) {
        els.coinRsiValue.textContent = '—';
        els.coinRsiValue.className = 'rsi-value';
      } else {
        els.coinRsiValue.textContent = rsi.toFixed(1) + (rsi >= 70 ? ' · 과매수' : rsi <= 30 ? ' · 과매도' : ' · 중립');
        els.coinRsiValue.className = 'rsi-value' + (rsi >= 70 ? ' over' : rsi <= 30 ? ' under' : '');
      }
    }
    if (els.coinVolumeNote) {
      els.coinVolumeNote.textContent = res.avgVolume
        ? `최근 20${state.interval === 'w' ? '주' : '일'} 평균 ${U.fmtCoinQty(res.avgVolume)} ${c.ticker}`
        : '';
    }
  }

  function renderSignalBadge(coin, computed) {
    const box = els.coinSignalBadge;
    if (!box) return;
    const hasBars = !!(coin && coin.candles && coin.candles.length);
    const sig = computed || (hasBars ? U.signalState(coin.candles) : signalOf(coin));
    if (!sig) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    const unitKo = sig.unit === 'w' ? '주봉' : '일봉';
    box.hidden = false;
    box.className = 'signal-badge is-' + sig.level;
    box.innerHTML =
      '<span class="sb-dot" aria-hidden="true"></span>' +
      `<span class="sb-level">${U.escapeHtml(sig.label)}</span>` +
      `<span class="sb-reason">${U.escapeHtml(sig.reason)}</span>`;
    box.title = `${sig.label} — ${sig.reason}\n${unitKo}·이동평균·RSI 기반 참고용 기술적 지표이며 투자 권유가 아닙니다.`;
    box.setAttribute('aria-label', `기술적 신호 ${sig.label}. ${sig.reason}. ${unitKo} 참고용 지표이며 투자 권유가 아닙니다.`);
  }

  function renderSourceNote(coin) {
    const gen = C().generatedAt;
    const sel = C().selection;
    const bits = [];
    bits.push('시세·일봉: 빗썸·업비트 공개 API');
    bits.push('갱신: ' + (gen ? U.fmtDateTime(gen) + ' (KST)' : '—'));
    bits.push(coin.live ? '이 코인은 방금 빗썸에서 다시 받은 시세입니다.' : 'GitHub Actions가 주기적으로 갱신하는 스냅샷입니다.');
    if (coin.searchOnly) bits.push('선별 목록 밖 코인 — 이름·티커로 찾아 상세만 조회했습니다.');
    if (sel && sel.commonMarkets) {
      bits.push(`선별: 빗썸·업비트 공통 ${sel.commonMarkets}개 중 합산 거래대금 상위 ${C().items.length}개 (스테이블·투자유의 제외)`);
    }
    if (els.coinSourceNote) els.coinSourceNote.textContent = bits.join(' · ');
  }

  /* ─────────────────────────── 메모 ─────────────────────────── */
  function loadMemo(symbol) {
    flushMemoNow();
    const meta = global.Store.getMemoMeta(symbol);
    els.coinMemo.value = global.Store.getMemo(symbol);
    els.coinMemoCount.textContent = (meta.length || 0).toLocaleString('ko-KR') + '자';
    els.coinMemoMeta.textContent = meta.updatedAt ? '마지막 저장 ' + U.fmtDateTime(meta.updatedAt) : '아직 저장된 메모가 없습니다';
    els.coinMemoStatus.textContent = '자동 저장';
    els.coinMemoStatus.classList.remove('saved');
  }

  function onMemoInput() {
    const symbol = state.selected;
    if (!symbol) return;
    const value = els.coinMemo.value;
    els.coinMemoCount.textContent = value.length.toLocaleString('ko-KR') + '자';
    els.coinMemoStatus.textContent = '입력 중…';
    els.coinMemoStatus.classList.remove('saved');
    if (state.memoPending) clearTimeout(state.memoPending.timer);
    state.memoPending = {
      symbol,
      value,
      timer: setTimeout(() => {
        const at = global.Store.setMemo(symbol, value);
        state.memoPending = null;
        if (at && state.selected === symbol) {
          els.coinMemoStatus.textContent = '저장됨 ' + new Date(at).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
          els.coinMemoStatus.classList.add('saved');
          const meta = global.Store.getMemoMeta(symbol);
          els.coinMemoMeta.textContent = meta.updatedAt ? '마지막 저장 ' + U.fmtDateTime(meta.updatedAt) : '아직 저장된 메모가 없습니다';
        }
      }, CFG.memoDebounceMs || 600),
    };
  }

  function flushMemoNow() {
    if (!state.memoPending) return;
    clearTimeout(state.memoPending.timer);
    global.Store.setMemo(state.memoPending.symbol, state.memoPending.value);
    state.memoPending = null;
  }

  /* ─────────────────────────── 검색 ─────────────────────────── */
  function onSearchInput() {
    const q = els.coinSearchInput.value;
    if (!q.trim()) { hideSearch(); return; }
    state.searchResults = C().search(q, 10);
    state.searchIndex = -1;
    renderSearchResults();
  }

  function renderSearchResults() {
    const box = els.coinSearchResults;
    box.innerHTML = '';
    if (!state.searchResults.length) {
      box.innerHTML = '<div class="search-empty">일치하는 코인이 없습니다.<br />심볼(예: BTC)이나 한글 이름으로 검색해 보세요.</div>';
      box.hidden = false;
      return;
    }
    state.searchResults.forEach((it, i) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'search-item' + (i === state.searchIndex ? ' active' : '');
      btn.setAttribute('role', 'option');
      btn.dataset.market = it.market;
      const price = it.price == null ? '—' : fmtPx(it.price);
      btn.innerHTML =
        `<span class="nm"><strong>${U.escapeHtml(it.name)}</strong>` +
        `<small>${U.escapeHtml(it.symbol)} · 빗썸·업비트 원화${it.rank ? ' · 거래대금 ' + it.rank + '위' : (it.searchOnly ? ' · 선별 목록 밖' : '')}</small></span>` +
        `<span class="c-price">${U.escapeHtml(price)}</span>` +
        `<span class="c-chg ${U.dirClass(it.changePercent)}">${U.escapeHtml(it.changePercent == null ? '—' : U.fmtPercent(it.changePercent))}</span>`;
      btn.addEventListener('click', () => {
        els.coinSearchInput.value = '';
        selectCoin(it.market, { user: true });
      });
      box.appendChild(btn);
    });
    box.hidden = false;
  }

  function onSearchKey(e) {
    const box = els.coinSearchResults;
    if (!box || box.hidden) {
      if (e.key === 'Enter' && state.searchResults[0]) selectCoin(state.searchResults[0].market, { user: true });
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
      const pick = state.searchResults[state.searchIndex >= 0 ? state.searchIndex : 0];
      if (pick) { els.coinSearchInput.value = ''; selectCoin(pick.market, { user: true }); }
    } else if (e.key === 'Escape') {
      hideSearch();
    }
  }

  function hideSearch() {
    if (!els.coinSearchResults) return;
    els.coinSearchResults.hidden = true;
    state.searchIndex = -1;
  }

  /* ─────────────────────────── 새로고침 ─────────────────────────── */
  async function refresh(opts) {
    const o = opts || {};
    if (!state.loaded) { await show(); return null; }
    try {
      const markets = C().items.map((i) => i.market);
      if (state.selected && markets.indexOf(state.selected) < 0) markets.push(state.selected);
      const map = await C().fetchTickers(markets);
      C().applyTickers(map);
      state.lastLive = Date.now();
      renderList();
      const m = state.selected;
      let candles = null;
      if (m && !o.tickerOnly) {
        try { candles = await C().fetchCandles(m, CFG.coinLiveDays || 760); } catch (e) { candles = null; }
      }
      if (m) {
        const item = C().get(m);
        const cached = C().state.details[m];
        if (candles && candles.length >= 20) {
          C().state.details[m] = { item: item, candles: candles, at: Date.now(), from: 'live' };
        }
        if (state.selected === m && state.view === 'detail') {
          renderDetail(C().toCoin(item, candles && candles.length >= 20 ? candles : (cached ? cached.candles : null)));
        }
      }
      updateChip();
      if (!o.silent) {
        toast(`빗썸 시세로 갱신했습니다 — ${Object.keys(map).length}개 코인${candles && candles.length ? ', 선택 코인 일봉 ' + candles.length + '일' : ''}.`);
      }
      return map;
    } catch (e) {
      updateChip();
      if (!o.silent) toast('빗썸 시세를 받지 못했습니다. 저장된 스냅샷을 표시합니다.', { duration: 5000 });
      return null;
    }
  }

  function setAuto(on) {
    state.auto = !!on;
    global.Store.setSetting('coinAuto', state.auto);
    syncAutoBtn();
    if (state.auto) startTimer();
    else pauseAuto();
  }

  function startTimer() {
    pauseAuto();
    if (!state.auto) return;
    state.timer = setInterval(() => {
      if (document.hidden) return;
      refresh({ silent: true, tickerOnly: true });
    }, CFG.coinAutoRefreshMs || 30000);
  }

  function pauseAuto() {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
  }

  function resumeAuto() { if (state.auto) startTimer(); }

  /* ─────────────────────────── 상태 화면 ─────────────────────────── */
  function showLoadingMessage() {
    if (!els.coinGrid) return;
    if (els.coinListView) els.coinListView.hidden = false;
    if (els.coinDetailWrap) els.coinDetailWrap.hidden = true;
    if (els.coinGrid) els.coinGrid.innerHTML = '<p class="list-empty">빗썸·업비트 코인 데이터를 불러오는 중…</p>';
  }

  function showFatal(title, html) {
    if (!els.coinGrid) return;
    els.coinGrid.innerHTML = `<p class="list-empty">⚠️ <b>${U.escapeHtml(title)}</b><br />${html}</p>`;
    if (chipFn) chipFn({ mode: 'error', text: '데이터 없음' });
  }

  /* ─────────────────────── 상단 데이터 칩 ─────────────────────── */
  function updateChip() {
    if (!chipFn) return;
    const gen = C().generatedAt;
    if (!gen) { chipFn({ mode: 'error', text: '데이터 없음' }); return; }
    const liveAt = state.lastLive || C().lastLiveAt;
    if (liveAt && Date.now() - liveAt < 10 * 60 * 1000) {
      const t = new Date(liveAt).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
      chipFn({ mode: 'live', text: `실시간 · ${t}`, short: '실시간', title: `빗썸에서 방금 받은 시세입니다 (${t} 기준).` });
      return;
    }
    const ageDays = (Date.now() - new Date(gen).getTime()) / 86400000;
    const stale = ageDays > (CFG.staleDays || 4);
    chipFn({
      mode: stale ? 'stale' : 'bundled',
      text: `빗썸·업비트 스냅샷 · ${U.fmtRelative(gen)}`,
      short: `코인 ${U.fmtRelative(gen)}`,
      title: `출처: 빗썸·업비트 공개 API\n갱신: ${U.fmtDateTime(gen)} (KST)${stale ? '\n스냅샷이 오래되었습니다. 새로고침(R)을 눌러 주세요.' : ''}`,
    });
  }

  global.CoinView = {
    init,
    show,
    hide,
    refresh,
    selectCoin,
    goList,
    updateChip,
    isLoaded: () => state.loaded,
    state,
  };
})(window);
