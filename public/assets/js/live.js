/* ==========================================================================
   live.js — 오라클 실시간 시세(/api/live-quotes) 연결
   --------------------------------------------------------------------------
   목록(⭐ 종수 관심종목 · ⚛️ 양자주 · 주식)과 종목 상세의 현재가·등락률을
   스냅샷(watchlist.json·quantum.json·index.json — 07:10·16:10 갱신) 대신
   '지금' 값으로 덮어쓴다.

   · 서버: 오라클 auto-control 의 공개 시세 API `GET /api/live-quotes?symbols=...`
     (계좌·개인정보 없음, 40종목까지, 서버가 60초 캐시)
   · 화면은 먼저 스냅샷으로 즉시 그리고, 이 모듈이 비동기로 받아 온 값으로
     가격·등락률·저점 거리만 바꿔 끼운다(카드 순서·스크롤은 그대로).
   · 탭이 보이는 동안 60초마다, 탭을 다시 열 때, 새로고침(↻) 때 갱신한다.
   · 실패하면 조용히 스냅샷을 그대로 둔다(콘솔 오류도 남기지 않는다).
   ========================================================================== */
(function (global) {
  'use strict';

  const CFG = global.APP_CONFIG || {};
  const BASE = String(CFG.controlApiBase || '').replace(/\/+$/, '');
  const MAX = 40;                 // 서버와 같은 상한
  const FRESH_MS = 20000;         // 같은 종목은 20초 안에 다시 부르지 않는다
  const AUTO_MS = 60000;          // 탭이 보이는 동안 자동 갱신 주기
  const TIMEOUT_MS = 8000;

  const state = {
    quotes: Object.create(null),  // symbol -> quote
    at: Object.create(null),      // symbol -> 마지막 요청 시각(Date.now)
    updatedAt: '',                // 서버가 알려 준 갱신 시각(ISO)
    lastAt: 0,                    // 마지막 성공 시각
    lastError: '',
    timer: null,
  };

  const inflight = new Map();     // symbol -> 진행 중인 요청 Promise

  const KR_RE = /^\d{6}\.(KS|KQ)$/;
  const US_RE = /^[A-Z][A-Z0-9]{0,5}(\.[A-Z]{1,2})?$/;

  function norm(symbol) { return String(symbol || '').trim().toUpperCase(); }
  function valid(symbol) { return KR_RE.test(symbol) || US_RE.test(symbol); }

  function unique(list) {
    const out = [];
    (list || []).forEach((raw) => {
      const sym = norm(raw);
      if (!sym || !valid(sym) || out.indexOf(sym) >= 0) return;
      out.push(sym);
    });
    return out;
  }

  /** 서버 호출 — 실패하면 null (예외를 밖으로 던지지 않는다) */
  async function getJson(url) {
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = setTimeout(() => { if (ctrl) ctrl.abort(); }, TIMEOUT_MS);
    try {
      const res = await fetch(url, {
        mode: 'cors',
        cache: 'no-store',
        credentials: 'omit',
        signal: ctrl ? ctrl.signal : undefined,
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return await res.json();
    } catch (e) {
      state.lastError = e && e.message ? e.message : 'unknown';
      return null;
    } finally {
      clearTimeout(timer);
    }
  }

  async function request(symbols, opts) {
    const o = opts || {};
    const url = BASE + '/api/live-quotes?symbols=' + encodeURIComponent(symbols.join(','))
      + (o.force ? '&refresh=1' : '');
    const json = await getJson(url);
    if (!json || json.ok === false) return null;
    const quotes = json.quotes || {};
    const now = Date.now();
    Object.keys(quotes).forEach((key) => {
      const sym = norm(key);
      const q = quotes[key];
      if (!q || !isFinite(q.price) || q.price <= 0) return;
      state.quotes[sym] = q;
      state.at[sym] = now;
    });
    state.updatedAt = json.updatedAt || new Date(now).toISOString();
    state.lastAt = now;
    state.lastError = '';
    return quotes;
  }

  /**
   * 여러 종목의 실시간 시세를 받아 온다. 화면에 적용하지는 않는다.
   * 신선한 값(FRESH_MS)은 건너뛰고, 이미 진행 중인 요청은 기다린다.
   */
  async function fetchQuotes(symbols, opts) {
    const o = opts || {};
    const wanted = unique(symbols).slice(0, MAX);
    if (!wanted.length || !BASE) return null;
    const now = Date.now();
    const waits = [];
    const need = [];
    wanted.forEach((sym) => {
      if (inflight.has(sym)) { waits.push(inflight.get(sym)); return; }
      if (!o.force && state.at[sym] && now - state.at[sym] < FRESH_MS) return;
      need.push(sym);
    });
    if (need.length) {
      const job = request(need, o).then((res) => {
        need.forEach((sym) => inflight.delete(sym));
        return res;
      }, () => {
        need.forEach((sym) => inflight.delete(sym));
        return null;
      });
      need.forEach((sym) => inflight.set(sym, job));
      waits.push(job);
    }
    if (waits.length) await Promise.all(waits);

    const out = Object.create(null);
    wanted.forEach((sym) => { if (state.quotes[sym]) out[sym] = state.quotes[sym]; });
    return Object.keys(out).length ? out : null;
  }

  /** 받아 온 값을 화면(각 탭·상세)에 반영한다 */
  function apply(map) {
    if (!map) return 0;
    let n = 0;
    Object.keys(map).forEach((sym) => { if (map[sym]) n += 1; });
    if (!n) return 0;
    if (global.Data && global.Data.applyLiveQuotes) global.Data.applyLiveQuotes(map);
    if (global.Watchlist && global.Watchlist.applyLive) global.Watchlist.applyLive(map);
    if (global.Quantum && global.Quantum.applyLive) global.Quantum.applyLive(map);
    if (global.AppShell && global.AppShell.applyLiveQuotes) global.AppShell.applyLiveQuotes(map);
    return n;
  }

  /** 받아서 바로 반영 — 화면 쪽에서 부르는 기본 함수 */
  async function refresh(symbols, opts) {
    const list = symbols && symbols.length ? symbols : activeSymbols();
    const map = await fetchQuotes(list, opts);
    apply(map);
    return map;
  }

  /** 지금 보고 있는 탭의 종목들 */
  function activeSymbols() {
    const tab = (global.document && global.document.body && global.document.body.getAttribute('data-tab')) || 'stock';
    if (tab === 'watchlist' && global.Watchlist) {
      return (global.Watchlist.visible || []).map((i) => i && i.symbol);
    }
    if (tab === 'quantum' && global.Quantum) {
      return (global.Quantum.items || []).map((i) => i && i.symbol);
    }
    if (global.AppShell && global.AppShell.liveSymbols) return global.AppShell.liveSymbols();
    return [];
  }

  /** 갱신 시각 'HH:MM' (서버 시각 기준, 없으면 지금) */
  function clockText(iso) {
    const d = iso ? new Date(iso) : new Date();
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString('ko-KR', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hour12: false });
  }

  function label() {
    if (!state.lastAt) return '';
    return `● 실시간 ${clockText(state.updatedAt)}`;
  }

  function title() {
    if (!state.lastAt) return '';
    const t = clockText(state.updatedAt);
    return `실시간 현재가 (${t} 기준 · 네이버 증권/야후 · 오라클 시세 캐시 60초)`;
  }

  function tick(force) {
    if (global.document && global.document.visibilityState === 'hidden') return;
    refresh(null, { force: !!force });
  }

  /** 60초 자동 갱신 + 탭으로 돌아올 때 한 번 더 */
  function start() {
    if (!BASE || state.timer) return;
    state.timer = setInterval(() => tick(false), AUTO_MS);
    if (global.document && global.document.addEventListener) {
      global.document.addEventListener('visibilitychange', () => {
        if (global.document.visibilityState === 'visible') tick(false);
      });
    }
  }

  function stop() {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
  }

  global.LiveQuotes = {
    fetch: fetchQuotes,
    refresh,
    apply,
    start,
    stop,
    label,
    title,
    activeSymbols,
    get enabled() { return !!BASE; },
    get quotes() { return Object.assign({}, state.quotes); },
    get lastAt() { return state.lastAt; },
    get updatedAt() { return state.updatedAt; },
  };
})(window);
