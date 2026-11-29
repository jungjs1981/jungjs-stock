/* ==========================================================================
   coins.js — 빗썸 코인 데이터 (목록·상세·실시간 조회·검색)
   --------------------------------------------------------------------------
   하이브리드 구조 (주식 탭과 같은 방식)
     1) data/coins.json     GitHub Actions(scripts/fetch_coins.py)가 만든 원화 마켓 전체
                            시세 요약 — 항상 표시된다.
     2) data/c/{SYMBOL}.json 거래대금 상위 코인의 일봉 상세. 선택할 때만 내려받는다.
     3) 빗썸 공개 API 직접 조회 (브라우저 CORS 허용) — 새로고침·상세 파일이 없는 코인.

   빗썸 응답 → 사이트 공통 종목 객체
     { symbol:'KRW-BTC', ticker:'BTC', market:'COIN', currency:'KRW', candles:[{t,o,h,l,c,v}], ... }
   ========================================================================== */
(function (global) {
  'use strict';

  const CFG = global.APP_CONFIG || {};
  const state = {
    items: [],
    byMarket: Object.create(null),
    generatedAt: null,
    source: '',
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
      name: it.name || it.symbol || it.market || '',
      nameEn: it.nameEn || it.name || '',
      price: num(it.price),
      prevClose: num(it.prevClose),
      change: num(it.change),
      changePercent: num(it.changePercent),
      open: num(it.open),
      high: num(it.high),
      low: num(it.low),
      volume24h: num(it.volume24h),
      tradeValue24h: num(it.tradeValue24h),
      high52w: num(it.high52w),
      low52w: num(it.low52w),
      high52wDate: it.high52wDate || null,
      low52wDate: it.low52wDate || null,
      rank: num(it.rank),
      hasCandles: !!it.hasCandles,
      updatedAt: it.updatedAt || null,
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
    state.generatedAt = data.generatedAt || null;
    state.source = data.source || '';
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
      tradeValue24h: num(t.acc_trade_price_24h),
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
      exchange: '빗썸',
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
      high52w: num(item.high52w),
      low52w: num(item.low52w),
      high52wDate: item.high52wDate || null,
      low52wDate: item.low52wDate || null,
      rank: num(item.rank),
      precision: global.U.coinDigits(price),
      candles: Array.isArray(candles) ? candles : [],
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
      const merged = Object.assign({}, state.byMarket[m] || {}, file);
      state.details[m] = { item: normItem(merged), candles: file.candles, at: Date.now(), from: 'static' };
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

  /** 실시간 시세를 목록/상세 캐시에 반영 */
  function applyTickers(map) {
    Object.keys(map || {}).forEach((market) => {
      const t = map[market];
      const cur = state.byMarket[market];
      state.byMarket[market] = cur ? Object.assign({}, cur, t) : normItem(t);
      state.liveMeta[market] = { at: Date.now(), ok: true };
    });
    // 순위는 24시간 거래대금 기준으로 다시 매기고, 새로 상장된 코인도 목록에 넣는다.
    const markets = [];
    const seen = Object.create(null);
    state.items.concat(Object.keys(state.byMarket).map((m) => state.byMarket[m])).forEach((it) => {
      if (!it || !it.market || seen[it.market]) return;
      seen[it.market] = true;
      markets.push(it);
    });
    state.items = markets.sort((a, b) => ((b.tradeValue24h || -1) - (a.tradeValue24h || -1)));
    state.items.forEach((it, idx) => { it.rank = idx + 1; });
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
    state.items.forEach((it) => {
      const name = normQuery(it.name);
      const en = normQuery(it.nameEn);
      const sym = normQuery(it.symbol);
      const market = normQuery(it.market);
      let s = 99;
      if (sym === nq || market === nq) s = 0;
      else if (sym.startsWith(nq)) s = 1;
      else if (name === nq) s = 2;
      else if (name.startsWith(nq)) s = 3;
      else if (en.startsWith(nq)) s = 4;
      else if (name.indexOf(nq) >= 0) s = 5;
      else if (en.indexOf(nq) >= 0) s = 6;
      else if (market.indexOf(nq) >= 0) s = 7;
      if (s < 99) scored.push({ s, item: it });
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
    get lastLiveAt() { return state.lastLiveAt || null; },
  };
})(window);
