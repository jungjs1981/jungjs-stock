/* ==========================================================================
   auto.js — 자동매매 관리 페이지
   · Firebase Authentication(Google) 로 로그인하고, 정해진 계정만 통과시킵니다.
   · 봇 상태/스위치는 오라클 제어 API(HTTPS)에서 받아옵니다. 로그인 전에는
     아무 요청도 보내지 않고, 화면에는 로그인 버튼만 보입니다.
   ========================================================================== */
import { initializeApp } from 'https://www.gstatic.com/firebasejs/11.6.0/firebase-app.js';
import {
  getAuth, GoogleAuthProvider, onAuthStateChanged, signInWithPopup, signOut,
  setPersistence, browserLocalPersistence,
} from 'https://www.gstatic.com/firebasejs/11.6.0/firebase-auth.js';

const CFG = window.APP_CONFIG || {};
const FB = CFG.firebaseAuth || {};
const ALLOWED_EMAIL = (CFG.ownerEmail || 'jungjs1981@gmail.com').toLowerCase();
const API_BASE = String(CFG.controlApiBase || '').replace(/\/+$/, '');
const REFRESH_MS = 10000;

const $ = (id) => document.getElementById(id);
const els = {
  loading: $('loadingCard'), gate: $('gateCard'), denied: $('deniedCard'), board: $('board'),
  gateMsg: $('gateMsg'), deniedEmail: $('deniedEmail'), signInBtn: $('signInBtn'),
  switchAccountBtn: $('switchAccountBtn'), signOutBtn: $('signOutBtn'), whoami: $('whoami'),
  botGrid: $('botGrid'), botCount: $('botCount'), summaryLine: $('summaryLine'),
  boardMsg: $('boardMsg'), refreshBtn: $('refreshBtn'), stopAllBtn: $('stopAllBtn'),
  apiHost: $('apiHost'), themeBtn: $('themeBtn'), toast: $('toast'),
  dialog: $('confirmDialog'), dialogTitle: $('confirmTitle'), dialogBody: $('confirmBody'),
  confirmOk: $('confirmOk'),
};

let auth = null;
let authReady = false;
let timer = null;
let busy = false;
let bots = [];
let lastFetch = 0;

/* ── 작은 도우미 ─────────────────────────────────────────────── */
function show(section) {
  for (const key of ['loading', 'gate', 'denied', 'board']) {
    const node = els[key];
    if (node) node.hidden = section !== key;
  }
}

let toastTimer = null;
function toast(message) {
  if (!els.toast) return;
  els.toast.textContent = message;
  els.toast.classList.add('is-on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => els.toast.classList.remove('is-on'), 2600);
}

function fmtTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function askConfirm(title, body, okLabel) {
  if (!els.dialog) return Promise.resolve(window.confirm(`${title}\n\n${body}`));
  els.dialogTitle.textContent = title;
  els.dialogBody.textContent = body;
  els.confirmOk.textContent = okLabel || '실행';
  els.dialog.showModal();
  return new Promise((resolve) => {
    const done = () => {
      els.dialog.removeEventListener('close', done);
      resolve(els.dialog.returnValue === 'ok');
    };
    els.dialog.addEventListener('close', done);
  });
}

/* ── 테마 ───────────────────────────────────────────────────── */
function initTheme() {
  const apply = (t) => {
    document.documentElement.setAttribute('data-theme', t);
    const meta = document.getElementById('metaTheme');
    if (meta) meta.setAttribute('content', t === 'dark' ? '#0b0e14' : '#f4f6fb');
  };
  let theme = 'dark';
  try { theme = localStorage.getItem('sajong.theme') || 'dark'; } catch (e) {}
  apply(theme);
  if (els.themeBtn) {
    els.themeBtn.addEventListener('click', () => {
      theme = theme === 'dark' ? 'light' : 'dark';
      apply(theme);
      try { localStorage.setItem('sajong.theme', theme); } catch (e) {}
    });
  }
}

/* ── 로그인 ─────────────────────────────────────────────────── */
function firebaseReady() {
  return Boolean(FB.apiKey && FB.authDomain && FB.projectId);
}

function initAuth() {
  if (!firebaseReady()) {
    show('gate');
    if (els.gateMsg) {
      els.gateMsg.hidden = false;
      els.gateMsg.textContent = '로그인 설정(Firebase Authentication)이 아직 준비되지 않았습니다.';
    }
    if (els.signInBtn) els.signInBtn.disabled = true;
    return;
  }
  const app = initializeApp({
    apiKey: FB.apiKey,
    authDomain: FB.authDomain,
    projectId: FB.projectId,
    appId: FB.appId || undefined,
  });
  auth = getAuth(app);
  setPersistence(auth, browserLocalPersistence).catch(() => {});
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: 'select_account' });

  els.signInBtn.addEventListener('click', async () => {
    if (!auth) return;
    els.signInBtn.disabled = true;
    try {
      await signInWithPopup(auth, provider);
    } catch (err) {
      const code = (err && err.code) || '';
      let msg = '로그인에 실패했습니다.';
      if (code === 'auth/popup-blocked') msg = '팝업이 차단되었습니다. 브라우저에서 팝업을 허용한 뒤 다시 시도해 주세요.';
      else if (code === 'auth/popup-closed-by-user' || code === 'auth/cancelled-popup-request') msg = '로그인이 취소되었습니다.';
      else if (code === 'auth/operation-not-allowed') msg = 'Google 로그인이 Firebase 콘솔에서 아직 사용 설정되지 않았습니다.';
      else if (code === 'auth/unauthorized-domain') msg = '이 도메인이 Firebase 인증 허용 도메인에 없습니다.';
      if (els.gateMsg) { els.gateMsg.hidden = false; els.gateMsg.textContent = msg; }
    } finally {
      els.signInBtn.disabled = false;
    }
  });

  els.signOutBtn.addEventListener('click', () => signOut(auth).catch(() => {}));
  els.switchAccountBtn.addEventListener('click', async () => {
    try { await signOut(auth); } catch (e) {}
  });

  onAuthStateChanged(auth, (user) => {
    authReady = true;
    if (user && user.email && user.email.toLowerCase() === ALLOWED_EMAIL) {
      els.whoami.hidden = false;
      els.whoami.textContent = user.email;
      els.signOutBtn.hidden = false;
      els.deniedEmail.textContent = '';
      show('board');
      startPolling();
    } else if (user) {
      els.whoami.hidden = true;
      els.signOutBtn.hidden = false;
      els.deniedEmail.textContent = user.email || '알 수 없는 계정';
      stopPolling();
      show('denied');
    } else {
      els.whoami.hidden = true;
      els.signOutBtn.hidden = true;
      stopPolling();
      bots = [];
      els.botGrid.replaceChildren();
      show('gate');
    }
  });
}

/* ── API ────────────────────────────────────────────────────── */
class ApiError extends Error {
  constructor(status, code, message) {
    super(message || '요청 실패');
    this.status = status;
    this.code = code;
  }
}

async function apiFetch(path, { method = 'GET', body = null, retry = true } = {}) {
  if (!auth || !auth.currentUser) throw new ApiError(401, 'no_user', '로그인이 필요합니다.');
  if (!API_BASE) throw new ApiError(0, 'no_api', '제어 서버 주소가 설정되지 않았습니다.');
  let token = await auth.currentUser.getIdToken();
  const doFetch = (t) => {
    const ctrl = new AbortController();
    const keep = setTimeout(() => ctrl.abort(), 25000);
    return fetch(API_BASE + path, {
      method,
      headers: {
        Authorization: 'Bearer ' + t,
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      cache: 'no-store',
      signal: ctrl.signal,
    }).finally(() => clearTimeout(keep));
  };

  let res = await doFetch(token);
  if (res.status === 401 && retry) {
    token = await auth.currentUser.getIdToken(true);
    res = await doFetch(token);
  }
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  if (!res.ok) {
    throw new ApiError(res.status, (data && data.code) || 'http_' + res.status,
      (data && data.message) || `서버 응답 ${res.status}`);
  }
  return data;
}

function setBanner(message) {
  if (!els.boardMsg) return;
  if (!message) {
    els.boardMsg.hidden = true;
    els.boardMsg.textContent = '';
    return;
  }
  els.boardMsg.hidden = false;
  els.boardMsg.textContent = message;
}

async function loadBots({ silent = false } = {}) {
  if (!authReady || !auth || !auth.currentUser) return;
  if (busy) return;
  try {
    const data = await apiFetch('/api/bots');
    bots = data.bots || [];
    lastFetch = Date.now();
    render(data);
    setBanner('');
  } catch (err) {
    const message = err instanceof ApiError && err.status === 0
      ? '제어 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.'
      : (err && err.message) || '상태를 불러오지 못했습니다.';
    setBanner(message);
    if (!silent) toast(message);
  }
}

function startPolling() {
  stopPolling();
  loadBots();
  timer = setInterval(() => {
    if (document.hidden) return;
    loadBots({ silent: true });
  }, REFRESH_MS);
}

function stopPolling() {
  if (timer) clearInterval(timer);
  timer = null;
}

/* ── 화면 그리기 ─────────────────────────────────────────────── */
const STATE_LABEL = { running: '실행 중', scheduled: '타이머 대기', stopped: '중지' };

function render(data) {
  const list = data.bots || [];
  els.botCount.textContent = String(list.length);
  const running = list.filter((b) => b.enabled).length;
  els.summaryLine.textContent = `실행 ${running} / 전체 ${list.length} · 마지막 확인 ${fmtTime(data.now) || '—'}` +
    (data.market_window ? ' · 장중' : ' · 장외');
  if (els.apiHost) els.apiHost.textContent = API_BASE.replace(/^https?:\/\//, '') || '—';

  const grid = document.createDocumentFragment();
  for (const bot of list) {
    grid.appendChild(renderCard(bot));
  }
  els.botGrid.replaceChildren(grid);
}

function renderCard(bot) {
  const card = document.createElement('article');
  card.className = 'bot-card' + (bot.enabled ? ' is-on' : '') + (bot.state === 'scheduled' ? ' is-armed' : '');
  card.dataset.id = bot.id;

  const head = document.createElement('header');
  head.className = 'bot-head';

  const title = document.createElement('div');
  title.className = 'bot-title';
  const h2 = document.createElement('h2');
  h2.textContent = bot.name;
  const unit = document.createElement('span');
  unit.className = 'bot-unit mono';
  unit.textContent = bot.unit_label || bot.service;
  title.append(h2, unit);

  const state = document.createElement('span');
  state.className = 'state-pill is-' + bot.state;
  state.textContent = STATE_LABEL[bot.state] || bot.state;

  head.append(title, state);

  const toggleWrap = document.createElement('div');
  toggleWrap.className = 'bot-toggle';
  const label = document.createElement('span');
  label.className = 'toggle-label';
  label.textContent = bot.enabled ? 'ON' : 'OFF';
  const sw = document.createElement('button');
  sw.type = 'button';
  sw.className = 'switch';
  sw.setAttribute('role', 'switch');
  sw.setAttribute('aria-checked', String(bot.enabled));
  sw.setAttribute('aria-label', `${bot.name} ${bot.enabled ? '끄기' : '켜기'}`);
  sw.dataset.id = bot.id;
  sw.disabled = busy;
  sw.addEventListener('click', () => onToggle(bot));
  toggleWrap.append(label, sw);

  const meta = document.createElement('dl');
  meta.className = 'bot-meta';
  const rows = [
    ['운영', bot.window || '—'],
    ['상태', bot.service_active
      ? `서비스 실행 중${bot.active_since ? ' · ' + bot.active_since : ''}`
      : bot.timer_enabled ? '타이머 등록됨 (장 시작 시 실행)' : '서비스 정지'],
  ];
  for (const [k, v] of rows) {
    const dt = document.createElement('dt');
    dt.textContent = k;
    const dd = document.createElement('dd');
    dd.textContent = v;
    meta.append(dt, dd);
  }

  const rules = document.createElement('ul');
  rules.className = 'bot-rules';
  for (const rule of bot.rules || []) {
    const li = document.createElement('li');
    li.textContent = rule;
    rules.appendChild(li);
  }

  card.append(head, toggleWrap, meta, rules);
  return card;
}

/* ── 제어 ───────────────────────────────────────────────────── */
async function onToggle(bot) {
  if (busy) return;
  const turningOn = !bot.enabled;
  if (turningOn && bot.confirm_on) {
    const extra = bot.has_timer
      ? (bot.state === 'running' ? '' : ' 장중이면 지금 바로 실행됩니다.')
      : ' 켜면 봇 규칙에 따라 실제 주문이 나갈 수 있습니다.';
    const ok = await askConfirm(
      `${bot.name} 봇을 켤까요?`,
      `${bot.name}(${bot.unit_label})을 시작합니다.${extra}`,
      '켜기',
    );
    if (!ok) return;
  }
  await applyToggle(bot.id, turningOn, bot.name);
}

async function applyToggle(id, enabled, name) {
  busy = true;
  document.querySelectorAll('.switch').forEach((s) => { s.disabled = true; });
  try {
    const res = await apiFetch(`/api/bots/${encodeURIComponent(id)}/toggle`, {
      method: 'POST',
      body: { enabled },
    });
    if (res && res.bot) {
      bots = bots.map((b) => (b.id === res.bot.id ? res.bot : b));
      // 상태를 서버 기준으로 다시 그린다
      render({ bots, now: new Date().toISOString(), market_window: false });
    }
    toast(`${name} 봇을 ${enabled ? '켰습니다' : '껐습니다'}`);
    loadBots({ silent: true });
  } catch (err) {
    toast((err && err.message) || '제어에 실패했습니다.');
    loadBots({ silent: true });
  } finally {
    busy = false;
    document.querySelectorAll('.switch').forEach((s) => { s.disabled = false; });
  }
}

async function onStopAll() {
  if (busy) return;
  const ok = await askConfirm('전체 일괄 중지', '봇 7개를 모두 정지합니다. 진행할까요?', '전체 중지');
  if (!ok) return;
  busy = true;
  document.querySelectorAll('.switch').forEach((s) => { s.disabled = true; });
  els.stopAllBtn.disabled = true;
  try {
    const res = await apiFetch('/api/bots/stop-all', { method: 'POST', body: {} });
    toast(res && res.ok ? '전체 봇을 중지했습니다.' : '일부 봇을 중지하지 못했습니다.');
    await loadBots({ silent: true });
  } catch (err) {
    toast((err && err.message) || '전체 중지에 실패했습니다.');
  } finally {
    busy = false;
    els.stopAllBtn.disabled = false;
    document.querySelectorAll('.switch').forEach((s) => { s.disabled = false; });
  }
}

/* ── 시작 ───────────────────────────────────────────────────── */
function boot() {
  initTheme();
  show('loading');
  if (els.refreshBtn) els.refreshBtn.addEventListener('click', () => loadBots());
  if (els.stopAllBtn) els.stopAllBtn.addEventListener('click', onStopAll);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && auth && auth.currentUser) loadBots({ silent: true });
  });
  window.addEventListener('keydown', (e) => {
    const t = e.target;
    const typing = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);
    if (!typing && (e.key === 'r' || e.key === 'R')) loadBots();
    if (!typing && (e.key === 't' || e.key === 'T')) els.themeBtn && els.themeBtn.click();
  });
  initAuth();
  // Firebase 응답이 아주 늦거나 실패하면 로그인 화면으로 되돌린다
  setTimeout(() => {
    if (!authReady && els.loading && !els.loading.hidden) show('gate');
  }, 4000);
}

boot();
