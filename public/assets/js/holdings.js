/* ==========================================================================
   holdings.js — 한투 보유 종목 연동 (메인 페이지)
   --------------------------------------------------------------------------
   · /auto 에서 구글 로그인(jungjs1981@gmail.com)을 한 브라우저라면, 같은 출처·같은
     Firebase 프로젝트의 인증 세션을 그대로 이어 받아 자동으로 보유 종목을 받아 온다.
     (브라우저를 새로 열어도 Firebase 가 세션을 복원하므로 팝업은 필요 없다)
   · 받아 오는 곳: 오라클 제어 API `GET /api/kis-holdings` (Firebase ID 토큰 필요).
     국내(kis-signal-trader)·미국(kis-us-signal-trader) 스윙 봇의 state/book.json 을 읽는다.
   · 로그인하지 않았거나 불러오지 못하면 이 모듈은 조용히 상태만 알린다.
     메인 주식 탭의 기존 기능은 이 모듈 없이도 100% 그대로 동작한다.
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

  // status: idle | loading | ready | signed_out | error | disabled
  const state = { status: 'idle', items: [], books: [], at: null, error: '' };

  let onChange = null;
  let auth = null;
  let user = null;
  let sdk = null;
  let timer = null;
  let busy = false;
  let transport = null;      // 테스트 대역(네트워크 없이 응답을 돌려준다)
  let watchingVisibility = false;

  /* ── 상태 ─────────────────────────────────────────────────────── */
  function snapshot() {
    return {
      status: state.status,
      items: state.items.slice(),
      books: state.books.slice(),
      at: state.at,
      error: state.error,
      count: state.items.length,
    };
  }

  function emit() {
    if (typeof onChange !== 'function') return;
    try {
      onChange(snapshot());
    } catch (e) {
      console.warn('보유 종목 화면 갱신 실패', e);
    }
  }

  function enabled() {
    return Boolean(FB.apiKey && FB.authDomain && FB.projectId && API_BASE);
  }

  function setStatus(status, error) {
    state.status = status;
    state.error = error || '';
    if (status !== 'ready') {
      state.items = [];
      state.books = [];
      state.at = null;
    }
    emit();
  }

  /* ── 서버 응답 정리 ───────────────────────────────────────────── */
  function num(v) {
    if (v === null || v === undefined || v === '') return null;
    const n = Number(v);
    return isFinite(n) ? n : null;
  }

  function normalize(h) {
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

  function apply(data) {
    const items = Array.isArray(data && data.holdings) ? data.holdings : [];
    state.items = items.map(normalize).filter((h) => h.symbol);
    state.books = Array.isArray(data && data.books) ? data.books : [];
    state.at = (data && data.now) || new Date().toISOString();
    state.status = 'ready';
    state.error = Array.isArray(data && data.errors) && data.errors.length ? data.errors.join(' · ') : '';
    emit();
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
  }

  function isOwner(u) {
    if (!u || !u.email) return false;
    const email = String(u.email).toLowerCase();
    return OWNER ? email === OWNER : true;
  }

  /* ── API ─────────────────────────────────────────────────────── */
  async function callApi(token) {
    if (transport) return transport({ token, url: API_BASE + '/api/kis-holdings' });
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const keep = setTimeout(() => { if (ctrl) ctrl.abort(); }, FETCH_TIMEOUT_MS);
    try {
      const res = await fetch(API_BASE + '/api/kis-holdings', {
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
        : (err && err.message) || '한투 보유 종목을 불러오지 못했습니다.';
      setStatus('error', msg);
    } finally {
      busy = false;
    }
    return snapshot();
  }

  /* ── 자동 갱신 (화면이 보일 때만) ─────────────────────────────── */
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

  /* ── 로그인 ───────────────────────────────────────────────────── */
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
    if (!enabled()) return { ok: false, message: '한투 보유 종목 연동이 설정되지 않았습니다.' };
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

  /* ── 시작 ─────────────────────────────────────────────────────── */
  async function init(opts) {
    onChange = (opts && opts.onChange) || null;
    if (!enabled()) {
      setStatus('disabled', '한투 보유 연동 설정이 없습니다.');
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
    apply({ holdings: items || [], books: [], errors: [], now: (meta && meta.now) || new Date().toISOString() });
    return snapshot();
  }

  function setStatusForTest(status, error) {
    setStatus(status, error);
    return snapshot();
  }

  function setTransportForTest(fn) {
    transport = typeof fn === 'function' ? fn : null;
  }

  global.Holdings = {
    init,
    refresh,
    signIn,
    signOut,
    enabled,
    normalize,
    get state() { return snapshot(); },
    __test: { injectForTest, setStatusForTest, setTransportForTest },
  };
})(window);
