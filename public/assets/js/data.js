/* ==========================================================================
   data.js — 데이터 로딩/검색/실시간 조회
   --------------------------------------------------------------------------
   하이브리드 구조
     1) public/data/stocks.json  : GitHub Actions가 주기적으로 갱신하는 '내장 데이터'
                                   (항상 존재 → 인터넷/프록시 상태와 무관하게 화면이 뜬다)
     2) 실시간 조회              : config.js의 프록시 체인 → Yahoo Chart API
                                   (CORS 때문에 프록시가 필요, 실패하면 조용히 내장 데이터 유지)
   ========================================================================== */
(function (global) {
  'use strict';

  const CFG = global.APP_CONFIG || {};
  const state = {
    stocks: {},        // 종목 데이터 (내장 번들 + index 요약 + 상세)
    generatedAt: null,
    source: '',
    catalog: [],
    live: {},          // 이번 세션에서 실시간으로 받아온 종목
    liveMeta: {},      // symbol -> { at, ok, via }
    quotes: {},        // 오라클 실시간 시세 캐시(/api/live-quotes) — 가격만 덮어쓴다
    symbolFileTried: {}, // 상세 파일 요청을 이미 시도한 종목
    indexSymbols: null, // Set — 최신 목록(index.json)에 있는 심볼
    indexList: [],      // index.json 순서대로의 심볼 배열 (메인 전체 목록)
    curation: null,    // 서버가 남긴 종목 목록 자동 관리 기록(편입·제외)
    swing: {},         // symbol -> 스윙 추천 정보(index.json 의 swing)
    swingSkip: {},     // symbol -> 스윙 비추천 사유 한 줄
    swingMeta: null,   // index.json 의 스윙 요약(규칙·개수)
    analysis: null,    // data/analysis.json 메타(갱신 시각·출처)
    analysisItems: {}, // symbol -> 종목 분석(무슨 회사/재료/재무/리스크)
    analysisTried: false,
    analysisPromise: null,
    loaded: false,
  };

  /* ---------------- 유틸 ---------------- */
  function normalizeInput(raw) {
    const q = String(raw || '').trim();
    if (!q) return [];
    const up = q.toUpperCase();
    if (/^\d{6}$/.test(up)) return [up + '.KS', up + '.KQ'];
    if (/^\d{6}\.(KS|KQ)$/.test(up)) return [up];
    if (/^[A-Z][A-Z0-9.\-]{0,9}$/.test(up)) return [up];
    return [];
  }

  function proxyCandidates(url) {
    const enc = encodeURIComponent(url);
    const list = [];
    (CFG.proxyUrls || []).forEach((p) => {
      if (p && p.indexOf('{url}') >= 0) list.push(p.replace('{url}', enc));
    });
    if (CFG.tryDirectFetch) list.push(url);
    return list;
  }

  /** 타임아웃이 되면 요청을 실제로 중단(abort)해 네트워크가 붙잡히지 않게 한다 */
  async function fetchWithTimeout(url, ms) {
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = setTimeout(() => { if (ctrl) ctrl.abort(); }, ms);
    try {
      const res = await fetch(url, {
        mode: 'cors',
        cache: 'no-store',
        credentials: 'omit',
        signal: ctrl ? ctrl.signal : undefined,
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const text = await res.text();
      try {
        return JSON.parse(text);
      } catch (e) {
        // allorigins/get 같은 프록시는 {contents:"..."} 로 감싸서 준다
        const m = text.match(/\{[\s\S]*\}/);
        if (m) return JSON.parse(m[0]);
        throw new Error('JSON 아님');
      }
    } finally {
      clearTimeout(timer);
    }
  }

  /**
   * 여러 경로를 동시에 시도해 가장 먼저 성공한 응답을 쓴다.
   * (순차 시도는 프록시가 느릴 때 수십 초가 걸리므로 병렬로 보낸다)
   */
  async function fetchFirst(url, ms) {
    const list = proxyCandidates(url);
    if (!list.length) throw new Error('no endpoint');
    const timeout = ms || CFG.fetchTimeoutMs || 6000;
    const attempts = list.map((u) => fetchWithTimeout(u, timeout));
    if (typeof Promise.any === 'function') {
      try {
        return await Promise.any(attempts);
      } catch (e) {
        throw new Error('모든 경로 실패');
      }
    }
    let lastErr = null;
    for (const a of attempts) {
      try { return await a; } catch (e) { lastErr = e; }
    }
    throw lastErr || new Error('실패');
  }

  /* ---------------- 내장 데이터 ---------------- */
  async function loadBundled() {
    const res = await fetch(CFG.dataUrl || 'data/stocks.json', { cache: 'no-store' });
    if (!res.ok) throw new Error('데이터 파일을 불러오지 못했습니다 (HTTP ' + res.status + ')');
    const data = await res.json();
    state.stocks = {};
    Object.keys(data.stocks || {}).forEach((k) => {
      const s = data.stocks[k];
      state.stocks[String(k).toUpperCase()] = normalizeStock(s, String(k).toUpperCase());
    });
    state.generatedAt = data.generatedAt || null;
    state.source = data.source || '';
    state.loaded = true;
    return state;
  }

  async function loadCatalog() {
    try {
      const res = await fetch(CFG.catalogUrl || 'data/catalog.json', { cache: 'force-cache' });
      if (res.ok) state.catalog = await res.json();
    } catch (e) {
      state.catalog = [];
    }
    return state.catalog;
  }

  /**
   * index.json: GitHub Actions가 미리 받아 둔 전체 종목 요약.
   * 차트 데이터는 빼고 이름/가격/밸류에이션만 담아 가볍다. (검색·관심종목 표시용)
   */
  async function loadIndex() {
    try {
      const res = await fetch(CFG.indexUrl || 'data/index.json', { cache: 'no-cache' });
      if (!res.ok) return [];
      const data = await res.json();
      const known = new Set();
      const list = [];
      const swingMap = {};
      const swingSkipMap = {};
      let added = 0;
      (data.items || []).forEach((item) => {
        const sym = String(item.symbol || '').toUpperCase();
        if (!sym) return;
        known.add(sym);
        list.push(sym);
        // 스윙 추천은 종목 객체가 아니라 심볼 기준으로 따로 들고 있는다.
        // (상세 파일·실시간 시세로 종목 객체가 바뀌어도 추천 정보가 유지된다)
        if (item.swing && item.swing.type) swingMap[sym] = item.swing;
        if (item.swingSkip) swingSkipMap[sym] = item.swingSkip;
        const summary = normalizeStock(item, sym);
        const cur = state.stocks[sym];
        if (cur) {
          // 번들(기본 묶음)에 이미 있어도 최신 목록의 시세·추세·미니 스파크를 얹어 둔다.
          // 일봉(candles)은 번들/상세 파일 것을 그대로 쓴다.
          ['name', 'ticker', 'market', 'exchange', 'currency', 'price', 'prevClose', 'change',
            'changePercent', 'volume', 'marketCap', 'per', 'pbr', 'high52w', 'low52w',
            'dividendYield', 'updatedAt', 'signalBacktest'].forEach((k) => {
            if (summary[k] !== null && summary[k] !== undefined && summary[k] !== '') cur[k] = summary[k];
          });
          if (item.trend) cur.trend = item.trend;
          if (summary.spark.length) cur.spark = summary.spark;
          return;
        }
        summary.summary = true;
        state.stocks[sym] = summary;
        added++;
      });
      state.indexSymbols = known;
      state.indexList = list;
      state.curation = data.curation || null;
      state.swing = swingMap;
      state.swingSkip = swingSkipMap;
      state.swingMeta = data.swing || null;
      if (!state.generatedAt && data.generatedAt) state.generatedAt = data.generatedAt;
      state.indexCount = Object.keys(state.stocks).length;
      // 목록에 이름·지표가 채워졌으니, 먼저 받아 둔 실시간 시세를 그 위에 다시 얹는다
      Object.keys(state.quotes).forEach((sym) => {
        if (state.stocks[sym]) quoteStock(sym, state.quotes[sym]);
      });
      return { added, total: state.indexCount };
    } catch (e) {
      return [];
    }
  }

  function slug(symbol) {
    return String(symbol).toUpperCase().replace(/[^A-Z0-9.\-]/g, '_');
  }

  /**
   * 종목 분석 카드 데이터(data/analysis.json) — 처음 상세 화면을 열 때 한 번만 받는다.
   * 파일이 없거나 실패해도 화면의 나머지는 그대로 동작한다(카드만 숨김).
   */
  function loadAnalysis() {
    if (state.analysisPromise) return state.analysisPromise;
    if (state.analysisTried) return Promise.resolve(state.analysisItems);
    state.analysisTried = true;
    state.analysisPromise = (async () => {
      try {
        const res = await fetch(CFG.analysisUrl || 'data/analysis.json', { cache: 'no-cache' });
        if (!res.ok) return state.analysisItems;
        const data = await res.json();
        state.analysis = data || null;
        state.analysisItems = (data && data.items) || {};
      } catch (e) {
        state.analysisItems = state.analysisItems || {};
      }
      return state.analysisItems;
    })();
    return state.analysisPromise;
  }

  /** 종목 분석 — 없으면 null */
  function analysisOf(symbol) {
    return state.analysisItems[String(symbol || '').toUpperCase()] || null;
  }

  /** 종목별 상세 파일(data/s/SYMBOL.json)을 같은 출처에서 받아 온다. 없으면 null */
  async function loadSymbolFile(symbol) {
    const sym = String(symbol).toUpperCase();
    if (state.symbolFileTried[sym]) return state.stocks[sym] && state.stocks[sym].candles.length ? state.stocks[sym] : null;
    state.symbolFileTried[sym] = true;
    try {
      const res = await fetch((CFG.symbolDir || 'data/s/') + slug(sym) + '.json', { cache: 'no-cache' });
      if (!res.ok) return null;
      const data = await res.json();
      const st = normalizeStock(data, sym);
      state.stocks[sym] = st;
      // 이미 실시간 시세를 받아 두었으면 캔들 위에 그 가격을 얹어 돌려준다
      return state.quotes[sym] ? quoteStock(sym, state.quotes[sym]) : st;
    } catch (e) {
      return null;
    }
  }

  /** 상세 데이터 보장: 이미 있으면 그대로, 없으면 종목 파일 → 실시간 순으로 시도 */
  async function ensureFull(symbol) {
    const sym = String(symbol).toUpperCase();
    const quote = state.quotes[sym];
    if (state.live[sym] && state.live[sym].candles.length) return state.live[sym];
    const cur = state.stocks[sym];
    if (cur && cur.candles && cur.candles.length) return quote ? quoteStock(sym, quote) : cur;
    const file = await loadSymbolFile(sym);
    if (file && file.candles.length) return quote ? quoteStock(sym, quote) : file;
    return await fetchLive(sym);
  }

  function normalizeStock(s, symbol) {
    const sym = String(symbol || s.symbol).toUpperCase();
    const market = s.market || (/\.(KS|KQ)$/.test(sym) ? 'KR' : 'US');
    return {
      symbol: sym,
      ticker: s.ticker || (market === 'KR' ? sym.split('.')[0] : sym),
      name: s.name || sym,
      nameEn: s.nameEn || s.name || sym,
      market,
      exchange: s.exchange || '',
      currency: s.currency || (market === 'KR' ? 'KRW' : 'USD'),
      price: num(s.price),
      prevClose: num(s.prevClose),
      change: num(s.change),
      changePercent: num(s.changePercent),
      open: num(s.open),
      high: num(s.high),
      low: num(s.low),
      volume: num(s.volume),
      marketCap: num(s.marketCap),
      per: num(s.per),
      forwardPer: num(s.forwardPer),
      pbr: num(s.pbr),
      eps: num(s.eps),
      bps: num(s.bps),
      high52w: num(s.high52w),
      low52w: num(s.low52w),
      dividendYield: num(s.dividendYield),
      dividendPerShare: num(s.dividendPerShare),
      targetMeanPrice: num(s.targetMeanPrice),
      recommendation: s.recommendation || null,
      source: s.source || '',
      updatedAt: s.updatedAt || null,
      trend: s.trend || null,
      // 과거 신호 백테스트 (index.json·종목 파일이 넣어 준다)
      signalBacktest: s.signalBacktest && typeof s.signalBacktest === 'object' ? s.signalBacktest : null,
      // 메인 목록 카드의 미니 스파크라인용 최근 종가 (index.json 이 넣어 준다)
      spark: Array.isArray(s.spark)
        ? s.spark.map((v) => Number(v)).filter((v) => isFinite(v))
        : [],
      candles: Array.isArray(s.candles)
        ? s.candles.filter((c) => c && c.t && isFinite(c.c)).map((c) => ({
            t: c.t, o: num(c.o), h: num(c.h), l: num(c.l), c: num(c.c), v: num(c.v) || 0,
          }))
        : [],
      live: false,
    };
  }

  function num(v) {
    if (v === null || v === undefined || v === '') return null;
    const n = Number(v);
    return isFinite(n) ? n : null;
  }

  /* ---------------- 실시간 ---------------- */
  function parseChart(json, symbol) {
    const chart = json && json.chart;
    if (!chart) throw new Error('응답 형식 오류');
    if (chart.error) throw new Error(chart.error.description || 'Yahoo 오류');
    const result = (chart.result || [])[0];
    if (!result) throw new Error('데이터 없음');
    const meta = result.meta || {};
    const q = ((result.indicators || {}).quote || [{}])[0];
    const ts = result.timestamp || [];
    const candles = [];
    for (let i = 0; i < ts.length; i++) {
      const c = q.close ? q.close[i] : null;
      if (c === null || c === undefined) continue;
      const d = new Date(ts[i] * 1000);
      const y = d.getUTCFullYear();
      const m = String(d.getUTCMonth() + 1).padStart(2, '0');
      const day = String(d.getUTCDate()).padStart(2, '0');
      candles.push({
        t: `${y}-${m}-${day}`,
        o: q.open && q.open[i] != null ? q.open[i] : c,
        h: q.high && q.high[i] != null ? q.high[i] : c,
        l: q.low && q.low[i] != null ? q.low[i] : c,
        c: c,
        v: (q.volume && q.volume[i]) || 0,
      });
    }
    const price = meta.regularMarketPrice != null ? meta.regularMarketPrice : candles.length ? candles[candles.length - 1].c : null;
    const prev = candles.length >= 2 ? candles[candles.length - 2].c : meta.chartPreviousClose;
    const change = price != null && prev != null ? price - prev : null;
    const market = /\.(KS|KQ)$/i.test(symbol) ? 'KR' : 'US';
    return {
      symbol: symbol.toUpperCase(),
      ticker: market === 'KR' ? symbol.split('.')[0] : symbol.toUpperCase(),
      name: meta.longName || meta.shortName || symbol,
      nameEn: meta.longName || meta.shortName || symbol,
      market: market,
      exchange: meta.fullExchangeName || meta.exchangeName || '',
      currency: meta.currency || (market === 'KR' ? 'KRW' : 'USD'),
      price: price,
      prevClose: prev,
      change: change,
      changePercent: change != null && prev ? (change / prev) * 100 : meta.regularMarketChangePercent,
      open: meta.regularMarketOpen != null ? meta.regularMarketOpen : candles.length ? candles[candles.length - 1].o : null,
      high: meta.regularMarketDayHigh != null ? meta.regularMarketDayHigh : null,
      low: meta.regularMarketDayLow != null ? meta.regularMarketDayLow : null,
      volume: meta.regularMarketVolume != null ? meta.regularMarketVolume : candles.length ? candles[candles.length - 1].v : null,
      high52w: meta.fiftyTwoWeekHigh || null,
      low52w: meta.fiftyTwoWeekLow || null,
      candles: candles,
      updatedAt: new Date().toISOString(),
      source: 'yahoo-live',
      live: true,
    };
  }

  async function fetchKrFundamentals(symbol) {
    const code = symbol.split('.')[0];
    const url = 'https://m.stock.naver.com/api/stock/' + code + '/integration';
    try {
      const data = await fetchFirst(url, 5000);
      const infos = {};
      (data.totalInfos || []).forEach((i) => { infos[i.code] = i.value; });
      const parse = (s) => (s ? Number(String(s).replace(/[^\d.\-]/g, '')) : null);
      let cap = null;
      const mv = infos.marketValue || '';
      const jo = mv.match(/([\d,\.]+)\s*조/);
      const eok = mv.match(/([\d,\.]+)\s*억/);
      if (jo || eok) {
        cap = 0;
        if (jo) cap += Number(jo[1].replace(/,/g, '')) * 1e12;
        if (eok) cap += Number(eok[1].replace(/,/g, '')) * 1e8;
      }
      return {
        name: data.stockName || null,
        per: parse(infos.per),
        pbr: parse(infos.pbr),
        eps: parse(infos.eps),
        bps: parse(infos.bps),
        dividendYield: parse(infos.dividendYieldRatio),
        dividendPerShare: parse(infos.dividend),
        marketCap: cap,
        high52w: parse(infos.highPriceOf52Weeks),
        low52w: parse(infos.lowPriceOf52Weeks),
      };
    } catch (e) {
      return null;
    }
  }

  /* ---------------- 실시간 시세(오라클 /api/live-quotes) ---------------- */

  /**
   * 실시간 시세 하나를 종목 객체에 얹는다.
   * 가격·등락률·전날 종가만 바꾸고 캔들·지표·이름은 그대로 둔다.
   */
  function liveOnto(base, quote) {
    if (!base || !quote || !isFinite(quote.price) || Number(quote.price) <= 0) return base;
    const price = Number(quote.price);
    const change = num(quote.change);
    const prev = change != null ? price - change : (base.prevClose != null ? base.prevClose : null);
    const pct = num(quote.changePercent);
    return Object.assign({}, base, {
      price,
      change,
      changePercent: pct != null ? pct : base.changePercent,
      prevClose: prev != null ? prev : base.prevClose,
      currency: quote.currency || base.currency,
      live: true,
      liveQuote: true,
      liveAt: quote.ts || null,
      liveSource: quote.source || '',
      updatedAt: quote.ts || base.updatedAt || null,
    });
  }

  /** 실시간 시세를 종목 객체로 만들어 state.live 에 둔다(캔들은 원래 것을 이어 붙인다) */
  function quoteStock(symbol, quote) {
    const key = String(symbol).toUpperCase();
    const market = /\.(KS|KQ)$/i.test(key) ? 'KR' : 'US';
    const bundled = state.stocks[key] || {};
    const liveBase = state.live[key] || {};
    const base = Object.assign({
      symbol: key,
      ticker: market === 'KR' ? key.split('.')[0] : key,
      name: key,
      nameEn: key,
      market,
      currency: market === 'KR' ? 'KRW' : 'USD',
      candles: [],
    }, bundled, liveBase);
    // 시세만 먼저 받아 둔 종목(이름을 모를 때 심볼로 채운 것)이 이름을 덮어쓰지 않게 한다
    if (bundled.symbol) {
      ['symbol', 'ticker', 'name', 'nameEn', 'market', 'exchange', 'currency'].forEach((k) => {
        if (bundled[k]) base[k] = bundled[k];
      });
    }
    if ((!base.candles || !base.candles.length) && bundled.candles && bundled.candles.length) {
      base.candles = bundled.candles;
    }
    if ((!base.spark || !base.spark.length) && bundled.spark && bundled.spark.length) {
      base.spark = bundled.spark;
    }
    const merged = liveOnto(base, quote);
    if (merged && merged.live) {
      state.quotes[key] = quote;
      state.live[key] = merged;
      state.liveMeta[key] = { at: Date.now(), ok: true, via: 'live-quotes' };
    }
    return merged;
  }

  /** 여러 종목의 실시간 시세를 한번에 반영한다(카드·상세가 state.live 를 본다) */
  function applyLiveQuotes(map) {
    if (!map) return 0;
    let n = 0;
    Object.keys(map).forEach((sym) => {
      const merged = map[sym] ? quoteStock(sym, map[sym]) : null;
      if (merged && merged.live) n += 1;
    });
    return n;
  }

  /** 이 종목의 마지막 실시간 시세 — 없으면 null */
  function liveQuoteOf(symbol) {
    return state.quotes[String(symbol || '').toUpperCase()] || null;
  }

  /**
   * 실시간 시세 조회. 성공하면 state.live 에 캐시하고 종목 객체를 돌려준다.
   * 실패하면 null (호출부는 내장 데이터를 그대로 사용)
   */
  async function fetchLive(symbol) {
    const sym = String(symbol).toUpperCase();
    const range = CFG.liveRange || '2y';
    const url =
      'https://query1.finance.yahoo.com/v8/finance/chart/' +
      encodeURIComponent(sym) +
      '?range=' + range + '&interval=1d&includePrePost=false';

    let lastErr = null;
    try {
      const json = await fetchFirst(url, CFG.fetchTimeoutMs || 6000);
      const parsed = parseChart(json, sym);
      if (!parsed.candles.length) throw new Error('일봉 없음');

      const base = state.stocks[sym] || null;
      let fund = null;
      if (parsed.market === 'KR') {
        fund = await fetchKrFundamentals(sym); // 실패해도 무시
      }
      const merged = Object.assign({}, base, parsed);
      if (fund) {
        merged.name = fund.name || (base && base.name) || merged.name;
        ['per', 'pbr', 'eps', 'bps', 'dividendYield', 'dividendPerShare', 'marketCap', 'high52w', 'low52w'].forEach((k) => {
          if (fund[k] != null) merged[k] = fund[k];
        });
      }
      if (base && base.name && parsed.market === 'KR') merged.name = base.name;
      merged.live = true;
      merged.source = parsed.market === 'KR' ? 'yahoo-live+naver' : 'yahoo-live';
      const quote = state.quotes[sym];
      const final = quote ? liveOnto(merged, quote) : merged;   // 서버 실시간 값이 있으면 그쪽이 최신
      state.live[sym] = final;
      state.liveMeta[sym] = { at: Date.now(), ok: true, via: quote ? 'yahoo-live+live-quotes' : 'auto' };
      return final;
    } catch (e) {
      lastErr = e;
    }
    // 프록시(Yahoo)가 없거나 느릴 때 — 오라클 실시간 시세로 현재가·등락률만이라도 정확히 보여 준다.
    try {
      const maps = global.LiveQuotes ? await global.LiveQuotes.fetch([sym], { force: true }) : null;
      const quote = maps && maps[sym];
      if (quote) {
        const merged = quoteStock(sym, quote);
        if (merged && merged.live) return merged;
      }
    } catch (e) { /* 아래에서 실패로 기록한다 */ }
    state.liveMeta[sym] = { at: Date.now(), ok: false, error: lastErr ? lastErr.message : 'unknown' };
    return null;
  }

  /** 화면에서 쓸 최종 종목 객체 (실시간 > 상세 > 요약) */
  function get(symbol) {
    const sym = String(symbol).toUpperCase();
    if (state.live[sym]) return state.live[sym];
    if (state.stocks[sym]) return state.stocks[sym];
    return null;
  }

  function hasFull(symbol) {
    const st = get(symbol);
    return !!(st && st.candles && st.candles.length);
  }

  function has(symbol) {
    const sym = String(symbol).toUpperCase();
    return !!(state.live[sym] || state.stocks[sym]);
  }

  function allSymbols() {
    const set = new Set(Object.keys(state.stocks).concat(Object.keys(state.live)));
    return Array.from(set);
  }

  /** 최신 종목 목록(index.json)에 들어 있는 심볼인지. 목록을 아직 못 읽었으면 null */
  function inIndex(symbol) {
    if (!state.indexSymbols) return null;
    return state.indexSymbols.has(String(symbol || '').toUpperCase());
  }

  /** 스윙 추천 정보(단기/중기·이유·매수 구간·손절선) — 없으면 null */
  function swingOf(symbol) {
    return state.swing[String(symbol || '').toUpperCase()] || null;
  }

  /** 스윙 비추천 사유 한 줄 — 없으면 null */
  function swingSkipOf(symbol) {
    return state.swingSkip[String(symbol || '').toUpperCase()] || null;
  }

  /* ---------------- 검색 ---------------- */
  /** 검색 비교용 정규화 — 소문자, 공백·가운뎃점 제거 */
  function normQuery(v) {
    return String(v || '').toLowerCase().replace(/[\s·.\-_]/g, '');
  }

  /** 한글 키워드가 설정의 키와 정확히 같으면 그 그룹 종목 목록을 돌려준다 */
  function keywordSymbols(query) {
    const n = normQuery(query);
    if (n.length < 2) return [];
    const groups = CFG.searchKeywords || {};
    const keys = Object.keys(groups);
    for (let i = 0; i < keys.length; i++) {
      if (normQuery(keys[i]) === n) return (groups[keys[i]] || []).slice();
    }
    return [];
  }

  /** 종목별 한글 별칭 목록 (설정 searchAliases) */
  function aliasesOf(symbol) {
    const map = CFG.searchAliases || {};
    return map[String(symbol || '').toUpperCase()] || [];
  }

  function search(query, limit) {
    const q = String(query || '').trim();
    const lim = limit || 8;
    if (!q) return [];
    const up = q.toUpperCase();
    const nq = normQuery(q);
    const scored = [];
    const seen = new Set();
    const keyword = keywordSymbols(q);

    const score = (name, symbol) => {
      const nm = String(name || '').toUpperCase();
      const sym = String(symbol || '').toUpperCase();
      if (sym === up) return 0;
      if (sym.startsWith(up)) return 1;
      if (nm === up) return 2;
      if (nm.startsWith(up)) return 3;
      if (nm.includes(up)) return 4;
      if (sym.includes(up)) return 5;
      // 한글 별칭 (아이온큐 → IONQ 등)
      const aliases = aliasesOf(symbol).map(normQuery);
      if (nq.length >= 2) {
        if (aliases.indexOf(nq) >= 0) return 6;
        if (aliases.some((a) => a.startsWith(nq))) return 7;
        if (aliases.some((a) => a.includes(nq))) return 8;
      }
      return 99;
    };

    const consider = (item, name, symbol, market) => {
      const s = score(name, symbol);
      if (s >= 99) return;
      const key = String(symbol).toUpperCase();
      if (seen.has(key)) return;
      seen.add(key);
      scored.push({ s, item: Object.assign({ name: name, symbol: key, market: market }, item) });
    };

    state.catalog.forEach((c) => consider(c, c.name, c.symbol, c.market));
    Object.keys(state.stocks).forEach((k) => {
      const st = state.stocks[k];
      consider({ name: st.name, market: st.market, hasData: true }, st.name, k, st.market);
    });

    // 별칭 사전(config.searchAliases)에만 남은 종목도 찾아준다.
    // 자동 목록(상승 추세)에서 빠졌더라도 검색으로는 열 수 있고, 선택하면 실시간으로 받아온다.
    if (nq.length >= 2) {
      const aliasMap = CFG.searchAliases || {};
      Object.keys(aliasMap).forEach((sym) => {
        const key = String(sym).toUpperCase();
        if (seen.has(key)) return;
        const aliases = (aliasMap[sym] || []).map(normQuery);
        if (!aliases.some((a) => a === nq || a.startsWith(nq) || a.includes(nq))) return;
        const st = state.stocks[key] || state.live[key] || null;
        seen.add(key);
        scored.push({
          s: 6,
          item: {
            name: st ? st.name : (aliases[0] || key),
            symbol: key,
            market: st ? st.market : (/\.(KS|KQ)$/.test(key) ? 'KR' : 'US'),
            hasData: !!st,
          },
        });
      });
    }

    // 키워드 그룹('양자' 등)은 그룹에 속한 종목을 모두 보여준다 (설정에 적힌 순서 유지)
    const results = [];
    const picked = new Set();
    keyword.forEach((sym) => {
      const key = String(sym).toUpperCase();
      if (picked.has(key)) return;
      const st = state.live[key] || state.stocks[key] || null;
      picked.add(key);
      results.push({ symbol: key, name: st ? st.name : key, market: st ? st.market : (/\.(KS|KQ)$/.test(key) ? 'KR' : 'US') });
    });

    scored.sort((a, b) => a.s - b.s);
    const room = Math.max(lim, keyword.length);
    for (let i = 0; i < scored.length && results.length < room; i++) {
      const item = scored[i].item;
      if (picked.has(item.symbol)) continue;
      picked.add(item.symbol);
      results.push(item);
    }

    // 카탈로그에 없더라도 티커 형태면 '직접 추가' 후보를 제시
    const direct = normalizeInput(q);
    if (direct.length && !results.some((r) => direct.indexOf(r.symbol) >= 0)) {
      results.push({
        symbol: direct[0],
        name: direct[0],
        market: /\.(KS|KQ)$/.test(direct[0]) ? 'KR' : 'US',
        direct: true,
      });
    }
    return results;
  }

  /** 6자리 코드의 거래소(.KS/.KQ)를 찾아준다 (검색 결과/내장 데이터 기반) */
  function resolveKorean(symbol) {
    const sym = String(symbol).toUpperCase();
    if (state.stocks[sym] || state.live[sym]) return sym;
    if (/^\d{6}\.KS$/.test(sym)) {
      const kq = sym.replace('.KS', '.KQ');
      if (state.stocks[kq] || state.live[kq]) return kq;
    }
    return sym;
  }

  global.Data = {
    loadBundled, loadCatalog, loadIndex, loadSymbolFile, ensureFull,
    fetchLive, get, has, hasFull, allSymbols, search, normalizeInput, resolveKorean,
    keywordSymbols, aliasesOf, inIndex, swingOf, swingSkipOf, loadAnalysis, analysisOf,
    applyLiveQuotes, liveQuoteOf, quoteStock,
    state,
    get indexList() { return state.indexList.slice(); },
    get generatedAt() { return state.generatedAt; },
    get source() { return state.source; },
    get catalog() { return state.catalog; },
    get liveMeta() { return state.liveMeta; },
    get indexReady() { return !!state.indexSymbols; },
    get curation() { return state.curation; },
    get swingMeta() { return state.swingMeta; },
    get analysisMeta() { return state.analysis; },
  };
})(window);
