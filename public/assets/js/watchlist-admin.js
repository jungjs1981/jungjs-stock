/* ==========================================================================
   watchlist-admin.js — ⭐ 종수 관심종목 직접 검색·추가·빼기
   --------------------------------------------------------------------------
   왜 서버인가: 예전에는 scripts/watchlist.py 의 UNIVERSE 를 고쳐 푸시해야 종목이
   바뀌었다. 이제는 이 화면에서 종목을 찾아 넣고 카드의 × 로 빼면, 오라클
   auto-control 서버(state/custom_watchlist.json)가 기억해 폰·PC 어디서 열어도 같다.

   · 로그인: /auto 와 같은 Firebase 프로젝트의 구글 로그인(jungjs1981@gmail.com).
     /auto 에서 이미 로그인한 브라우저라면 세션을 그대로 이어 받아 팝업이 없다.
   · 로그인 상태
       GET  /api/watchlist            — 기본 12종목 − 뺀 것 + 직접 넣은 것(지표 계산 완료)
       GET  /api/watchlist-search?q=  — 한글 이름·6자리 코드·미국 티커 검색
       POST /api/watchlist/add        — {symbol} 넣기(뺀 기본 종목이면 되돌리기)
       POST /api/watchlist/remove     — {symbol} 빼기
   · 비로그인: 정적 watchlist.json 을 그대로 보여 주고(읽기 전용), 검색·빼기를 누르면
     구글 로그인을 안내한다. 서버가 죽어 있어도 기존 화면은 그대로 뜬다.
   ========================================================================== */
(function (global) {
  'use strict';

  const CFG = global.APP_CONFIG || {};
  const FB = CFG.firebaseAuth || {};
  const API = String(CFG.controlApiBase || '').replace(/\/+$/, '');
  const OWNER = String(CFG.ownerEmail || '').toLowerCase();
  const SDK = 'https://www.gstatic.com/firebasejs/11.6.0/';
  const REFRESH_MS = 90000;      // 탭을 보고 있을 때 서버 목록 다시 읽기
  const MIN_GAP_MS = 15000;      // 탭을 오갈 때 너무 자주 부르지 않는다
  const FETCH_TIMEOUT_MS = 25000;
  const SEARCH_DEBOUNCE_MS = 220;

  const s = {
    sdk: null,
    auth: null,
    user: null,
    userInfo: null,
    enabled: false,
    remote: false,
    busy: false,
    searching: false,
    query: '',
    results: [],
    lastFetch: 0,
    timer: null,
    searchTimer: null,
    resultToken: 0,
    toastTimer: null,
    undo: null,
    armed: null,        // {symbol, button, timer} — 빼기 두 번 누르기
  };

  const els = {};

  function $(id) { return document.getElementById(id); }
  function toastEl() { return $('wToast'); }

  /* ─────────────────────────── 준비 ─────────────────────────── */
  function init() {
    ['wSearchForm', 'wSearchInput', 'wSearchBtn', 'wResults', 'wAccount', 'wAccountState',
      'wSignInBtn', 'wHoldGrid', 'wWatchGrid', 'wToast', 'wToastMsg', 'wToastAction',
      'watchlistLayout'].forEach((id) => { els[id] = $(id); });
    if (!els.wSearchForm) return;

    s.enabled = Boolean(FB.apiKey && FB.authDomain && FB.projectId && API);

    els.wSearchForm.addEventListener('submit', (e) => {
      e.preventDefault();
      runSearch(true);
    });
    els.wSearchInput.addEventListener('input', () => {
      const q = els.wSearchInput.value.trim();
      clearTimeout(s.searchTimer);
      if (!q) {
        s.query = '';
        hideResults();
        return;
      }
      s.searchTimer = setTimeout(() => runSearch(false), SEARCH_DEBOUNCE_MS);
    });
    els.wSearchInput.addEventListener('focus', () => {
      if (!s.user) showLoginRow();
    });
    els.wSearchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') hideResults();
    });
    if (els.wSignInBtn) els.wSignInBtn.addEventListener('click', signIn);

    [els.wHoldGrid, els.wWatchGrid].forEach((grid) => {
      if (!grid) return;
      grid.addEventListener('click', (e) => {
        const btn = e.target.closest('.w-del');
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();
        onRemove(btn);
      });
    });

    // 검색 결과 밖을 누르면 결과 목록을 닫는다 (모바일에서 화면을 가리지 않게)
    document.addEventListener('click', (e) => {
      if (!els.wResults || els.wResults.hidden) return;
      if (e.target.closest('#wResults') || e.target.closest('#wSearchForm')) return;
      hideResults();
    }, true);

    if (els.wToastAction) {
      els.wToastAction.addEventListener('click', () => {
        const action = s.undo;
        hideToast();
        if (action && typeof action.fn === 'function') action.fn();
      });
    }

    if (global.Watchlist && global.Watchlist.setRemoteLoader) {
      global.Watchlist.setRemoteLoader(fetchRemote);
    }
    updateAccount();
    startAuth();
    s.timer = setInterval(() => {
      if (document.hidden || !s.user) return;
      if (document.body.dataset.tab !== 'watchlist') return;
      fetchRemote(false);
    }, REFRESH_MS);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && s.user && document.body.dataset.tab === 'watchlist') fetchRemote(false);
    });
  }

  function enabled() {
    return s.enabled;
  }

  /* ─────────────────────────── Firebase ─────────────────────────── */
  async function loadSdk() {
    if (s.sdk) return s.sdk;
    const [appMod, authMod] = await Promise.all([
      import(SDK + 'firebase-app.js'),
      import(SDK + 'firebase-auth.js'),
    ]);
    s.sdk = { appMod, authMod };
    return s.sdk;
  }

  async function ensureAuth() {
    if (s.auth) return s.auth;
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
    s.auth = authMod.getAuth(app);
    try { await authMod.setPersistence(s.auth, authMod.browserLocalPersistence); } catch (e) { /* 무시 */ }
    return s.auth;
  }

  function isOwner(u) {
    if (!u || !u.email) return false;
    const email = String(u.email).toLowerCase();
    return OWNER ? email === OWNER : true;
  }

  async function startAuth() {
    if (!s.enabled) {
      setAccountText('관심종목 저장 서버가 설정되지 않았습니다.');
      return;
    }
    try {
      await ensureAuth();
      s.sdk.authMod.onAuthStateChanged(s.auth, (u) => {
        s.user = isOwner(u) ? u : null;
        s.userInfo = s.user ? { email: s.user.email } : null;
        updateAccount();
        if (s.user) {
          fetchRemote(true);
        } else {
          s.remote = false;
          s.lastFetch = 0;
          if (global.Watchlist && global.Watchlist.setRemoteMode) global.Watchlist.setRemoteMode(false);
        }
      });
    } catch (e) {
      setAccountText('구글 로그인 모듈을 불러오지 못했습니다. 네트워크를 확인해 주세요.');
    }
  }

  function signInMessage(err) {
    const code = (err && err.code) || '';
    if (code === 'auth/popup-blocked') return '팝업이 차단되었습니다. 브라우저에서 팝업을 허용한 뒤 다시 시도해 주세요.';
    if (code === 'auth/popup-closed-by-user' || code === 'auth/cancelled-popup-request') return '로그인이 취소되었습니다.';
    if (code === 'auth/unauthorized-domain') return '이 도메인이 Firebase 인증 허용 도메인에 없습니다.';
    if (code === 'auth/operation-not-allowed') return 'Google 로그인이 Firebase 콘솔에서 사용 설정되지 않았습니다.';
    if (err && err.name === 'TypeError') return '로그인 모듈을 불러오지 못했습니다. 네트워크를 확인해 주세요.';
    return '구글 로그인에 실패했습니다. 자동매매 페이지(/auto)에서 로그인해 주세요.';
  }

  async function signIn() {
    if (!s.enabled) {
      toast('관심종목 저장 서버가 설정되지 않았습니다.');
      return;
    }
    try {
      await ensureAuth();
      const provider = new s.sdk.authMod.GoogleAuthProvider();
      provider.setCustomParameters({ prompt: 'select_account' });
      await s.sdk.authMod.signInWithPopup(s.auth, provider);
    } catch (err) {
      toast(signInMessage(err), { duration: 6000 });
    }
  }

  /* ─────────────────────────── 서버 ─────────────────────────── */
  function setAccountText(text) {
    if (els.wAccountState) els.wAccountState.textContent = text;
  }

  function updateAccount() {
    if (els.wSignInBtn) els.wSignInBtn.hidden = Boolean(s.user) || !s.enabled;
    if (s.user) {
      setAccountText('구글 로그인됨 · 넣고 뺀 종목이 폰·PC에 같이 저장됩니다');
    } else if (!s.enabled) {
      setAccountText('관심종목 저장 서버가 설정되지 않았습니다.');
    } else {
      setAccountText('종목을 직접 넣고 빼려면 구글 로그인이 필요합니다');
    }
  }

  async function callApi(path, opts) {
    const o = opts || {};
    try {
      return await callApiOnce(path, o);
    } catch (err) {
      if (err && err.status === 401 && !o.fresh) {
        return callApiOnce(path, Object.assign({}, o, { fresh: true }));   // 토큰 만료 → 새로 받아 한 번 더
      }
      throw err;
    }
  }

  async function callApiOnce(path, o) {
    const token = await s.user.getIdToken(!!o.fresh);
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const keep = setTimeout(() => { if (ctrl) ctrl.abort(); }, FETCH_TIMEOUT_MS);
    try {
      const res = await fetch(API + path, {
        method: o.method || 'GET',
        headers: Object.assign({ Authorization: 'Bearer ' + token },
          o.body ? { 'Content-Type': 'application/json' } : {}),
        body: o.body ? JSON.stringify(o.body) : undefined,
        cache: 'no-store',
        credentials: 'omit',
        signal: ctrl ? ctrl.signal : undefined,
      });
      let data = null;
      try { data = await res.json(); } catch (e) { data = null; }
      if (!res.ok) {
        const err = new Error((data && data.message) || ('서버 응답 ' + res.status));
        err.status = res.status;
        err.code = data && data.code;
        throw err;
      }
      return data || {};
    } finally {
      clearTimeout(keep);
    }
  }

  /** GET /api/watchlist — 로그인 상태에서만. 15초 스로틀 */
  async function fetchRemote(force) {
    if (!s.user) return null;
    if (s.busy) return null;
    if (!force && Date.now() - s.lastFetch < MIN_GAP_MS) return null;
    s.busy = true;
    try {
      let data;
      try {
        data = await callApi('/api/watchlist' + (force ? '?refresh=1' : ''));
      } catch (err) {
        if (err && err.status === 401) data = await callApi('/api/watchlist');
        else throw err;
      }
      if (data && Array.isArray(data.items) && global.Watchlist) {
        global.Watchlist.applyRemote(data);
        s.lastFetch = Date.now();
        s.remote = true;
        updateAccount();
        setAccountText('구글 로그인됨 · ' + (data.count || data.items.length) + '종목 · 갱신 ' +
          fmtTime(data.generatedAt) + ' · 폰·PC 같이 저장');
      }
      return data;
    } catch (err) {
      const msg = err && err.name === 'AbortError'
        ? '관심종목 서버 응답이 늦습니다. 잠시 후 다시 시도해 주세요.'
        : (err && err.message) || '관심종목을 불러오지 못했습니다.';
      setAccountText('서버 오류 — ' + msg + ' (기본 목록을 보여 줍니다)');
      return null;
    } finally {
      s.busy = false;
    }
  }

  /* ─────────────────────────── 검색 ─────────────────────────── */
  function resultRow(c, extra) {
    const name = c.name || c.symbol;
    const sym = c.ticker || c.symbol;
    const market = c.market === 'KR' ? '국내' : '미국';
    const inList = Boolean(c.inList);
    return `<div class="w-result${inList ? ' is-in' : ''}" role="option" data-symbol="${esc(c.symbol)}"
        data-name="${esc(name)}" aria-selected="false">
        <span class="w-result-name">${esc(name)}</span>
        <span class="w-result-meta">${esc(sym)} · ${market}${c.local ? ' · 사이트' : ''}</span>
        <button type="button" class="w-result-add" data-symbol="${esc(c.symbol)}" data-name="${esc(name)}"
          ${inList || extra ? 'disabled' : ''}>${inList ? '담김' : '+ 추가'}</button>
      </div>`;
  }

  function showResults(html, cls) {
    if (!els.wResults) return;
    els.wResults.innerHTML = html;
    els.wResults.hidden = false;
    els.wResults.className = 'w-results' + (cls ? ' ' + cls : '');
  }

  function hideResults() {
    if (!els.wResults) return;
    els.wResults.hidden = true;
    els.wResults.innerHTML = '';
    els.wResults.className = 'w-results';
  }

  function showLoginRow() {
    if (s.user) return;
    showResults(`<div class="w-results-msg">
        <span>구글 로그인하면 종목을 검색해 넣고 뺄 수 있고, 폰·PC에 같이 저장됩니다.</span>
        <button type="button" class="w-result-add" id="wResultsLogin">로그인</button>
      </div>`);
    const btn = $('wResultsLogin');
    if (btn) btn.addEventListener('click', signIn);
  }

  function showMessage(text) {
    showResults(`<div class="w-results-msg"><span>${esc(text)}</span></div>`);
  }

  function localCandidates(q) {
    const D = global.Data;
    if (!D || typeof D.search !== 'function') return [];
    try {
      return (D.search(q, 5) || []).map((r) => ({
        symbol: String(r.symbol || '').toUpperCase(),
        ticker: String(r.symbol || '').split('.')[0],
        name: r.name || r.symbol,
        market: r.market || (/\.(KS|KQ)$/.test(String(r.symbol).toUpperCase()) ? 'KR' : 'US'),
        local: true,
      })).filter((c) => c.symbol);
    } catch (e) {
      return [];
    }
  }

  async function runSearch(submit) {
    const q = String(els.wSearchInput ? els.wSearchInput.value : '').trim();
    s.query = q;
    if (!q) {
      hideResults();
      return;
    }
    if (!s.user) {
      showLoginRow();
      return;
    }
    const token = ++s.resultToken;

    const local = localCandidates(q);
    const merged = [];
    const seen = new Set();
    local.forEach((c) => { if (!seen.has(c.symbol)) { seen.add(c.symbol); merged.push(c); } });
    const current = new Set((global.Watchlist ? global.Watchlist.items : []).map((i) => String(i.symbol).toUpperCase()));
    merged.forEach((c) => { c.inList = current.has(c.symbol); });

    if (merged.length) {
      s.results = merged.slice();
      showResults(merged.map((c) => resultRow(c)).join('') +
        `<div class="w-results-msg"><span>서버에서 더 찾는 중…</span></div>`);
    } else if (submit) {
      showMessage('검색 중…');
    }

    s.searching = true;
    try {
      const data = await callApi('/api/watchlist-search?q=' + encodeURIComponent(q));
      if (token !== s.resultToken) return;            // 더 새로운 검색이 있으면 버린다
      const remote = (data && data.results) || [];
      const combined = [];
      const bySymbol = new Map();
      remote.forEach((c) => {
        c.local = false;
        combined.push(c);
        bySymbol.set(String(c.symbol).toUpperCase(), c);
      });
      merged.forEach((c) => {
        const key = String(c.symbol).toUpperCase();
        if (!bySymbol.has(key)) combined.push(c);
      });
      s.results = combined;
      if (!combined.length) {
        showMessage("'" + q + "'에 맞는 종목을 찾지 못했어요. 티커(예: NVDA, 005930)로 다시 검색해 보세요.");
        return;
      }
      showResults(combined.map((c) => resultRow(c)).join(''));
    } catch (err) {
      if (token !== s.resultToken) return;
      if (!merged.length) {
        showMessage((err && err.message) || '종목을 검색하지 못했습니다.');
      } else {
        showResults(merged.map((c) => resultRow(c)).join('') +
          `<div class="w-results-msg"><span>서버 검색은 실패했어요 — 사이트 목록 결과만 보여 줍니다.</span></div>`);
      }
    } finally {
      s.searching = false;
    }
  }

  /* ─────────────────────────── 넣기 / 빼기 ─────────────────────────── */
  async function addSymbol(symbol, name, quiet) {
    if (!s.user) {
      toast('구글 로그인하면 종목을 넣고 뺄 수 있어요', { action: '로그인', fn: signIn });
      return null;
    }
    if (s.busy) return null;
    s.busy = true;
    setSearchBusy(true);
    try {
      const data = await callApi('/api/watchlist/add', { method: 'POST', body: { symbol: symbol, name: name || undefined } });
      if (data && data.payload && global.Watchlist) global.Watchlist.applyRemote(data.payload);
      // 국내 필터를 보고 미국 종목을 담았다면 가려지므로 '전체'로 돌려 카드가 보이게 한다
      if (global.Watchlist && global.Watchlist.revealSymbol) global.Watchlist.revealSymbol(symbol);
      s.remote = true;
      s.lastFetch = Date.now();
      const label = (data && data.item && (data.item.nameKo || data.item.name)) || name || symbol;
      if (!quiet) {
        toast(data && data.already ? label + ' — 이미 관심종목에 있어요'
          : data && data.restored ? label + ' — 관심종목에 다시 넣었어요'
            : label + ' — 관심종목에 담았어요');
      }
      if (s.query) runSearch(false);
      return data;
    } catch (err) {
      toast((err && err.message) || '종목을 넣지 못했습니다.', { duration: 6000 });
      return null;
    } finally {
      s.busy = false;
      setSearchBusy(false);
    }
  }

  async function removeSymbol(symbol) {
    if (!s.user || s.busy) return null;
    s.busy = true;
    try {
      const data = await callApi('/api/watchlist/remove', { method: 'POST', body: { symbol: symbol } });
      if (data && data.payload && global.Watchlist) global.Watchlist.applyRemote(data.payload);
      s.remote = true;
      s.lastFetch = Date.now();
      if (s.query) runSearch(false);
      return data;
    } catch (err) {
      toast((err && err.message) || '종목을 빼지 못했습니다.', { duration: 6000 });
      return null;
    } finally {
      s.busy = false;
    }
  }

  function nameOf(symbol) {
    const items = (global.Watchlist && global.Watchlist.items) || [];
    const hit = items.find((i) => String(i.symbol).toUpperCase() === String(symbol).toUpperCase());
    return (hit && (hit.nameKo || hit.name)) || symbol;
  }

  /** 카드의 × — 두 번 눌러 확인(모바일 오터치 방지) → 서버에서 빼고 '되돌리기' 토스트 */
  async function onRemove(btn) {
    const symbol = btn.dataset.remove || '';
    if (!symbol) return;
    if (!s.user) {
      toast('관심종목에서 빼려면 구글 로그인이 필요합니다', { action: '로그인', fn: signIn });
      return;
    }
    const armed = btn.dataset.armed === '1';
    clearArmed();
    if (!armed) {
      btn.dataset.armed = '1';
      btn.textContent = '빼기?';
      s.armed = { button: btn, timer: setTimeout(() => disarm(btn), 4000) };
      btn.focus({ preventScroll: true });
      return;
    }
    const name = nameOf(symbol);
    btn.disabled = true;
    const data = await removeSymbol(symbol);
    if (data && data.removed) {
      toast(name + ' — 관심종목에서 뺐어요', {
        action: '되돌리기',
        fn: () => addSymbol(symbol, name, true),
        duration: 7000,
      });
    } else if (data) {
      toast(name + ' — 이미 목록에 없어요');
    }
  }

  function disarm(btn) {
    if (!btn) return;
    delete btn.dataset.armed;
    btn.textContent = '×';
  }

  function clearArmed() {
    if (s.armed) {
      clearTimeout(s.armed.timer);
      disarm(s.armed.button);
      s.armed = null;
    }
  }

  function setSearchBusy(on) {
    if (els.wSearchBtn) {
      els.wSearchBtn.disabled = !!on;
      els.wSearchBtn.textContent = on ? '저장 중…' : '검색';
    }
  }

  /* ─────────────────────────── 토스트 ─────────────────────────── */
  function toast(message, opts) {
    const o = opts || {};
    const box = toastEl();
    if (!box) return;
    clearTimeout(s.toastTimer);
    if (els.wToastMsg) els.wToastMsg.textContent = message;
    if (els.wToastAction) {
      els.wToastAction.hidden = !o.action;
      els.wToastAction.textContent = o.action || '';
    }
    s.undo = o.action ? { fn: o.fn } : null;
    box.hidden = false;
    box.classList.add('is-on');
    s.toastTimer = setTimeout(hideToast, o.duration || 4200);
  }

  function hideToast() {
    const box = toastEl();
    if (!box) return;
    box.hidden = true;
    box.classList.remove('is-on');
    s.undo = null;
  }

  /* ─────────────────────────── 작은 도우미 ─────────────────────────── */
  function esc(v) {
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function fmtTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '—';
    const p = (n) => String(n).padStart(2, '0');
    return p(d.getHours()) + ':' + p(d.getMinutes());
  }

  /* 결과 목록 클릭 (위임) */
  function bindResults() {
    const box = els.wResults;
    if (!box) return;
    box.addEventListener('click', (e) => {
      const btn = e.target.closest('.w-result-add');
      if (btn) {
        e.preventDefault();
        if (btn.disabled) return;
        addSymbol(btn.dataset.symbol, btn.dataset.name);
        return;
      }
      const row = e.target.closest('.w-result');
      if (row && !row.querySelector('.w-result-add[disabled]')) {
        addSymbol(row.dataset.symbol, row.dataset.name);
      }
    });
  }

  /* ─────────────────────────── 시작 ─────────────────────────── */
  function boot() {
    init();
    bindResults();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  global.WatchlistAdmin = {
    init: boot,
    fetchRemote,
    signIn,
    addSymbol,
    removeSymbol,
    search: (q) => { if (els.wSearchInput) els.wSearchInput.value = q; return runSearch(true); },
    get signedIn() { return Boolean(s.user); },
    get results() { return s.results.slice(); },
    __test: {
      setUser(u) { s.user = u; s.userInfo = u ? { email: u.email } : null; updateAccount(); },
      setEnabled(v) { s.enabled = !!v; updateAccount(); },
      toast,
    },
  };
})(window);
