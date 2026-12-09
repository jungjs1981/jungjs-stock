/* ==========================================================================
   holdings.js — 보유 종목 연동 (주식 탭 = 한투, 코인 탭 = 빗썸·업비트)
   --------------------------------------------------------------------------
   · /auto 에서 구글 로그인(jungjs1981@gmail.com)을 한 브라우저라면, 같은 출처·같은
     Firebase 프로젝트의 인증 세션을 그대로 이어 받아 자동으로 보유 종목을 받아 온다.
     (브라우저를 새로 열어도 Firebase 가 세션을 복원하므로 팝업은 필요 없다)
   · 받아 오는 곳: 오라클 제어 API (Firebase ID 토큰 필요)
       - 주식 `GET /api/kis-holdings`  → window.Holdings
         국내(kis-signal-trader)·미국(kis-us-signal-trader) 스윙 봇의 state/book.json
       - 코인 `GET /api/coin-holdings` → window.CoinHoldings
         빗썸(bithumb-trader)·업비트(upbit-trader) 스윙 봇의 state/book.json(+ 빗썸 AI)
       - 토스 `GET /api/toss-holdings` → window.TossHoldings
         토스증권 계좌의 실보유(평단·수량·평가손익) — 서버가 토스 Open API 를 읽는다
   · 하나의 클라이언트에 여러 화면이 붙을 수 있다(`on(fn)`). 보유 데이터는 한 번만 받아 온다.
   · 로그인하지 않았거나 불러오지 못하면 이 모듈은 조용히 상태만 알린다.
     각 탭의 기존 기능은 이 모듈 없이도 100% 그대로 동작한다.
   · 개인 계좌 정보라서 브라우저 저장소(localStorage)에도 남기지 않는다.
   ========================================================================== */
(function (global) {
  'use strict';

  const CFG = global.APP_CONFIG || {};
  const FB = CFG.firebaseAuth || {};
  const API_BASE = String(CFG.controlApiBase || '').replace(/\/+$/, '');
  const OWNER = String(CFG.ownerEmail || '').toLowerCase();
  const SDK = 'https://www.gstatic.com/firebasejs/11.6.0/';
  const REFRESH_MS = 60000;
  const FETCH_TIMEOUT_MS = 20000;

  let sdk = null;      // Firebase 모듈 — 두 클라이언트(주식·코인)가 함께 쓴다
  let auth = null;
  let authReady = null;

  function enabled() {
    return Boolean(FB.apiKey && FB.authDomain && FB.projectId && API_BASE);
  }

  function num(v) {
    if (v === null || v === undefined || v === '') return null;
    const n = Number(v);
    return isFinite(n) ? n : null;
  }

  /* ── Firebase (필요할 때만 CDN 모듈을 불러온다) ───────────────── */
  async function loadSdk() {
    if (sdk) return sdk;
    const [appMod, authMod] = await Promise.all([
      import(SDK + 'firebase-app.js'),
      import(SDK + 'firebase-auth.js'),
    ]);
    sdk = { appMod, authMod };
    return sdk;
  }

  async function ensureAuth() {
    if (auth) return auth;
    if (authReady) return authReady;
    authReady = (async () => {
      const { appMod, authMod } = await loadSdk();
      let app;
      try {
        app = appMod.getApps && appMod.getApps().length ? appMod.getApp() : appMod.initializeApp({
          apiKey: FB.apiKey,
          authDomain: FB.authDomain,
          projectId: FB.projectId,
          appId: FB.appId || undefined,
        });
      } catch (e) {
        app = appMod.getApp();
      }
      auth = authMod.getAuth(app);
      // /auto 와 같은 설정 — 이 출처에 로그인 세션을 남겨 두고 다음 방문에 그대로 쓴다.
      try { await authMod.setPersistence(auth, authMod.browserLocalPersistence); } catch (e) {}
      return auth;
    })();
    return authReady;
  }

  function isOwner(u) {
    if (!u || !u.email) return false;
    const email = String(u.email).toLowerCase();
    return OWNER ? email === OWNER : true;
  }

  /* ── 서버 응답 정리 ───────────────────────────────────────────── */
  /** 주식 — 한투 국내·미국 보유 종목 */
  function normalizeStock(h) {
    const src = h || {};
    const market = String(src.market || '').toUpperCase() === 'KR' ? 'KR' : 'US';
    return {
      symbol: String(src.symbol || src.code || '').toUpperCase(),
      name: String(src.name || src.symbol || ''),
      market,
      currency: src.currency || (market === 'KR' ? 'KRW' : 'USD'),
      exchange: src.exchange || '',
      qty: num(src.qty),
      entryPrice: num(src.entry_price),
      lastPrice: num(src.last_price),
      returnPct: num(src.return_pct),
      entryTime: src.entry_time || null,
      bot: src.bot || '',
      botLabel: src.bot_label || '',
    };
  }

  /** 코인 — 빗썸·업비트 스윙 봇 보유 코인 (마켓 키는 사이트의 KRW-BTC 표기와 같다) */
  function normalizeCoin(h) {
    const src = h || {};
    const market = String(src.market || '').toUpperCase();
    const symbol = String(src.symbol || src.ticker || (market.indexOf('-') >= 0 ? market.split('-')[1] : '')).toUpperCase();
    return {
      market: market || (symbol ? 'KRW-' + symbol : ''),
      symbol,
      ticker: symbol,
      name: String(src.name || symbol),
      marketType: 'COIN',
      currency: src.currency || 'KRW',
      exchange: src.exchange || '',
      exchangeLabel: src.exchange_label || src.exchange || '',
      qty: num(src.qty),
      entryPrice: num(src.entry_price),
      lastPrice: num(src.last_price),
      returnPct: num(src.return_pct),
      strategy: src.strategy || '',
      swingType: src.swing_type || '',
      strategyLabel: src.strategy_label || src.strategy || '',
      entryTime: src.entry_time || null,
      bot: src.bot || '',
      botLabel: src.bot_label || '',
    };
  }

  /** 토스 — 토스증권 계좌 실보유 (평단·수량·평가손익). 서버 응답은 토스 Open API 모양 그대로다. */
  function normalizeToss(h) {
    const src = h || {};
    const pl = src.profitLoss || {};
    const mv = src.marketValue || {};
    const daily = src.dailyProfitLoss || {};
    return {
      symbol: String(src.symbol || '').toUpperCase(),
      name: String(src.name || src.symbol || ''),
      marketCountry: String(src.marketCountry || '').toUpperCase() || (src.currency === 'KRW' ? 'KR' : 'US'),
      currency: src.currency || 'USD',
      qty: num(src.quantity),
      avgPrice: num(src.averagePurchasePrice),
      lastPrice: num(src.lastPrice),
      purchaseAmount: num(src.purchaseAmount),
      marketValue: num(mv.amount),
      marketValueAfterCost: num(mv.amountAfterCost),
      profit: num(pl.amount),
      profitAfterCost: num(pl.amountAfterCost),
      profitRate: num(pl.rate),
      profitRateAfterCost: num(pl.rateAfterCost),
      dayProfit: num(daily.amount),
      dayRate: num(daily.rate),
    };
  }

  /* ── 클라이언트 하나 (엔드포인트·정리 규칙만 다르다) ───────────── */
  function createClient(cfg) {
    const endpoint = cfg.endpoint;
    const normalize = cfg.normalize;
    const label = cfg.label;
    const keepMeta = Boolean(cfg.keepMeta);   // 요약(totals)·환율(fx)까지 화면에 넘길지

    // status: idle | loading | ready | signed_out | error | disabled
    const state = { status: 'idle', items: [], books: [], at: null, error: '', meta: null };

    let listeners = [];
    let user = null;
    let timer = null;
    let busy = false;
    let transport = null;      // 테스트 대역(네트워크 없이 응답을 돌려준다)
    let watchingVisibility = false;
    let initialized = false;   // 여러 화면이 init() 을 불러도 인증·타이머는 한 번만

    function snapshot() {
      const meta = keepMeta ? state.meta : null;
      return {
        status: state.status,
        items: state.items.slice(),
        books: state.books.slice(),
        at: state.at,
        error: state.error,
        count: state.items.length,
        totals: (meta && meta.totals) || null,
        fx: (meta && meta.fx) || null,
        stale: Boolean(meta && meta.stale),
      };
    }

    function emit() {
      const snap = snapshot();
      listeners.forEach((fn) => {
        try {
          fn(snap);
        } catch (e) {
          console.warn(label + ' 화면 갱신 실패', e);
        }
      });
    }

    /** 화면 하나 붙이기 — 해지 함수를 돌려준다 */
    function on(fn) {
      if (typeof fn !== 'function') return () => {};
      listeners.push(fn);
      return () => {
        const i = listeners.indexOf(fn);
        if (i >= 0) listeners.splice(i, 1);
      };
    }

    function setStatus(status, error) {
      state.status = status;
      state.error = error || '';
      if (status !== 'ready') {
        state.items = [];
        state.books = [];
        state.at = null;
        state.meta = null;
      }
      emit();
    }

    function apply(data) {
      const items = Array.isArray(data && data.holdings) ? data.holdings : [];
      state.items = items.map(normalize).filter((h) => h.symbol);
      state.books = Array.isArray(data && data.books) ? data.books : [];
      state.at = (data && data.now) || new Date().toISOString();
      state.meta = data || null;
      state.status = 'ready';
      state.error = Array.isArray(data && data.errors) && data.errors.length ? data.errors.join(' · ') : '';
      emit();
    }

    /* ── API ───────────────────────────────────────────────────── */
    async function callApi(token) {
      if (transport) return transport({ token, url: API_BASE + endpoint });
      const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      const keep = setTimeout(() => { if (ctrl) ctrl.abort(); }, FETCH_TIMEOUT_MS);
      try {
        const res = await fetch(API_BASE + endpoint, {
          method: 'GET',
          headers: { Authorization: 'Bearer ' + token },
          cache: 'no-store',
          credentials: 'omit',
          signal: ctrl ? ctrl.signal : undefined,
        });
        let data = null;
        try { data = await res.json(); } catch (e) { data = null; }
        if (!res.ok) {
          const err = new Error((data && data.message) || ('서버 응답 ' + res.status));
          err.status = res.status;
          throw err;
        }
        return data;
      } finally {
        clearTimeout(keep);
      }
    }

    async function fetchNow() {
      if (state.status === 'disabled') return snapshot();
      if (!user) {
        if (state.status !== 'signed_out') setStatus('signed_out');
        return snapshot();
      }
      if (busy) return snapshot();
      busy = true;
      if (state.status !== 'ready') { state.status = 'loading'; emit(); }
      try {
        let data;
        try {
          data = await callApi(await user.getIdToken());
        } catch (err) {
          if (err && err.status === 401) {
            data = await callApi(await user.getIdToken(true));   // 토큰 만료 → 새로 받아 한 번 더
          } else {
            throw err;
          }
        }
        apply(data);
      } catch (err) {
        const msg = err && err.name === 'AbortError'
          ? '제어 서버 응답이 늦습니다. 잠시 후 다시 시도해 주세요.'
          : (err && err.message) || (label + '을 불러오지 못했습니다.');
        setStatus('error', msg);
      } finally {
        busy = false;
      }
      return snapshot();
    }

    /* ── 자동 갱신 (화면이 보일 때만) ───────────────────────────── */
    function startTimer() {
      stopTimer();
      timer = setInterval(() => {
        if (document.hidden) return;
        fetchNow();
      }, REFRESH_MS);
      if (!watchingVisibility) {
        watchingVisibility = true;
        document.addEventListener('visibilitychange', () => {
          if (!document.hidden && user) fetchNow();
        });
      }
    }

    function stopTimer() {
      if (timer) clearInterval(timer);
      timer = null;
    }

    /* ── 로그인 ─────────────────────────────────────────────────── */
    function signInMessage(err) {
      const code = (err && err.code) || '';
      if (code === 'auth/popup-blocked') return '팝업이 차단되었습니다. 브라우저에서 팝업을 허용한 뒤 다시 시도해 주세요.';
      if (code === 'auth/popup-closed-by-user' || code === 'auth/cancelled-popup-request') return '로그인이 취소되었습니다.';
      if (code === 'auth/unauthorized-domain') return '이 도메인이 Firebase 인증 허용 도메인에 없습니다.';
      if (code === 'auth/operation-not-allowed') return 'Google 로그인이 Firebase 콘솔에서 사용 설정되지 않았습니다.';
      if (err && err.name === 'TypeError') return '로그인 모듈을 불러오지 못했습니다. 네트워크를 확인해 주세요.';
      return '구글 로그인에 실패했습니다. 자동매매 페이지에서 로그인해 주세요.';
    }

    /** 구글 로그인 팝업 → { ok, message } */
    async function signIn() {
      if (!enabled()) return { ok: false, message: label + ' 연동이 설정되지 않았습니다.' };
      try {
        await ensureAuth();
        const provider = new sdk.authMod.GoogleAuthProvider();
        provider.setCustomParameters({ prompt: 'select_account' });
        await sdk.authMod.signInWithPopup(auth, provider);
        return { ok: true, message: '' };
      } catch (err) {
        return { ok: false, message: signInMessage(err) };
      }
    }

    async function signOut() {
      if (!auth) return;
      try { await sdk.authMod.signOut(auth); } catch (e) {}
    }

    /* ── 시작 ───────────────────────────────────────────────────── */
    async function init(opts) {
      if (opts && typeof opts.onChange === 'function') on(opts.onChange);
      if (initialized) return snapshot();
      initialized = true;
      if (!enabled()) {
        setStatus('disabled', label + ' 연동 설정이 없습니다.');
        return snapshot();
      }
      if (state.status === 'idle') { state.status = 'loading'; emit(); }
      try {
        await ensureAuth();
        sdk.authMod.onAuthStateChanged(auth, (u) => {
          user = isOwner(u) ? u : null;
          if (user) {
            fetchNow();
            startTimer();
          } else {
            stopTimer();
            setStatus(u ? 'error' : 'signed_out', u ? '이 계정은 보유 종목을 볼 수 없습니다.' : '');
          }
        });
      } catch (err) {
        setStatus('error', signInMessage(err));
      }
      return snapshot();
    }

    function refresh() {
      return fetchNow();
    }

    /* ── 테스트 대역 (테스트·스크린샷용) ─────────────────────────── */
    function injectForTest(items, meta) {
      const payload = Object.assign({ holdings: items || [], books: [], errors: [] }, meta || {});
      if (!payload.now) payload.now = new Date().toISOString();
      apply(payload);
      return snapshot();
    }

    function setStatusForTest(status, error) {
      setStatus(status, error);
      return snapshot();
    }

    function setTransportForTest(fn) {
      transport = typeof fn === 'function' ? fn : null;
    }

    return {
      init,
      on,
      refresh,
      signIn,
      signOut,
      enabled,
      normalize,
      get state() { return snapshot(); },
      __test: { injectForTest, setStatusForTest, setTransportForTest },
    };
  }

  const holdings = createClient({
    endpoint: '/api/kis-holdings',
    normalize: normalizeStock,
    label: '한투 보유 종목',
  });
  const coinHoldings = createClient({
    endpoint: '/api/coin-holdings',
    normalize: normalizeCoin,
    label: '코인 보유 종목',
  });
  const tossHoldings = createClient({
    endpoint: '/api/toss-holdings',
    normalize: normalizeToss,
    label: '토스 보유 종목',
    keepMeta: true,           // 합산 평가손익(totals)·환율(fx)을 양자주 탭 요약에 쓴다
  });

  global.Holdings = holdings;              // 주식 탭 (한투)
  global.CoinHoldings = coinHoldings;      // 코인 탭 (빗썸·업비트)
  global.TossHoldings = tossHoldings;      // ⚛️ 양자주 탭 (토스증권 실보유)
})(window);
