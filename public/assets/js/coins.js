/* ==========================================================================
   coins.js — 빗썸·업비트 통합 코인 데이터 (목록·상세·실시간 조회·검색)
   --------------------------------------------------------------------------
   하이브리드 구조 (주식 탭과 같은 방식)
     1) data/coins.json     GitHub Actions(scripts/fetch_coins.py)가 만든
                            빗썸·업비트 공통 대형주 80~100개 요약 — 항상 표시된다.
                            (신호 점수·과거 신호 백테스트·스윙 추천·스파크 포함)
     2) data/c/{SYMBOL}.json 선별 코인의 2년 일봉 + 상세 지표. 선택할 때만 내려받는다.
     3) 빗썸 공개 API 직접 조회 (브라우저 CORS 허용) — 새로고침·목록 밖 코인.

   빗썸 응답 → 사이트 공통 종목 객체
     { symbol:'KRW-BTC', ticker:'BTC', market:'COIN', currency:'KRW', candles:[{t,o,h,l,c,v}], ... }
   ========================================================================== */
(function (global) {
  'use strict';

  const CFG = global.APP_CONFIG || {};
  const state = {
    items: [],
    byMarket: Object.create(null),
    searchList: [],
    generatedAt: null,
    source: '',
    selection: null,
    swing: null,
    details: Object.create(null), // market -> {candles, at}
    liveMeta: Object.create(null), // market -> { at, ok }
    loaded: false,
  };

  const CHUNK = 100;   // 티커 한 요청에 넣을 마켓 수
  const PAGE = 200;    // 빗썸 일봉 한 페이지 최대

  function apiBase() {
    return String(CFG.coinApi || 'https://api.bithumb.com/v1').replace(/\/+$/, '');
  }

  function num(v) {
    if (v === null || v === undefined || v === '') return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  function slug(market) {
    const s = String(market || '');
    return s.indexOf('-') >= 0 ? s.split('-')[1] : s;
  }

  /**
   * 검색용 별칭 — '엑스알피[리플]' 의 '리플', 업비트 한글명('엑스알피(리플)')처럼
   * 괄호 안 이름과 거래소별 이름을 따로 떼어 낸다. ('리플' 검색 시 XRP가 먼저 나오게)
   */
  function aliasTokens(it) {
    const tokens = [];
    if (it.alias) tokens.push(it.alias);
    const name = String(it.name || '');
    const re = /[\[(]([^\])]+)[\])]/g;
    let m;
    while ((m = re.exec(name))) tokens.push(m[1]);
    return tokens.map(normQuery).filter(Boolean);
  }

  async function fetchJson(url, ms) {
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = setTimeout(() => { if (ctrl) ctrl.abort(); }, ms || 8000);
    try {
      const res = await fetch(url, {
        mode: 'cors',
        cache: 'no-store',
        credentials: 'omit',
        headers: { Accept: 'application/json' },
        signal: ctrl ? ctrl.signal : undefined,
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return await res.json();
    } finally {
      clearTimeout(timer);
    }
  }

  /* ---------------- 정적 데이터 ---------------- */
  function normItem(it) {
    return {
      market: String(it.market || '').toUpperCase(),
      symbol: String(it.symbol || slug(it.market) || '').toUpperCase(),
      ticker: String(it.ticker || it.symbol || slug(it.market) || '').toUpperCase(),
      name: it.name || it.symbol || it.market || '',
      nameEn: it.nameEn || it.name || '',
      alias: it.alias || '',
      price: num(it.price),
      prevClose: num(it.prevClose),
      change: num(it.change),
      changePercent: num(it.changePercent),
      open: num(it.open),
      high: num(it.high),
      low: num(it.low),
      volume24h: num(it.volume24h),
      tradeValue24h: num(it.tradeValue24h),
      bithumbTradeValue24h: num(it.bithumbTradeValue24h),
      upbitTradeValue24h: num(it.upbitTradeValue24h),
      bithumbSharePct: num(it.bithumbSharePct),
      upbitSharePct: num(it.upbitSharePct),
      bithumbPrice: num(it.bithumbPrice),
      upbitPrice: num(it.upbitPrice),
      bithumbChangePercent: num(it.bithumbChangePercent),
      upbitChangePercent: num(it.upbitChangePercent),
      high52w: num(it.high52w),
      low52w: num(it.low52w),
      high52wDate: it.high52wDate || null,
      low52wDate: it.low52wDate || null,
      rank: num(it.rank),
      hasCandles: !!it.hasCandles,
      updatedAt: it.updatedAt || null,
      candleCount: num(it.candleCount),
      // 신호·백테스트·스윙 — scripts/fetch_coins.py 가 계산해 둔 값
      trend: it.trend || null,
      indicators: it.indicators || null,
      spark: Array.isArray(it.spark) ? it.spark : null,
      signalTrades: num(it.signalTrades),
      signalWinRate: num(it.signalWinRate),
      signalAvgReturn: num(it.signalAvgReturn),
      signalTotalReturn: num(it.signalTotalReturn),
      signalEnough: it.signalEnough === undefined ? null : !!it.signalEnough,
      signalBacktest: it.signalBacktest || null,
      swing: it.swing || null,
      swingSkip: it.swingSkip || null,
      searchOnly: !!it.searchOnly,
    };
  }

  async function loadIndex(force) {
    if (state.loaded && !force) return state;
    const res = await fetch(CFG.coinDataUrl || 'data/coins.json', { cache: 'no-store' });
    if (!res.ok) throw new Error('코인 목록을 불러오지 못했습니다 (HTTP ' + res.status + ')');
    const data = await res.json();
    const items = (data.items || []).map(normItem).filter((i) => i.market);
    state.items = items;
    state.byMarket = Object.create(null);
    items.forEach((i) => { state.byMarket[i.market] = i; });

    // 목록에 없는 원화 마켓도 검색은 되게 (이름·티커만; 상세는 빗썸에서 바로 받는다)
    const list = [];
    const seen = Object.create(null);
    items.forEach((i) => {
      seen[i.market] = true;
      list.push({ market: i.market, symbol: i.symbol, name: i.name, nameEn: i.nameEn,
        alias: i.alias, tokens: aliasTokens(i) });
    });
    (data.searchable || []).forEach((s) => {
      const m = String(s.market || '').toUpperCase();
      if (!m || seen[m]) return;
      seen[m] = true;
      const light = normItem({ ...s, market: m, searchOnly: true });
      state.byMarket[m] = light;
      list.push({ market: m, symbol: light.symbol, name: light.name, nameEn: light.nameEn,
        alias: light.alias, tokens: aliasTokens(light) });
    });
    state.searchList = list;
    state.generatedAt = data.generatedAt || null;
    state.source = data.source || '';
    state.selection = data.selection || null;
    state.swing = data.swing || null;
    state.loaded = true;
    return state;
  }

  async function loadDetail(market) {
    try {
      const res = await fetch((CFG.coinDetailDir || 'data/c/') + slug(market) + '.json', { cache: 'no-cache' });
      if (!res.ok) return null;
      return await res.json();
    } catch (e) {
      return null;
    }
  }

  /* ---------------- 실시간 (빗썸 공개 API) ---------------- */
  function parseTicker(t) {
    const market = String(t.market || '').toUpperCase();
    const prev = num(t.prev_closing_price);
    const price = num(t.trade_price);
    const rate = t.signed_change_rate;
    return {
      market: market,
      symbol: slug(market),
      price: price,
      prevClose: prev,
      change: num(t.signed_change_price),
      changePercent: typeof rate === 'number' ? Math.round(rate * 100 * 100) / 100 : null,
      open: num(t.opening_price),
      high: num(t.high_price),
      low: num(t.low_price),
      volume24h: num(t.acc_trade_volume_24h),
      bithumbTradeValue24h: num(t.acc_trade_price_24h),
      high52w: num(t.highest_52_week_price),
      low52w: num(t.lowest_52_week_price),
      high52wDate: t.highest_52_week_date || null,
      low52wDate: t.lowest_52_week_date || null,
      changed: t.change || null,
      updatedAt: t.timestamp ? new Date(t.timestamp).toISOString() : null,
      live: true,
    };
  }

  /** 여러 마켓의 현재가를 한 번에(100개씩) 받아 market → 시세 맵으로 돌려준다. */
  async function fetchTickers(markets) {
    const list = (markets || []).filter(Boolean);
    if (!list.length) return {};
    const chunks = [];
    for (let i = 0; i < list.length; i += CHUNK) chunks.push(list.slice(i, i + CHUNK));
    const out = {};
    const results = await Promise.all(chunks.map(async (chunk) => {
      try {
        const data = await fetchJson(apiBase() + '/ticker?markets=' + encodeURIComponent(chunk.join(',')), 10000);
        return Array.isArray(data) ? data : [];
      } catch (e) {
        return null;
      }
    }));
    let ok = 0;
    results.forEach((rows) => {
      if (!rows) return;
      ok++;
      rows.forEach((t) => {
        const parsed = parseTicker(t);
        if (parsed.market) out[parsed.market] = parsed;
      });
    });
    if (!ok) throw new Error('빗썸 시세를 받지 못했습니다');
    return out;
  }

  /** 일봉 조회 — 200개씩 과거로 이어 받아 최대 days개 */
  async function fetchCandles(market, days) {
    const want = Math.max(30, Math.min(2000, days || CFG.coinLiveDays || 760));
    const byDate = Object.create(null);
    let to = null;
    const pages = Math.ceil(want / PAGE) + 1;
    for (let p = 0; p < pages; p++) {
      let url = apiBase() + '/candles/days?market=' + encodeURIComponent(market) + '&count=' + PAGE;
      if (to) url += '&to=' + encodeURIComponent(to);
      let page;
      try {
        page = await fetchJson(url, 10000);
      } catch (e) {
        break;
      }
      if (!Array.isArray(page) || !page.length) break;
      let oldest = null;
      page.forEach((c) => {
        const day = String(c.candle_date_time_kst || '').slice(0, 10);
        if (!day) return;
        if (!byDate[day]) {
          byDate[day] = {
            t: day,
            o: num(c.opening_price),
            h: num(c.high_price),
            l: num(c.low_price),
            c: num(c.trade_price),
            v: num(c.candle_acc_trade_volume) || 0,
          };
        }
        if (!oldest || day < oldest) oldest = day;
      });
      if (!oldest || Object.keys(byDate).length >= want) break;
      to = oldest + 'T00:00:00';
    }
    return Object.keys(byDate).sort().map((k) => byDate[k]).slice(-want);
  }

  /* ---------------- 종목 객체 ---------------- */
  function toCoin(item, candles) {
    if (!item) return null;
    const price = num(item.price);
    return {
      symbol: item.market,
      ticker: item.symbol || slug(item.market),
      market: 'COIN',
      exchange: '빗썸·업비트',
      currency: 'KRW',
      name: item.name || item.symbol || item.market,
      nameEn: item.nameEn || '',
      price: price,
      prevClose: num(item.prevClose),
      change: num(item.change),
      changePercent: num(item.changePercent),
      open: num(item.open),
      high: num(item.high),
      low: num(item.low),
      volume: num(item.volume24h),
      tradeValue: num(item.tradeValue24h),
      bithumbTradeValue: num(item.bithumbTradeValue24h),
      upbitTradeValue: num(item.upbitTradeValue24h),
      bithumbSharePct: num(item.bithumbSharePct),
      upbitSharePct: num(item.upbitSharePct),
      bithumbPrice: num(item.bithumbPrice),
      upbitPrice: num(item.upbitPrice),
      bithumbChangePercent: num(item.bithumbChangePercent),
      upbitChangePercent: num(item.upbitChangePercent),
      high52w: num(item.high52w),
      low52w: num(item.low52w),
      high52wDate: item.high52wDate || null,
      low52wDate: item.low52wDate || null,
      rank: num(item.rank),
      precision: global.U.coinDigits(price),
      candles: Array.isArray(candles) ? candles : [],
      trend: item.trend || null,
      indicators: item.indicators || null,
      spark: item.spark || null,
      signalBacktest: item.signalBacktest || null,
      signalTrades: item.signalTrades,
      signalWinRate: item.signalWinRate,
      signalEnough: item.signalEnough,
      swing: item.swing || null,
      swingSkip: item.swingSkip || null,
      hasCandles: !!item.hasCandles,
      searchOnly: !!item.searchOnly,
      live: !!item.live,
      updatedAt: item.updatedAt || null,
      source: 'bithumb',
    };
  }

  /** 상세(일봉) 보장: 정적 상세 파일 → 빗썸 실시간 일봉 → 없음 */
  async function ensureDetail(market) {
    const m = String(market || '').toUpperCase();
    const cached = state.details[m];
    if (cached && cached.candles && cached.candles.length) return cached;

    const file = await loadDetail(m);
    if (file && Array.isArray(file.candles) && file.candles.length) {
      // 상세 파일에는 지표·백테스트가 함께 있어 요약보다 최신이다.
      const merged = Object.assign({}, state.byMarket[m] || {}, normItem(file), { searchOnly: false });
      state.details[m] = { item: merged, candles: file.candles, at: Date.now(), from: 'static' };
      return state.details[m];
    }
    try {
      const candles = await fetchCandles(m, CFG.coinLiveDays || 760);
      if (candles.length >= 20) {
        state.details[m] = { item: state.byMarket[m] || null, candles, at: Date.now(), from: 'live' };
        state.liveMeta[m] = { at: Date.now(), ok: true };
        return state.details[m];
      }
    } catch (e) {
      state.liveMeta[m] = { at: Date.now(), ok: false };
    }
    return null;
  }

  /** 실시간 시세를 목록/상세 캐시에 반영 (거래대금은 빗썸 실시간 + 업비트 스냅샷 합산 유지) */
  function applyTickers(map) {
    Object.keys(map || {}).forEach((market) => {
      const t = map[market];
      const cur = state.byMarket[market];
      if (!cur) {
        state.byMarket[market] = normItem(t);
        return;
      }
      const upValue = cur.upbitTradeValue24h || 0;
      const btValue = t.bithumbTradeValue24h != null ? t.bithumbTradeValue24h : cur.bithumbTradeValue24h;
      const total = (btValue || 0) + upValue;
      state.byMarket[market] = Object.assign({}, cur, t, {
        bithumbTradeValue24h: btValue,
        tradeValue24h: total || cur.tradeValue24h,
        bithumbSharePct: total ? Math.round((btValue || 0) / total * 1000) / 10 : cur.bithumbSharePct,
        upbitSharePct: total ? Math.round(upValue / total * 1000) / 10 : cur.upbitSharePct,
        bithumbPrice: t.price != null ? t.price : cur.bithumbPrice,
        bithumbChangePercent: t.changePercent != null ? t.changePercent : cur.bithumbChangePercent,
      });
      state.liveMeta[market] = { at: Date.now(), ok: true };
    });
    // 순위는 합산 24시간 거래대금 기준으로 다시 매긴다(목록에 있는 코인만).
    state.items = state.items.slice().sort((a, b) => {
      const av = state.byMarket[a.market] || a;
      const bv = state.byMarket[b.market] || b;
      return ((bv.tradeValue24h || -1) - (av.tradeValue24h || -1));
    });
    state.items.forEach((it, idx) => {
      it.rank = idx + 1;
      if (state.byMarket[it.market]) state.byMarket[it.market].rank = idx + 1;
    });
    state.lastLiveAt = Date.now();
    return state.items;
  }

  /* ---------------- 검색 ---------------- */
  function normQuery(v) {
    return String(v || '').toLowerCase().replace(/[\s·.\-_]/g, '');
  }

  function search(query, limit) {
    const q = String(query || '').trim();
    const lim = limit || 10;
    if (!q) return [];
    const nq = normQuery(q);
    const scored = [];
    (state.searchList || []).forEach((it) => {
      const name = normQuery(it.name);
      const alias = normQuery(it.alias);
      const en = normQuery(it.nameEn);
      const sym = normQuery(it.symbol);
      const market = normQuery(it.market);
      const toks = it.tokens || [];
      let s = 99;
      if (sym === nq || market === nq) s = 0;
      else if (sym.startsWith(nq)) s = 1;
      else if (name === nq || alias === nq || toks.indexOf(nq) >= 0) s = 2;
      else if (name.startsWith(nq) || alias.startsWith(nq) || toks.some((t) => t.indexOf(nq) === 0)) s = 3;
      else if (en.startsWith(nq)) s = 4;
      else if (name.indexOf(nq) >= 0 || alias.indexOf(nq) >= 0 || toks.some((t) => t.indexOf(nq) >= 0)) s = 5;
      else if (en.indexOf(nq) >= 0) s = 6;
      else if (market.indexOf(nq) >= 0) s = 7;
      if (s < 99) {
        const full = state.byMarket[it.market];
        scored.push({ s, item: full || it });
      }
    });
    scored.sort((a, b) => (a.s - b.s) || ((a.item.rank || 999) - (b.item.rank || 999)));
    return scored.slice(0, lim).map((x) => x.item);
  }

  global.Coins = {
    state,
    loadIndex,
    loadDetail,
    ensureDetail,
    fetchTickers,
    fetchCandles,
    applyTickers,
    toCoin,
    search,
    slug,
    get: (market) => state.byMarket[String(market || '').toUpperCase()] || null,
    get generatedAt() { return state.generatedAt; },
    get source() { return state.source; },
    get items() { return state.items; },
    get selection() { return state.selection; },
    get swing() { return state.swing; },
    get lastLiveAt() { return state.lastLiveAt || null; },
  };
})(window);
