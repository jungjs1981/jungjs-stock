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
  stoppedWrap: $('stoppedWrap'), stoppedGrid: $('stoppedGrid'), stoppedCount: $('stoppedCount'),
  boardMsg: $('boardMsg'), refreshBtn: $('refreshBtn'), stopAllBtn: $('stopAllBtn'),
  apiHost: $('apiHost'), themeBtn: $('themeBtn'), toast: $('toast'),
  dialog: $('confirmDialog'), dialogTitle: $('confirmTitle'), dialogBody: $('confirmBody'),
  confirmOk: $('confirmOk'),
  // 탭 · 한투 종목 · 토스 종목
  tabBots: $('tabBots'), tabKis: $('tabKis'), tabToss: $('tabToss'), tabBotCount: $('tabBotCount'),
  tabKisCount: $('tabKisCount'), tabTossCount: $('tabTossCount'),
  botsPanel: $('botsPanel'), kisPanel: $('kisPanel'), tossPanel: $('tossPanel'),
  kisGrid: $('kisGrid'), kisSummary: $('kisSummary'), kisCount: $('kisCount'),
  kisMsg: $('kisMsg'), kisRefreshBtn: $('kisRefreshBtn'),
  tossGrid: $('tossGrid'), tossSummary: $('tossSummary'), tossCount: $('tossCount'),
  tossMsg: $('tossMsg'), tossRefreshBtn: $('tossRefreshBtn'),
  // ⚛️ 양자주 저점 반등 매수
  dipSection: $('dipSection'), dipGrid: $('dipGrid'), dipSummary: $('dipSummary'),
  dipMsg: $('dipMsg'), dipRefreshBtn: $('dipRefreshBtn'),
  // ⚙️ 전체 봇 세부 수치 설정
  configFold: $('configFold'), configList: $('configList'), configMsg: $('configMsg'),
  configCount: $('configCount'),
};

let auth = null;
let authReady = false;
let timer = null;
let busy = false;
let bots = [];
let lastFetch = 0;
let lastData = null;            // 마지막 /api/bots 응답 — 스위치 조작 뒤 다시 그릴 때 쓴다
const openBots = new Set();     // 펼쳐 둔 봇 카드(10초 갱신에도 접히지 않게)
const openToss = new Set();     // 펼쳐 둔 토스 종목 상세
let activeTab = 'bots';
let tossPositions = [];
let tossBusy = false;
let lastDataToss = null;     // 마지막 /api/toss/positions 응답 — 규칙 저장 뒤 다시 그릴 때
// 한투 종목(/api/kis-holdings) — 보유 종목별 손절·보유 기간 배지와 '규칙 수정'
let kisHoldings = [];      // 서버 holdings[] (rules 포함)
let kisRuleBots = {};      // 봇별 기본값·상태
let kisLimits = { stop_pct_min: 1, stop_pct_max: 50, hold_days_min: 1, hold_days_max: 120 };
let kisBusy = false;
let kisError = '';
let kisEditing = '';       // 지금 펴 둔 편집 카드 키(bot|symbol) — 10초 갱신에도 입력을 지우지 않는다
let kisSaving = '';
// 6개 봇의 전략 수치(/api/bot-configs) — ⚙️ 전체 봇 세부 수치 설정
let cfgBots = null;        // null = 아직 못 받음 · []=받았지만 없음
let cfgSig = '';
let cfgError = '';
const cfgOpen = new Set(); // 펼쳐 둔 봇 설정(10초 갱신에도 접히지 않게)
let cfgFolded = true;      // 설정 묶음 자체를 펼쳤는지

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

/* ── 숫자 표기 ──────────────────────────────────────────────── */
function fmtMoney(value, currency) {
  if (value === null || value === undefined || value === '') return '—';
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (currency === 'KRW') return '₩' + Math.round(n).toLocaleString('ko-KR');
  return '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtPrice(value, currency) {
  if (value === null || value === undefined || value === '') return '—';
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (currency === 'KRW') return '₩' + Math.round(n).toLocaleString('ko-KR');
  const fourDecimals = Math.abs(n - Math.round(n * 100) / 100) > 1e-9;
  const digits = fourDecimals ? 4 : 2;
  return '$' + n.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function fmtQty(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return value === null || value === undefined ? '—' : String(value);
  return n.toLocaleString('en-US', { maximumFractionDigits: 6 });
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
      selectTab(activeTab);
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
      tossPositions = [];
      cfgBots = null;
      cfgSig = '';
      els.botGrid.replaceChildren();
      if (els.configList) els.configList.replaceChildren();
      if (els.tossGrid) els.tossGrid.replaceChildren();
      if (els.tossCount) els.tossCount.textContent = '0';
      if (els.tabTossCount) els.tabTossCount.textContent = '—';
      kisHoldings = [];
      kisRuleBots = {};
      kisEditing = '';
      tossRuleEditing = '';
      tossRuleSaving = '';
      if (els.kisGrid) els.kisGrid.replaceChildren();
      if (els.kisCount) els.kisCount.textContent = '0';
      if (els.tabKisCount) els.tabKisCount.textContent = '—';
      if (els.kisSummary) els.kisSummary.textContent = '—';
      setKisMsg('');
      if (els.tossSummary) els.tossSummary.textContent = '—';
      setTossMsg('');
      dipItems = [];
      dipMeta = null;
      dipSaving = '';
      dipDirty.clear();
      if (els.dipGrid) els.dipGrid.replaceChildren();
      if (els.dipSummary) els.dipSummary.textContent = '—';
      setDipMsg('');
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

function setTossMsg(message) {
  if (!els.tossMsg) return;
  if (!message) {
    els.tossMsg.hidden = true;
    els.tossMsg.textContent = '';
    return;
  }
  els.tossMsg.hidden = false;
  els.tossMsg.textContent = message;
}

/* ── 탭 (봇 제어 / 한투 종목 / 토스 종목) ──────────────────────── */
function selectTab(name) {
  activeTab = name === 'toss' ? 'toss' : (name === 'kis' ? 'kis' : 'bots');
  const isToss = activeTab === 'toss';
  const isKis = activeTab === 'kis';
  if (els.tabBots) {
    els.tabBots.classList.toggle('is-active', activeTab === 'bots');
    els.tabBots.setAttribute('aria-selected', String(activeTab === 'bots'));
  }
  if (els.tabKis) {
    els.tabKis.classList.toggle('is-active', isKis);
    els.tabKis.setAttribute('aria-selected', String(isKis));
  }
  if (els.tabToss) {
    els.tabToss.classList.toggle('is-active', isToss);
    els.tabToss.setAttribute('aria-selected', String(isToss));
  }
  if (els.botsPanel) els.botsPanel.hidden = activeTab !== 'bots';
  if (els.kisPanel) els.kisPanel.hidden = !isKis;
  if (els.tossPanel) els.tossPanel.hidden = !isToss;
  if (isToss) {
    loadToss();
    loadDip();
  }
  if (isKis) loadKis();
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

async function loadToss({ silent = false } = {}) {
  if (!authReady || !auth || !auth.currentUser) return;
  if (tossBusy) return;
  tossBusy = true;
  try {
    const data = await apiFetch('/api/toss/positions');
    tossPositions = data.positions || [];
    if (data.rule_limits) kisLimits = Object.assign({}, kisLimits, data.rule_limits);
    renderToss(data);
    setTossMsg(data.rule_error || '');
  } catch (err) {
    const message = err instanceof ApiError && err.status === 0
      ? '제어 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.'
      : (err && err.message) || '토스 종목을 불러오지 못했습니다.';
    setTossMsg(message);
    if (!silent) toast(message);
  } finally {
    tossBusy = false;
  }
}

/* ── 한투 종목 (/api/kis-holdings) — 보유 종목별 손절·보유 기간 ──────
   서버가 book.json 의 positions[심볼]["swing"] 을 읽어, 지금 그 종목에 적용 중인
   손절선·보유 기간(유형 기본값 + 개별 덮어쓰기)을 rules 로 내려 준다.
   여기서 '규칙 수정' → POST /api/position-override 로 그 종목만 바꾼다.
   · 손절은 음수 퍼센트(-15)로 보이지만, 안드로이드 숫자 키패드에 − 키가 없어서
     ± 버튼과 '양수로 넣어도 −로 저장' 규칙을 둔다.
   · 입력 중인 카드가 있으면 10초 갱신이 그 카드를 다시 그리지 않는다.
*/
function kisKey(h) {
  return `${(h && h.bot) || ''}|${(h && h.symbol) || ''}`;
}

function setKisMsg(message) {
  if (!els.kisMsg) return;
  if (!message) {
    els.kisMsg.hidden = true;
    els.kisMsg.textContent = '';
    return;
  }
  els.kisMsg.hidden = false;
  els.kisMsg.textContent = message;
}

async function loadKis({ silent = false } = {}) {
  if (!authReady || !auth || !auth.currentUser) return;
  if (kisBusy) return;
  kisBusy = true;
  try {
    const data = await apiFetch('/api/kis-holdings');
    kisHoldings = Array.isArray(data.holdings) ? data.holdings : [];
    kisRuleBots = data.rule_bots || {};
    if (data.rule_limits) kisLimits = Object.assign({}, kisLimits, data.rule_limits);
    kisError = data.rule_error || '';
    if (!kisEditing) renderKis();
    else updateKisCounts();
    setKisMsg(kisError);
  } catch (err) {
    const message = err instanceof ApiError && err.status === 0
      ? '제어 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.'
      : (err && err.message) || '한투 종목을 불러오지 못했습니다.';
    kisError = message;
    setKisMsg(message);
    if (!kisEditing) renderKis();
    if (!silent) toast(message);
  } finally {
    kisBusy = false;
  }
}

function updateKisCounts() {
  const list = kisHoldings || [];
  if (els.kisCount) els.kisCount.textContent = String(list.length);
  if (els.tabKisCount) els.tabKisCount.textContent = String(list.length);
  if (els.kisSummary) {
    const kr = list.filter((h) => h.market === 'KR').length;
    const over = list.filter((h) => h.rules && h.rules.is_overridden).length;
    els.kisSummary.textContent = `보유 ${list.length}종목 · 국내 ${kr} · 미국 ${list.length - kr}` +
      (over ? ` · 개별 설정 ${over}종목` : '');
  }
}

function renderKis() {
  updateKisCounts();
  if (!els.kisGrid) return;
  const list = kisHoldings || [];
  if (!list.length) {
    const empty = document.createElement('p');
    empty.className = 'muted kis-empty';
    empty.textContent = kisError || '한투 봇이 들고 있는 종목이 없습니다.';
    els.kisGrid.replaceChildren(empty);
    return;
  }
  const frag = document.createDocumentFragment();
  for (const h of list) frag.appendChild(renderKisCard(h));
  els.kisGrid.replaceChildren(frag);
}

function renderKisCard(h) {
  const market = h.market === 'KR' ? 'KR' : 'US';
  const cur = h.currency || (market === 'KR' ? 'KRW' : 'USD');
  const rule = h.rules || null;
  const key = kisKey(h);
  const editing = kisEditing === key;
  const card = document.createElement('article');
  card.className = 'kis-card' + (rule && rule.is_overridden ? ' is-individual' : '') +
    (editing ? ' is-editing' : '');
  card.dataset.key = key;

  /* 머리 — 이름·티커·수량 / 현재가·평단·수익률 */
  const head = document.createElement('header');
  head.className = 'kis-head';
  const title = document.createElement('div');
  title.className = 'kis-title';
  const h2 = document.createElement('h2');
  h2.textContent = h.name && h.name !== h.symbol ? h.name : h.symbol;
  const sub = document.createElement('span');
  sub.className = 'kis-sub mono';
  sub.textContent = [
    h.name !== h.symbol ? h.symbol : null,
    market === 'KR' ? '국내' : '미국',
    `${fmtQty(h.qty)}주`,
  ].filter(Boolean).join(' · ');
  title.append(h2, sub);

  const priceBox = document.createElement('div');
  priceBox.className = 'kis-price';
  const price = document.createElement('strong');
  price.className = 'mono';
  price.textContent = fmtPrice(h.last_price, cur);
  const caps = document.createElement('span');
  const entry = h.entry_price !== null && h.entry_price !== undefined
    ? `평단 ${fmtPrice(h.entry_price, cur)}` : '평단 —';
  caps.textContent = entry;
  priceBox.append(price, caps);
  if (h.return_pct !== null && h.return_pct !== undefined) {
    const ret = document.createElement('span');
    const n = Number(h.return_pct);
    ret.className = 'kis-ret ' + (n >= 0 ? 'is-profit' : 'is-loss');
    ret.textContent = `${n >= 0 ? '+' : ''}${Number.isFinite(n) ? n.toFixed(2) : h.return_pct}%`;
    priceBox.appendChild(ret);
  }
  head.append(title, priceBox);

  /* 지금 적용 중인 규칙 배지 + 규칙 수정 버튼 */
  const tags = document.createElement('div');
  tags.className = 'kis-tags';
  if (rule) {
    const typeTag = document.createElement('span');
    typeTag.className = 'kis-tag is-type';
    typeTag.textContent = rule.swing_label || '기본';
    tags.appendChild(typeTag);

    const stopTag = document.createElement('span');
    stopTag.className = 'kis-tag is-stop' + (rule.is_overridden ? ' is-own' : '');
    stopTag.textContent = `손절 ${rule.stop_label}`;
    if (rule.stop_price) {
      const p = document.createElement('small');
      p.className = 'mono';
      p.textContent = fmtPrice(rule.stop_price, cur);
      stopTag.append(' ', p);
    }
    tags.appendChild(stopTag);

    const holdTag = document.createElement('span');
    holdTag.className = 'kis-tag is-hold' + (rule.is_overridden ? ' is-own' : '');
    holdTag.textContent = `보유 ${rule.hold_label}`;
    tags.appendChild(holdTag);

    // 1차(절반) 익절 뒤 남은 절반의 2차 기준 — 봇이 적어 둔 ATR 폭(없으면 설정 범위)
    if (rule.partial_done && rule.stage_label) {
      const stageTag = document.createElement('span');
      stageTag.className = 'kis-tag is-stage';
      stageTag.textContent = rule.stage_label;
      if (rule.stage_floor_price) {
        const line = document.createElement('small');
        line.className = 'mono';
        line.textContent = fmtPrice(rule.stage_floor_price, cur);
        stageTag.append(' ', line);
      }
      tags.appendChild(stageTag);
    }

    if (rule.is_overridden) {
      const ind = document.createElement('span');
      ind.className = 'kis-tag is-ind';
      ind.textContent = '개별 설정';
      tags.appendChild(ind);
    }
  } else {
    const none = document.createElement('span');
    none.className = 'kis-tag';
    none.textContent = '규칙 정보 없음';
    tags.appendChild(none);
  }

  const editBtn = document.createElement('button');
  editBtn.type = 'button';
  editBtn.className = 'kis-edit';
  editBtn.textContent = editing ? '닫기' : '규칙 수정';
  editBtn.setAttribute('aria-expanded', String(editing));
  editBtn.addEventListener('click', () => {
    if (kisEditing === key) {
      kisEditing = '';
      renderKis();
      return;
    }
    kisEditing = key;
    renderKis();
    const next = els.kisGrid && els.kisGrid.querySelector(`.kis-card[data-key="${key}"] .kis-stop`);
    if (next) {
      next.focus();
      next.select && next.select();
    }
  });
  tags.appendChild(editBtn);

  /* 편집 칸 — 손절(%) · 보유 기간(거래일) */
  const editor = document.createElement('div');
  editor.className = 'kis-editor';
  editor.hidden = !editing;
  if (rule) {
    const lead = document.createElement('p');
    lead.className = 'kis-lead';
    lead.textContent = `지금 ${rule.swing_label} ${rule.stop_label} · ${rule.hold_label}`
      + ` (봇 기본 ${rule.default_label})`;
    editor.appendChild(lead);

    // 개장 유예 · 분할 트레일링 상태 (2026-12-11 추가)
    const extra = document.createElement('p');
    extra.className = 'kis-lead';
    extra.textContent = [
      rule.open_grace_label,
      rule.partial_done
        ? (rule.stage_label || rule.second_range_label)
        : (rule.second_note || rule.second_range_label),
    ].filter(Boolean).join(' · ');
    if (extra.textContent) editor.appendChild(extra);

    // 손절 (%)
    const stopRow = document.createElement('div');
    stopRow.className = 'kis-field';
    const stopLabel = document.createElement('label');
    stopLabel.className = 'kis-label';
    stopLabel.textContent = '손절 (%)';
    const stopRange = document.createElement('small');
    stopRange.textContent = `−${Number(kisLimits.stop_pct_max)}% ~ −${Number(kisLimits.stop_pct_min)}%`;
    stopLabel.appendChild(stopRange);
    const stopBox = document.createElement('div');
    stopBox.className = 'kis-input';
    const sign = document.createElement('button');
    sign.type = 'button';
    sign.className = 'kis-sign';
    sign.textContent = '±';
    sign.title = '부호 바꾸기 — 양수로 넣어도 저장할 때 −로 맞춰 줍니다';
    sign.setAttribute('aria-label', '손절 부호 바꾸기');
    const stopInput = document.createElement('input');
    stopInput.className = 'kis-stop';
    stopInput.type = 'text';
    stopInput.inputMode = 'decimal';
    stopInput.autocomplete = 'off';
    stopInput.value = rule.stop_text || '';
    stopInput.setAttribute('aria-label', '손절 퍼센트');
    const stopUnit = document.createElement('span');
    stopUnit.className = 'kis-unit';
    stopUnit.textContent = '%';
    // mousedown 기본동작을 막아 입력칸의 focus 를 유지한다 — blur 의 '양수→−' 보정과
    // ± 클릭이 겹쳐 두 번 뒤집히는 일을 막는다.
    sign.addEventListener('mousedown', (e) => e.preventDefault());
    sign.addEventListener('click', () => {
      const raw = cfgSignText(stopInput.value).trim();
      const num = Number(raw);
      if (!raw || !Number.isFinite(num) || num === 0) {
        stopInput.value = '-' + Number(kisLimits.stop_pct_min || 5);
      } else {
        stopInput.value = cfgNum(-num);
      }
      stopInput.focus();
    });
    stopInput.addEventListener('blur', () => {
      const raw = cfgSignText(stopInput.value).trim();
      const num = Number(raw);
      if (raw && Number.isFinite(num) && num > 0) stopInput.value = '-' + num;
    });
    stopBox.append(sign, stopInput, stopUnit);
    stopRow.append(stopLabel, stopBox);
    editor.appendChild(stopRow);

    // 보유 기간 (거래일)
    const holdRow = document.createElement('div');
    holdRow.className = 'kis-field';
    const holdLabel = document.createElement('label');
    holdLabel.className = 'kis-label';
    holdLabel.textContent = '보유 기간 (거래일)';
    const holdRange = document.createElement('small');
    holdRange.textContent = `${Number(kisLimits.hold_days_min)} ~ ${Number(kisLimits.hold_days_max)}거래일`;
    holdLabel.appendChild(holdRange);
    const holdBox = document.createElement('div');
    holdBox.className = 'kis-input';
    const holdInput = document.createElement('input');
    holdInput.className = 'kis-hold';
    holdInput.type = 'number';
    holdInput.inputMode = 'numeric';
    holdInput.min = String(kisLimits.hold_days_min);
    holdInput.max = String(kisLimits.hold_days_max);
    holdInput.step = '1';
    holdInput.autocomplete = 'off';
    holdInput.value = rule.hold_kind === 'hours' ? '' : String(rule.hold_text || '');
    if (rule.hold_kind === 'hours') holdInput.placeholder = '거래일';
    holdInput.setAttribute('aria-label', '보유 기간 거래일');
    const holdUnit = document.createElement('span');
    holdUnit.className = 'kis-unit';
    holdUnit.textContent = '일';
    holdBox.append(holdInput, holdUnit);
    holdRow.append(holdLabel, holdBox);
    editor.appendChild(holdRow);

    const hint = document.createElement('p');
    hint.className = 'kis-hint';
    hint.textContent = '손절은 양수로 넣어도 −로 저장됩니다(15 = -15%). 보유 기간은 거래일(주말·휴장일 제외)입니다.'
      + (rule.hold_kind === 'hours' ? ' 지금은 시간 기준으로 잡혀 있어, 저장하면 거래일 기준으로 바뀝니다.' : '');
    editor.appendChild(hint);

    const actions = document.createElement('div');
    actions.className = 'kis-actions';
    const saveBtn = document.createElement('button');
    saveBtn.type = 'button';
    saveBtn.className = 'kis-save';
    saveBtn.textContent = '저장';
    saveBtn.addEventListener('click', () => saveKisRule(h, editor, saveBtn));
    const resetBtn = document.createElement('button');
    resetBtn.type = 'button';
    resetBtn.className = 'kis-reset';
    resetBtn.textContent = '기본값 복귀';
    resetBtn.addEventListener('click', () => resetKisRule(h, resetBtn));
    const cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'kis-cancel';
    cancelBtn.textContent = '닫기';
    cancelBtn.addEventListener('click', () => {
      kisEditing = '';
      renderKis();
    });
    actions.append(saveBtn, resetBtn, cancelBtn);
    editor.appendChild(actions);
  }

  card.append(head, tags);

  // 카드마다 한 줄 설명 — 손절 %·보유 기간·2차 ATR 이 무슨 뜻인지 (2026-12-11)
  if (rule) {
    const cardNote = document.createElement('p');
    cardNote.className = 'kis-hint kis-card-note';
    cardNote.textContent = '손절 % = 평단에서 그만큼 떨어지면 시장가 매도 · '
      + (rule.hold_kind === 'hours'
        ? `보유 ${rule.hold_label}이 지나면 청산`
        : `보유 ${rule.hold_label}이 지나면 다음 장 시작에 청산`)
      + ' · 1차 절반 익절 뒤 남은 절반은 2차 ATR 트레일링';
    card.appendChild(cardNote);
  }

  card.append(editor);
  return card;
}

async function saveKisRule(h, editor, saveBtn) {
  if (!h || saveBtn.disabled || kisSaving) return;
  const rule = h.rules || {};
  const stopInput = editor.querySelector('.kis-stop');
  const holdInput = editor.querySelector('.kis-hold');
  const raw = cfgSignText(stopInput.value).trim();
  const stopNum = Number(raw);
  if (!raw || !Number.isFinite(stopNum) || stopNum === 0) {
    toast('손절(%)을 숫자로 넣어 주세요.');
    stopInput.focus();
    return;
  }
  const stopSize = Math.abs(stopNum);
  const stopLo = Number(kisLimits.stop_pct_min);
  const stopHi = Number(kisLimits.stop_pct_max);
  if (stopSize < stopLo - 1e-9 || stopSize > stopHi + 1e-9) {
    toast(`손절은 ${stopLo}% ~ ${stopHi}% 사이에서 정할 수 있습니다.`);
    stopInput.focus();
    return;
  }
  const holdRaw = String(holdInput.value).trim();
  const holdNum = Number(holdRaw);
  const holdLo = Number(kisLimits.hold_days_min);
  const holdHi = Number(kisLimits.hold_days_max);
  if (!holdRaw || !Number.isFinite(holdNum) || !Number.isInteger(holdNum)) {
    toast('보유 기간을 거래일 수로 넣어 주세요.');
    holdInput.focus();
    return;
  }
  if (holdNum < holdLo || holdNum > holdHi) {
    toast(`보유 기간은 ${holdLo} ~ ${holdHi}거래일 사이에서 정할 수 있습니다.`);
    holdInput.focus();
    return;
  }

  const name = h.name || h.symbol;
  const bot = (kisRuleBots && kisRuleBots[rule.bot]) || null;
  const running = Boolean(bot && bot.active);
  if (running) {
    const ok = await askConfirm(
      `${name} 규칙 저장`,
      `지금 ${bot.name} 봇이 실행 중입니다. 저장하면 봇을 재시작해 바로 반영합니다. 진행할까요?`,
      '저장·재시작',
    );
    if (!ok) return;
  }

  kisSaving = kisKey(h);
  saveBtn.disabled = true;
  saveBtn.textContent = '저장 중…';
  setKisMsg('');
  try {
    const res = await apiFetch('/api/position-override', {
      method: 'POST',
      body: { bot: rule.bot || h.bot, symbol: h.symbol, stop_loss_pct: -stopSize, max_hold_days: holdNum },
    });
    applyKisResult(h, res);
    kisEditing = '';
    renderKis();
    toast((res && res.message) || '저장했습니다.');
  } catch (err) {
    const message = (err && err.message) || '저장하지 못했습니다.';
    setKisMsg(message);
    toast(message);
    saveBtn.disabled = false;
    saveBtn.textContent = '저장';
  } finally {
    kisSaving = '';
  }
}

async function resetKisRule(h, resetBtn) {
  if (!h || (resetBtn && resetBtn.disabled) || kisSaving) return;
  const rule = h.rules || {};
  const name = h.name || h.symbol;
  const ok = await askConfirm(
    `${name} 기본값 복귀`,
    `${name}에만 건 손절·보유 기간을 지우고 봇 기본 규칙(${rule.default_label || '단기/중기'})으로 되돌립니다. 진행할까요?`,
    '기본값 복귀',
  );
  if (!ok) return;
  kisSaving = kisKey(h);
  if (resetBtn) {
    resetBtn.disabled = true;
    resetBtn.textContent = '되돌리는 중…';
  }
  setKisMsg('');
  try {
    const res = await apiFetch('/api/position-override', {
      method: 'POST',
      body: { bot: rule.bot || h.bot, symbol: h.symbol, reset: true },
    });
    applyKisResult(h, res);
    kisEditing = '';
    renderKis();
    toast((res && res.message) || '기본값으로 되돌렸습니다.');
  } catch (err) {
    const message = (err && err.message) || '기본값으로 되돌리지 못했습니다.';
    setKisMsg(message);
    toast(message);
    if (resetBtn) {
      resetBtn.disabled = false;
      resetBtn.textContent = '기본값 복귀';
    }
  } finally {
    kisSaving = '';
  }
}

/** 저장 응답의 rules 로 그 카드만 갱신하고, 서버 기준으로 한 번 더 받아 온다. */
function applyKisResult(h, res) {
  const key = kisKey(h);
  if (res && res.rules) {
    const i = (kisHoldings || []).findIndex((x) => kisKey(x) === key);
    if (i >= 0) kisHoldings[i] = Object.assign({}, kisHoldings[i], { rules: res.rules });
  }
  loadKis({ silent: true });
}

/* ── ⚙️ 전체 봇 세부 수치 설정(/api/bot-configs) ──────────────── *//*
  서버가 봇별 .env 를 읽어 전략 수치(손절·트레일링·본전·자금·필터)를 한글 이름·단위·
  안전 범위와 함께 내려 준다. 화면은 입력칸만 만들고, 저장하면 POST 로 값들을 보낸다
  (서버가 범위 검사 → .env 원자 교체 → 봇이 실행 중이면 재시작해 바로 반영).
  입력 중인 칸이 있으면 10초 갱신이 다시 그리지 않는다.
*/
function configFormFocused() {
  const el = document.activeElement;
  if (!el || !el.closest || !el.closest('.cfg-fold')) return false;
  return el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || Boolean(el.isContentEditable);
}

function cfgBotOf(id) {
  if (!cfgBots) return null;
  return cfgBots.find((b) => b.id === id) || null;
}

function cfgSignature(list) {
  return JSON.stringify(list.map((b) => [
    b.id, b.active, b.error,
    (b.groups || []).map((g) => g.fields.map((f) => [f.key, f.value])),
  ]));
}

/* 설정 입력칸에 포커스가 있으면 다시 그리지 않는다 — 10초 갱신이 치던 값을 지우지 않게 */
function cfgInputFocused() {
  const el = document.activeElement;
  return Boolean(el && el.classList && el.classList.contains('cfg-input-el'));
}

async function loadConfigs({ silent = true } = {}) {
  if (!authReady || !auth || !auth.currentUser) return;
  const el = els.configList;
  if (!el) return;
  try {
    const data = await apiFetch('/api/bot-configs');
    const list = data.bots || [];
    const sig = cfgSignature(list);
    const changed = sig !== cfgSig;
    cfgBots = list;
    const canDraw = !cfgInputFocused();
    if (canDraw) cfgSig = sig;
    if (cfgError) {
      cfgError = '';
      if (canDraw) renderConfigs();
    } else if (changed && canDraw) {
      renderConfigs();
    }
    setConfigMsg('');
  } catch (err) {
    const message = err instanceof ApiError && err.status === 0
      ? '제어 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.'
      : (err && err.message) || '봇 설정을 불러오지 못했습니다.';
    if (message !== cfgError) {
      cfgError = message;
      if (cfgBots === null) cfgBots = [];
      renderConfigs();
    }
    setConfigMsg(message);
    if (!silent) toast(message);
  }
}

function setConfigMsg(message) {
  if (!els.configMsg) return;
  els.configMsg.textContent = message || '';
  els.configMsg.hidden = !message;
}

function startPolling() {
  stopPolling();
  loadBots();
  loadConfigs();
  timer = setInterval(() => {
    if (document.hidden) return;
    loadBots({ silent: true });
    loadConfigs();
    if (activeTab === 'toss') {
      loadToss({ silent: true });
      loadDip({ silent: true });
    }
    if (activeTab === 'kis') loadKis({ silent: true });
  }, REFRESH_MS);
}

function stopPolling() {
  if (timer) clearInterval(timer);
  timer = null;
}

/* ── 화면 그리기 ─────────────────────────────────────────────── */
const STATE_LABEL = { running: '실행 중', scheduled: '타이머 대기', stopped: '중지' };

/* 봇 표시 순서 — 같은 증권사·계열끼리 나란히 오도록 서버 응답(bots.json) 순서와
   무관하게 정렬한다. 한투(스캘핑 → 국내 스윙 → 미국 스윙) → 코인(빗썸·업비트) → 토스.
   새 봇은 아래 목록에 넣으면 그 자리에, 없으면 계열 끝에 붙는다. */
const BOT_ORDER = [
  'kis-scalp', 'kis-swing', 'kis-us',
  'bithumb-scalp', 'upbit-scalp', 'bithumb-ai',
  'toss', 'kids-watch',
];

function botFamilyRank(id) {
  const key = String(id || '');
  if (key.startsWith('kis')) return 0;                          // 한투
  if (key.startsWith('bithumb') || key.startsWith('upbit')) return 1;  // 코인
  if (key.startsWith('toss') || key.startsWith('kids')) return 2;      // 토스
  return 3;
}

function sortBots(list) {
  return list
    .map((bot, i) => {
      const known = BOT_ORDER.indexOf(bot.id);
      return { bot, i, rank: known >= 0 ? known : BOT_ORDER.length + botFamilyRank(bot.id) };
    })
    .sort((a, b) => (a.rank - b.rank) || (a.i - b.i))
    .map((x) => x.bot);
}

function render(data) {
  lastData = data;
  // 지정가 입력칸에 커서가 있으면 다시 그리지 않는다 — 10초 갱신이 입력을 지우지 않게.
  if (configFormFocused()) return;
  const list = sortBots(data.bots || []);
  if (els.botCount) els.botCount.textContent = String(list.length);
  if (els.tabBotCount) els.tabBotCount.textContent = String(list.length);
  const running = list.filter((b) => b.state === 'running').length;
  const scheduled = list.filter((b) => b.state === 'scheduled').length;
  const active = list.filter((b) => b.enabled);
  const stopped = list.filter((b) => !b.enabled);
  const when = fmtTime(data.now);
  els.summaryLine.textContent =
    `실행 ${running} · 대기 ${scheduled} · 중지 ${stopped.length} · ${data.market_window ? '장중' : '장외'}` +
    (when ? ` · ${when}` : '');
  if (els.apiHost) els.apiHost.textContent = API_BASE.replace(/^https?:\/\//, '') || '—';

  // 켜진 봇(실행·타이머 대기)은 위에 바로, 꺼진 봇은 접어 둔다
  const activeFrag = document.createDocumentFragment();
  for (const bot of active) activeFrag.appendChild(renderCard(bot));
  if (!active.length) {
    const empty = document.createElement('p');
    empty.className = 'muted bot-empty';
    empty.textContent = '켜진 봇이 없습니다. 아래 꺼진 봇에서 켤 수 있습니다.';
    activeFrag.appendChild(empty);
  }
  els.botGrid.replaceChildren(activeFrag);

  if (els.stoppedGrid) {
    const stoppedFrag = document.createDocumentFragment();
    for (const bot of stopped) stoppedFrag.appendChild(renderCard(bot));
    els.stoppedGrid.replaceChildren(stoppedFrag);
  }
  if (els.stoppedCount) els.stoppedCount.textContent = String(stopped.length);
  if (els.stoppedWrap) els.stoppedWrap.hidden = stopped.length === 0;
}

function renderCard(bot) {
  const open = openBots.has(bot.id);
  const card = document.createElement('article');
  card.className = 'bot-card' + (bot.enabled ? ' is-on' : '') + (bot.state === 'scheduled' ? ' is-armed' : '') +
    (open ? ' is-open' : '');
  card.dataset.id = bot.id;

  const row = document.createElement('div');
  row.className = 'bot-row';

  const main = document.createElement('div');
  main.className = 'bot-main';
  const head = document.createElement('div');
  head.className = 'bot-head';
  const h2 = document.createElement('h2');
  h2.textContent = bot.name;
  const state = document.createElement('span');
  state.className = 'state-pill is-' + bot.state;
  state.textContent = STATE_LABEL[bot.state] || bot.state;
  head.append(h2, state);

  const rulesN = (bot.rules || []).length;
  const sub = document.createElement('button');
  sub.type = 'button';
  sub.className = 'bot-more';
  sub.dataset.id = bot.id;
  sub.setAttribute('aria-expanded', String(open));
  sub.setAttribute('aria-controls', 'botBody-' + bot.id);
  const subText = document.createElement('span');
  subText.className = 'bot-sub';
  subText.textContent = bot.window || '운영 시간 미정';
  const ruleCount = document.createElement('span');
  ruleCount.className = 'bot-rules-n';
  ruleCount.textContent = `· 규칙 ${rulesN}`;
  sub.append(subText, ruleCount);
  const chevron = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  chevron.setAttribute('viewBox', '0 0 24 24');
  chevron.setAttribute('width', '13');
  chevron.setAttribute('height', '13');
  chevron.setAttribute('fill', 'none');
  chevron.setAttribute('stroke', 'currentColor');
  chevron.setAttribute('stroke-width', '2.6');
  chevron.setAttribute('stroke-linecap', 'round');
  chevron.setAttribute('stroke-linejoin', 'round');
  chevron.setAttribute('aria-hidden', 'true');
  chevron.innerHTML = '<path d="M6 9l6 6 6-6"/>';
  sub.append(chevron);

  main.append(head, sub);

  const ctl = document.createElement('div');
  ctl.className = 'bot-ctl';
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
  ctl.append(label, sw);

  row.append(main, ctl);

  const body = document.createElement('div');
  body.className = 'bot-body';
  body.id = 'botBody-' + bot.id;
  body.hidden = !open;

  const meta = document.createElement('dl');
  meta.className = 'bot-meta';
  const rows = [
    ['운영', bot.window || '—'],
    ['상태', bot.service_active
      ? `서비스 실행 중${bot.active_since ? ' · ' + bot.active_since : ''}`
      : bot.timer_enabled ? '타이머 등록됨 (장 시작 시 실행)' : '서비스 정지'],
    ['유닛', bot.unit_label || bot.service || '—'],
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
  body.append(meta, rules);


  sub.addEventListener('click', () => {
    const nowOpen = body.hidden;
    body.hidden = !nowOpen;
    card.classList.toggle('is-open', nowOpen);
    sub.setAttribute('aria-expanded', String(nowOpen));
    if (nowOpen) openBots.add(bot.id);
    else openBots.delete(bot.id);
  });

  card.append(row, body);
  return card;
}

/* ── 토스 종목 그리기 ───────────────────────────────────────── */
function renderToss(data, force = false) {
  const list = data.positions || [];
  lastDataToss = data;
  if (els.tossCount) els.tossCount.textContent = String(list.length);
  if (els.tabTossCount) els.tabTossCount.textContent = String(list.length);
  // 손절 규칙을 고치는 중이면 10초 갱신이 입력·펼침을 지우지 않게 그리지 않는다.
  if (tossRuleEditing && !force) return;
  // 보유에서 빠진 종목의 펼침 상태는 버린다
  const held = new Set(list.map((p) => p.symbol));
  for (const sym of [...openToss]) if (!held.has(sym)) openToss.delete(sym);

  const totals = { USD: 0, KRW: 0 };
  let partial = false;
  let manualCount = 0;
  for (const pos of list) {
    if (pos.manual) { manualCount += 1; continue; }   // 직접 매수는 고정 예정가가 없다(% 트레일링)
    if (pos.total_amount === null || pos.total_amount === undefined) { partial = true; continue; }
    const n = Number(pos.total_amount);
    if (Number.isFinite(n)) totals[pos.currency === 'KRW' ? 'KRW' : 'USD'] += n;
  }
  const parts = [];
  if (totals.USD) parts.push(fmtMoney(totals.USD, 'USD'));
  if (totals.KRW) parts.push(fmtMoney(totals.KRW, 'KRW'));
  if (els.tossSummary) {
    const head = `보유 ${list.length}종목 · 매도 예정 합계 ${parts.join(' + ') || '—'}${partial ? ' (일부 계산 불가)' : ''}`;
    const manual = manualCount ? ` · 직접 매수 ${manualCount}종목은 % 트레일링` : '';
    const tail = data.ma_at ? ` · 이평선 ${fmtTime(data.ma_at)} 기준` : '';
    els.tossSummary.textContent = head + manual + tail;
  }

  const frag = document.createDocumentFragment();
  if (!list.length) {
    const empty = document.createElement('p');
    empty.className = 'muted toss-empty';
    empty.textContent = '토스 봇이 들고 있는 종목이 없습니다.';
    frag.appendChild(empty);
  }
  for (const pos of list) frag.appendChild(renderTossCard(pos));
  els.tossGrid.replaceChildren(frag);
}

function renderTossCard(pos) {
  if (pos.manual) return renderTossManualCard(pos);   // 직접 매수 종목 = % 트레일링 카드
  const cur = pos.currency === 'KRW' ? 'KRW' : 'USD';
  const open = openToss.has(pos.symbol);
  const card = document.createElement('article');
  card.className = 'toss-card' + (pos.excluded ? ' is-excluded' : '') +
    (pos.chart_error ? ' has-warn' : '') + (open ? ' is-open' : '');
  card.dataset.symbol = pos.symbol;

  const head = document.createElement('header');
  head.className = 'toss-head';
  const title = document.createElement('div');
  title.className = 'toss-title';
  const h2 = document.createElement('h2');
  h2.textContent = pos.name && pos.name !== pos.symbol ? pos.name : pos.symbol;
  const sub = document.createElement('span');
  sub.className = 'toss-sub mono';
  sub.textContent = [pos.name !== pos.symbol ? pos.symbol : null, pos.market, `${fmtQty(pos.qty)}주`]
    .filter(Boolean).join(' · ');
  title.append(h2, sub);

  const priceBox = document.createElement('div');
  priceBox.className = 'toss-price';
  const price = document.createElement('strong');
  price.textContent = fmtPrice(pos.price, cur);
  const priceCap = document.createElement('span');
  priceCap.textContent = `현재가 · 평가 ${fmtMoney(pos.hold_value, cur)}`;
  priceBox.append(price, priceCap);
  head.append(title, priceBox);

  const tags = document.createElement('div');
  tags.className = 'toss-tags';
  const stage = document.createElement('span');
  stage.className = 'toss-tag is-stage';
  stage.textContent = pos.stage_label || '대기';
  tags.appendChild(stage);
  if (pos.excluded) {
    const off = document.createElement('span');
    off.className = 'toss-tag is-off';
    off.textContent = '매도 감시 제외';
    tags.appendChild(off);
  }
  if (pos.block && !pos.excluded) {
    const block = document.createElement('span');
    block.className = 'toss-tag';
    block.textContent = pos.block;
    tags.appendChild(block);
  }
  // 모바일 전용: 합계 배지 + 단계별 상세 토글 (데스크톱은 표·아래 설명을 그대로 본다)
  const totalTag = document.createElement('span');
  totalTag.className = 'toss-tag is-total';
  totalTag.textContent = `합계 ${fmtMoney(pos.total_amount, cur)}`;
  tags.appendChild(totalTag);

  const more = document.createElement('button');
  more.type = 'button';
  more.className = 'toss-more';
  more.setAttribute('aria-expanded', String(open));
  more.setAttribute('aria-controls', 'tossBody-' + pos.symbol);
  more.setAttribute('aria-label', `${pos.name || pos.symbol} 단계별 상세 ${open ? '접기' : '보기'}`);
  const moreText = document.createElement('span');
  moreText.textContent = '상세';
  const moreChevron = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  moreChevron.setAttribute('viewBox', '0 0 24 24');
  moreChevron.setAttribute('width', '12');
  moreChevron.setAttribute('height', '12');
  moreChevron.setAttribute('fill', 'none');
  moreChevron.setAttribute('stroke', 'currentColor');
  moreChevron.setAttribute('stroke-width', '2.8');
  moreChevron.setAttribute('stroke-linecap', 'round');
  moreChevron.setAttribute('stroke-linejoin', 'round');
  moreChevron.setAttribute('aria-hidden', 'true');
  moreChevron.innerHTML = '<path d="M6 9l6 6 6-6"/>';
  more.append(moreText, moreChevron);
  tags.appendChild(more);

  // 모바일 한눈에: 1·2·3차 예정가를 한 줄로
  const strip = document.createElement('div');
  strip.className = 'toss-strip';
  for (const tier of pos.tiers || []) {
    const cell = document.createElement('div');
    cell.className = 'ts-cell' + (tier.done ? ' is-done' : '');
    const label = document.createElement('span');
    label.className = 'ts-label';
    label.textContent = tier.label;
    const level = document.createElement('strong');
    level.className = 'ts-level';
    level.textContent = fmtPrice(tier.level, cur);
    cell.append(label, level);
    if (tier.gap_pct !== null && tier.gap_pct !== undefined) {
      const gap = document.createElement('small');
      gap.className = Number(tier.gap_pct) <= 0 ? 'gap-down' : 'gap-up';
      gap.textContent = `${Number(tier.gap_pct) > 0 ? '+' : ''}${Number(tier.gap_pct).toFixed(1)}%`;
      cell.appendChild(gap);
    }
    strip.appendChild(cell);
  }

  const table = document.createElement('table');
  table.className = 'toss-tiers';
  const thead = document.createElement('thead');
  const hrow = document.createElement('tr');
  for (const label of ['단계', '기준', '매도 예정가', '수량', '예정 금액']) {
    const th = document.createElement('th');
    th.textContent = label;
    hrow.appendChild(th);
  }
  thead.appendChild(hrow);
  const tbody = document.createElement('tbody');
  for (const tier of pos.tiers || []) {
    const tr = document.createElement('tr');
    if (tier.done) tr.className = 'is-done';
    const stageCell = document.createElement('td');
    stageCell.textContent = `${tier.label} ${tier.ratio_pct}%`;
    const basisCell = document.createElement('td');
    basisCell.className = 'basis';
    basisCell.textContent = tier.basis;
    const levelCell = document.createElement('td');
    levelCell.className = 'num';
    levelCell.textContent = fmtPrice(tier.level, cur);
    if (tier.gap_pct !== null && tier.gap_pct !== undefined) {
      const gap = document.createElement('small');
      gap.className = Number(tier.gap_pct) <= 0 ? 'gap-down' : 'gap-up';
      gap.textContent = ` ${Number(tier.gap_pct) > 0 ? '+' : ''}${Number(tier.gap_pct).toFixed(1)}%`;
      levelCell.appendChild(gap);
    }
    const qtyCell = document.createElement('td');
    qtyCell.className = 'num';
    qtyCell.textContent = `${tier.qty}주`;
    const amountCell = document.createElement('td');
    amountCell.className = 'num amount';
    amountCell.textContent = fmtMoney(tier.amount, cur);
    tr.append(stageCell, basisCell, levelCell, qtyCell, amountCell);
    tbody.appendChild(tr);
  }
  table.append(thead, tbody);
  const tableWrap = document.createElement('div');
  tableWrap.className = 'toss-tiers-wrap';
  tableWrap.id = 'tossBody-' + pos.symbol;
  tableWrap.appendChild(table);

  const foot = document.createElement('p');
  foot.className = 'toss-foot';
  const total = document.createElement('b');
  total.textContent = `매도 예정 합계 ${fmtMoney(pos.total_amount, cur)}`;
  foot.appendChild(total);
  if (pos.chart_error) {
    const warn = document.createElement('span');
    warn.className = 'toss-warn';
    warn.textContent = ` · 차트 경고: ${pos.chart_error}`;
    foot.appendChild(warn);
  } else if (pos.ma_at) {
    const at = document.createElement('span');
    at.className = 'muted';
    at.textContent = ` · 이평선 ${fmtTime(pos.ma_at)} 기준`;
    foot.appendChild(at);
  }

  more.addEventListener('click', () => {
    const nowOpen = !card.classList.contains('is-open');
    card.classList.toggle('is-open', nowOpen);
    more.setAttribute('aria-expanded', String(nowOpen));
    if (nowOpen) openToss.add(pos.symbol);
    else openToss.delete(pos.symbol);
  });

  card.append(head, tags, strip, tableWrap, foot);
  return card;
}

/* 직접 매수 종목 카드 — 이평선 단계 대신 평단 대비 수익률 트레일링 기준선 3줄.
   서버(/api/toss/positions)가 manual_lines[] 로 손절·본전 보호·트레일링 발동가를 내려 준다. */
function renderTossManualCard(pos) {
  const cur = pos.currency === 'KRW' ? 'KRW' : 'USD';
  const open = openToss.has(pos.symbol);
  const card = document.createElement('article');
  card.className = 'toss-card is-manual' + (pos.excluded ? ' is-excluded' : '') + (open ? ' is-open' : '');
  card.dataset.symbol = pos.symbol;

  const head = document.createElement('header');
  head.className = 'toss-head';
  const title = document.createElement('div');
  title.className = 'toss-title';
  const h2 = document.createElement('h2');
  h2.textContent = pos.name && pos.name !== pos.symbol ? pos.name : pos.symbol;
  const sub = document.createElement('span');
  sub.className = 'toss-sub mono';
  sub.textContent = [pos.name !== pos.symbol ? pos.symbol : null, pos.market, `${fmtQty(pos.qty)}주`]
    .filter(Boolean).join(' · ');
  title.append(h2, sub);

  const priceBox = document.createElement('div');
  priceBox.className = 'toss-price';
  const price = document.createElement('strong');
  price.textContent = fmtPrice(pos.price, cur);
  const priceCap = document.createElement('span');
  priceCap.textContent = `현재가 · 평가 ${fmtMoney(pos.hold_value, cur)}`;
  priceBox.append(price, priceCap);
  head.append(title, priceBox);

  const tags = document.createElement('div');
  tags.className = 'toss-tags';
  const stage = document.createElement('span');
  stage.className = 'toss-tag is-stage';
  stage.textContent = '직접 매수 트레일링';
  tags.appendChild(stage);
  const stopBadge = tossStopBadge(pos);      // 지금 적용 중인 손절선(개별 설정이면 is-own)
  if (stopBadge) tags.appendChild(stopBadge);
  if (pos.manual_return_pct !== null && pos.manual_return_pct !== undefined) {
    const ret = document.createElement('span');
    ret.className = 'toss-tag';
    const rate = Number(pos.manual_return_pct);
    ret.textContent = `${rate > 0 ? '+' : ''}${rate.toFixed(2)}%`;
    tags.appendChild(ret);
  }
  if (pos.excluded) {
    const off = document.createElement('span');
    off.className = 'toss-tag is-off';
    off.textContent = '매도 감시 제외';
    tags.appendChild(off);
  }
  if (pos.block && !pos.excluded) {
    const block = document.createElement('span');
    block.className = 'toss-tag';
    block.textContent = pos.block;
    tags.appendChild(block);
  }
  const more = document.createElement('button');
  more.type = 'button';
  more.className = 'toss-more';
  more.setAttribute('aria-expanded', String(open));
  more.setAttribute('aria-controls', 'tossBody-' + pos.symbol);
  more.setAttribute('aria-label', `${pos.name || pos.symbol} 기준선 상세 ${open ? '접기' : '보기'}`);
  const moreText = document.createElement('span');
  moreText.textContent = '상세';
  const moreChevron = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  moreChevron.setAttribute('viewBox', '0 0 24 24');
  moreChevron.setAttribute('width', '12');
  moreChevron.setAttribute('height', '12');
  moreChevron.setAttribute('fill', 'none');
  moreChevron.setAttribute('stroke', 'currentColor');
  moreChevron.setAttribute('stroke-width', '2.8');
  moreChevron.setAttribute('stroke-linecap', 'round');
  moreChevron.setAttribute('stroke-linejoin', 'round');
  moreChevron.setAttribute('aria-hidden', 'true');
  moreChevron.innerHTML = '<path d="M6 9l6 6 6-6"/>';
  more.append(moreText, moreChevron);
  tags.appendChild(more);
  if (pos.rules) {
    const ruleBtn = document.createElement('button');
    ruleBtn.type = 'button';
    ruleBtn.className = 'kis-edit toss-rule-btn';
    ruleBtn.textContent = tossRuleEditing === pos.symbol ? '닫기' : '규칙 수정';
    ruleBtn.setAttribute('aria-expanded', String(tossRuleEditing === pos.symbol));
    ruleBtn.addEventListener('click', () => {
      tossRuleEditing = tossRuleEditing === pos.symbol ? '' : pos.symbol;
      renderToss(lastDataToss || { positions: tossPositions }, true);
      if (tossRuleEditing) {
        const next = els.tossGrid && els.tossGrid.querySelector(
          `.toss-card[data-symbol="${pos.symbol}"] .kis-stop`);
        if (next) { next.focus(); next.select && next.select(); }
      }
    });
    tags.appendChild(ruleBtn);
  }

  const rows = pos.manual_lines || [];
  const strip = document.createElement('div');
  strip.className = 'toss-strip';
  for (const row of rows) {
    const cell = document.createElement('div');
    cell.className = 'ts-cell' + (row.armed ? '' : ' is-dim');
    const label = document.createElement('span');
    label.className = 'ts-label';
    label.textContent = row.label;
    const level = document.createElement('strong');
    level.className = 'ts-level';
    level.textContent = row.level ? fmtPrice(row.level, cur) : '무장 전';
    cell.append(label, level);
    if (row.armed && row.gap_pct !== null && row.gap_pct !== undefined) {
      const gap = document.createElement('small');
      gap.className = Number(row.gap_pct) <= 0 ? 'gap-down' : 'gap-up';
      gap.textContent = `${Number(row.gap_pct) > 0 ? '+' : ''}${Number(row.gap_pct).toFixed(1)}%`;
      cell.appendChild(gap);
    }
    strip.appendChild(cell);
  }

  const table = document.createElement('table');
  table.className = 'toss-tiers';
  const thead = document.createElement('thead');
  const hrow = document.createElement('tr');
  for (const label of ['규칙', '기준', '발동가', '수량', '발동 시']) {
    const th = document.createElement('th');
    th.textContent = label;
    hrow.appendChild(th);
  }
  thead.appendChild(hrow);
  const tbody = document.createElement('tbody');
  for (const row of rows) {
    const tr = document.createElement('tr');
    if (!row.armed) tr.className = 'is-dim';
    const nameCell = document.createElement('td');
    nameCell.textContent = row.label;
    const basisCell = document.createElement('td');
    basisCell.className = 'basis';
    basisCell.textContent = row.basis || '';
    const levelCell = document.createElement('td');
    levelCell.className = 'num';
    levelCell.textContent = row.level ? fmtPrice(row.level, cur) : '무장 전';
    if (row.armed && row.gap_pct !== null && row.gap_pct !== undefined) {
      const gap = document.createElement('small');
      gap.className = Number(row.gap_pct) <= 0 ? 'gap-down' : 'gap-up';
      gap.textContent = ` ${Number(row.gap_pct) > 0 ? '+' : ''}${Number(row.gap_pct).toFixed(1)}%`;
      levelCell.appendChild(gap);
    }
    const qtyCell = document.createElement('td');
    qtyCell.className = 'num';
    qtyCell.textContent = `${row.qty}주`;
    const modeCell = document.createElement('td');
    modeCell.className = 'num amount';
    modeCell.textContent = '시장가 전량';
    tr.append(nameCell, basisCell, levelCell, qtyCell, modeCell);
    tbody.appendChild(tr);
  }
  table.append(thead, tbody);
  const tableWrap = document.createElement('div');
  tableWrap.className = 'toss-tiers-wrap';
  tableWrap.id = 'tossBody-' + pos.symbol;
  tableWrap.appendChild(table);

  const foot = document.createElement('p');
  foot.className = 'toss-foot';
  const total = document.createElement('b');
  total.textContent = pos.manual_avg
    ? `평단 ${fmtPrice(pos.manual_avg, cur)}${pos.manual_peak ? ` · 고점 ${fmtPrice(pos.manual_peak, cur)}` : ''}`
    : '평단 확인 중';
  foot.appendChild(total);
  const noteTag = document.createElement('span');
  noteTag.className = 'muted';
  const peek = pos.manual_peak_pct !== null && pos.manual_peak_pct !== undefined
    ? ` (${Number(pos.manual_peak_pct) > 0 ? '+' : ''}${Number(pos.manual_peak_pct).toFixed(2)}%)` : '';
  noteTag.textContent = ` · 이평선 대신 % 트레일링 — 조건에 닿으면 잔여 정수주 전량 시장가${peek}`;
  foot.appendChild(noteTag);

  more.addEventListener('click', () => {
    const nowOpen = !card.classList.contains('is-open');
    card.classList.toggle('is-open', nowOpen);
    more.setAttribute('aria-expanded', String(nowOpen));
    if (nowOpen) openToss.add(pos.symbol);
    else openToss.delete(pos.symbol);
  });

  const ruleEditor = tossRuleEditor(pos);
  card.append(head, tags, strip, tableWrap, foot);
  // 직접 매수 카드 한 줄 설명 — 손절 %를 바꿔도 되는 이유와 본전·트레일링이 움직이는 때 (2026-12-11)
  const cardNote = document.createElement('p');
  cardNote.className = 'toss-note';
  const mr = pos.manual_rules || {};
  const beArm = mr.breakeven_arm_pct ? `+${mr.breakeven_arm_pct}%` : '+2%';
  const beFloor = mr.breakeven_floor_pct ? `+${mr.breakeven_floor_pct}%` : '+0.6%';
  cardNote.textContent = `손절 %를 바꾸면 매도 감시선이 바로 바뀝니다 · 본전 보호(${beArm} → ${beFloor}) · `
    + '트레일링 익절은 개장 유예 시간이 지난 뒤 움직입니다';
  card.appendChild(cardNote);
  if (ruleEditor) card.append(ruleEditor);
  return card;
}

/* ── 토스 직접 매수 종목 손절 규칙 — 배지 + '규칙 수정' (2026-12-11) ─────────
   토스 봇은 직접 매수 종목(state.json manual_symbols)만 수익률 트레일링으로 보고,
   보유 기간 제한이 없으므로 **손절(%)만** 종목별로 바꾼다.
   서버: GET /api/toss/positions 의 manual 카드 rules · POST /api/position-override(bot=toss).
*/
let tossRuleEditing = '';     // 지금 펴 둔 토스 카드 심볼 — 10초 갱신이 입력을 지우지 않게
let tossRuleSaving = '';

function tossStopBadge(pos) {
  const rule = pos && pos.rules;
  if (!rule) return null;
  const cur = pos.currency === 'KRW' ? 'KRW' : 'USD';
  const tag = document.createElement('span');
  tag.className = 'toss-tag' + (rule.is_overridden ? ' is-own' : '');
  tag.textContent = `손절 ${rule.stop_label}`;
  const stopRow = (pos.manual_lines || []).find((row) => row.key === 'stop');
  if (stopRow && stopRow.level) {
    const small = document.createElement('small');
    small.className = 'mono';
    small.textContent = ` ${fmtPrice(stopRow.level, cur)}`;
    tag.appendChild(small);
  }
  return tag;
}

function tossRuleEditor(pos) {
  const rule = pos && pos.rules;
  if (!rule) return null;
  const editing = tossRuleEditing === pos.symbol;
  const editor = document.createElement('div');
  editor.className = 'kis-editor toss-editor';
  editor.hidden = !editing;
  if (!editing) return editor;

  const lead = document.createElement('p');
  lead.className = 'kis-lead';
  lead.textContent = (rule.is_overridden
    ? `지금 평단 ${rule.stop_label} (봇 기본 ${rule.default_label})`
    : `지금 봇 기본값 평단 ${rule.stop_label}`) + ' — 보유 기간 제한 없음';
  editor.appendChild(lead);

  const row = document.createElement('div');
  row.className = 'kis-field';
  const label = document.createElement('label');
  label.className = 'kis-label';
  label.textContent = '손절 (%)';
  const range = document.createElement('small');
  range.textContent = `−${Number(kisLimits.stop_pct_max)}% ~ −${Number(kisLimits.stop_pct_min)}%`;
  label.appendChild(range);
  const box = document.createElement('div');
  box.className = 'kis-input';
  const sign = document.createElement('button');
  sign.type = 'button';
  sign.className = 'kis-sign';
  sign.textContent = '±';
  sign.title = '부호 바꾸기 — 양수로 넣어도 저장할 때 −로 맞춰 줍니다';
  sign.setAttribute('aria-label', '손절 부호 바꾸기');
  const input = document.createElement('input');
  input.className = 'kis-stop';
  input.type = 'text';
  input.inputMode = 'decimal';
  input.autocomplete = 'off';
  input.value = rule.stop_text || '';
  input.setAttribute('aria-label', '손절 퍼센트');
  const unit = document.createElement('span');
  unit.className = 'kis-unit';
  unit.textContent = '%';
  // ± 클릭이 blur 의 '양수→−' 보정과 겹쳐 두 번 뒤집히지 않게 focus 를 유지한다.
  sign.addEventListener('mousedown', (e) => e.preventDefault());
  sign.addEventListener('click', () => {
    const raw = cfgSignText(input.value).trim();
    const num = Number(raw);
    if (!raw || !Number.isFinite(num) || num === 0) {
      input.value = '-' + Number(kisLimits.stop_pct_min || 8);
    } else {
      input.value = cfgNum(-num);
    }
    input.focus();
  });
  input.addEventListener('blur', () => {
    const raw = cfgSignText(input.value).trim();
    const num = Number(raw);
    if (raw && Number.isFinite(num) && num > 0) input.value = '-' + num;
  });
  box.append(sign, input, unit);
  row.append(label, box);
  editor.appendChild(row);

  const hint = document.createElement('p');
  hint.className = 'kis-hint';
  hint.textContent = '양수로 넣어도 −로 저장됩니다(15 = -15%). 본전 보호·트레일링 익절은 그대로입니다.';
  editor.appendChild(hint);

  const actions = document.createElement('div');
  actions.className = 'kis-actions';
  const saveBtn = document.createElement('button');
  saveBtn.type = 'button';
  saveBtn.className = 'kis-save';
  saveBtn.textContent = '저장';
  saveBtn.addEventListener('click', () => saveTossRule(pos, editor, saveBtn));
  const resetBtn = document.createElement('button');
  resetBtn.type = 'button';
  resetBtn.className = 'kis-reset';
  resetBtn.textContent = '기본값 복귀';
  resetBtn.addEventListener('click', () => resetTossRule(pos, resetBtn));
  const cancelBtn = document.createElement('button');
  cancelBtn.type = 'button';
  cancelBtn.className = 'kis-cancel';
  cancelBtn.textContent = '닫기';
  cancelBtn.addEventListener('click', () => {
    tossRuleEditing = '';
    renderToss(lastDataToss || { positions: tossPositions }, true);
  });
  actions.append(saveBtn, resetBtn, cancelBtn);
  editor.appendChild(actions);
  return editor;
}

function applyTossResult(pos, res) {
  if (res && res.rules) {
    const i = (tossPositions || []).findIndex((p) => p.symbol === pos.symbol);
    if (i >= 0) tossPositions[i] = Object.assign({}, tossPositions[i], { rules: res.rules });
  }
  loadToss({ silent: true });
}

async function saveTossRule(pos, editor, saveBtn) {
  if (!pos || saveBtn.disabled || tossRuleSaving) return;
  const rule = pos.rules || {};
  const input = editor.querySelector('.kis-stop');
  const raw = cfgSignText(input.value).trim();
  const num = Number(raw);
  if (!raw || !Number.isFinite(num) || num === 0) {
    toast('손절(%)을 숫자로 넣어 주세요.');
    input.focus();
    return;
  }
  const size = Math.abs(num);
  const lo = Number(kisLimits.stop_pct_min);
  const hi = Number(kisLimits.stop_pct_max);
  if (size < lo - 1e-9 || size > hi + 1e-9) {
    toast(`손절은 ${lo}% ~ ${hi}% 사이에서 정할 수 있습니다.`);
    input.focus();
    return;
  }
  const name = pos.name || pos.symbol;
  const bot = (bots || []).find((b) => b.id === 'toss');
  if (bot && bot.state === 'running') {
    const ok = await askConfirm(
      `${name} 손절 저장`,
      '지금 토스 봇이 실행 중입니다. 저장하면 봇을 재시작해 바로 반영합니다. 진행할까요?',
      '저장·재시작',
    );
    if (!ok) return;
  }
  tossRuleSaving = pos.symbol;
  saveBtn.disabled = true;
  saveBtn.textContent = '저장 중…';
  setTossMsg('');
  try {
    const res = await apiFetch('/api/position-override', {
      method: 'POST',
      body: { bot: 'toss', symbol: pos.symbol, stop_loss_pct: -size },
    });
    tossRuleEditing = '';
    applyTossResult(pos, res);
    toast((res && res.message) || '저장했습니다.');
  } catch (err) {
    const message = (err && err.message) || '저장하지 못했습니다.';
    setTossMsg(message);
    toast(message);
    saveBtn.disabled = false;
    saveBtn.textContent = '저장';
  } finally {
    tossRuleSaving = '';
  }
}

async function resetTossRule(pos, resetBtn) {
  if (!pos || (resetBtn && resetBtn.disabled) || tossRuleSaving) return;
  const rule = pos.rules || {};
  const name = pos.name || pos.symbol;
  const ok = await askConfirm(
    `${name} 기본값 복귀`,
    `${name}에만 건 손절을 지우고 토스 봇 기본값(${rule.default_label || '평단 -8%'})으로 되돌립니다. 진행할까요?`,
    '기본값 복귀',
  );
  if (!ok) return;
  tossRuleSaving = pos.symbol;
  if (resetBtn) {
    resetBtn.disabled = true;
    resetBtn.textContent = '되돌리는 중…';
  }
  setTossMsg('');
  try {
    const res = await apiFetch('/api/position-override', {
      method: 'POST',
      body: { bot: 'toss', symbol: pos.symbol, reset: true },
    });
    tossRuleEditing = '';
    applyTossResult(pos, res);
    toast((res && res.message) || '기본값으로 되돌렸습니다.');
  } catch (err) {
    const message = (err && err.message) || '기본값으로 되돌리지 못했습니다.';
    setTossMsg(message);
    toast(message);
    if (resetBtn) {
      resetBtn.disabled = false;
      resetBtn.textContent = '기본값 복귀';
    }
  } finally {
    tossRuleSaving = '';
  }
}

/* ── ⚛️ 양자주 저점 반등 매수 (/api/toss/dip-buy) ───────────────────
   서버(auto-control)가 `.env` TOSS_DIP_BUY_TARGETS 와 state.json `dip_buy` 를 읽어 종목별
   목표 저점·매수 금액·진행 상태를 내려 준다. 저장은 POST /api/toss/dip-buy/<심볼> 이고,
   봇이 실행 중이면 서버가 **잠시 멈췄다 다시 켜서** 바로 반영한다.
   · 입력 중인 카드가 있으면(dipDirty) 10초 갱신이 입력을 지우지 않는다.
   · 목표가를 0/빈 값으로 보내면 그 종목 해제, reset=true 면 터치·최저가를 지워 다시 대기.
*/
let dipItems = [];
let dipMeta = null;
let dipLimits = { price_min: 0.0001, price_max: 100000, budget_min: 1, budget_max: 100000 };
let dipBusy = false;
let dipSaving = '';
const dipDirty = new Set();
const dipAlerts = new Map();     // 심볼 → 카드 안 강조 안내(입력이 모자랄 때) — 다시 그려도 남는다

function setDipMsg(message) {
  if (!els.dipMsg) return;
  if (!message) {
    els.dipMsg.hidden = true;
    els.dipMsg.textContent = '';
    return;
  }
  els.dipMsg.hidden = false;
  els.dipMsg.textContent = message;
}

async function loadDip({ silent = false } = {}) {
  if (!authReady || !auth || !auth.currentUser) return;
  if (dipBusy) return;
  dipBusy = true;
  try {
    const data = await apiFetch('/api/toss/dip-buy');
    dipItems = data.items || [];
    dipMeta = data;
    if (data.limits) dipLimits = Object.assign({}, dipLimits, data.limits);
    if (!silent) setDipMsg('');
    renderDip();
  } catch (err) {
    const message = err instanceof ApiError && err.status === 0
      ? '제어 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.'
      : (err && err.message) || '저점 반등 매수 설정을 불러오지 못했습니다.';
    setDipMsg(message);
    if (!silent) toast(message);
  } finally {
    dipBusy = false;
  }
}

function dipBadgeClass(state) {
  if (state === 'touched') return 'is-touch';
  if (state === 'completed') return 'is-done';
  if (state === 'placing' || state === 'ordered' || state === 'unconfirmed') return 'is-order';
  if (state === 'canceled' || state === 'failed') return 'is-warn';
  if (state === 'waiting') return 'is-wait';
  return 'is-off';
}

function renderDip() {
  if (!els.dipGrid) return;
  // 저장 중이거나 입력 중인 카드가 있으면 다시 그리지 않는다(입력값 보호)
  if (dipSaving || dipDirty.size) return;
  const items = dipItems || [];
  if (els.dipSummary) {
    const set = items.filter((i) => i.enabled).length;
    const off = items.filter((i) => i.paused).length;
    const counts = {};
    for (const item of items) {
      if (!item.enabled) continue;
      counts[item.state] = (counts[item.state] || 0) + 1;
    }
    const parts = [`설정 ${set}/${items.length}종목`];
    if (off) parts.push(`꺼짐 ${off}`);
    if (counts.waiting) parts.push(`대기 ${counts.waiting}`);
    if (counts.touched) parts.push(`최저가 추적 ${counts.touched}`);
    if (counts.completed) parts.push(`매수 완료 ${counts.completed}`);
    const pending = (counts.placing || 0) + (counts.ordered || 0) + (counts.unconfirmed || 0);
    if (pending) parts.push(`주문 접수 ${pending}`);
    if (dipMeta && dipMeta.dip_enabled === false) parts.push('저점 자동매수 꺼짐');
    if (dipMeta && dipMeta.active === false) parts.push('봇 꺼짐 · 다음 기동 반영');
    els.dipSummary.textContent = parts.join(' · ');
  }
  const frag = document.createDocumentFragment();
  for (const item of items) frag.appendChild(renderDipCard(item));
  els.dipGrid.replaceChildren(frag);
}

function dipSmall(text, cls) {
  const node = document.createElement('p');
  node.className = 'dip-note' + (cls ? ' ' + cls : '');
  node.textContent = text;
  return node;
}

function renderDipCard(item) {
  const cur = 'USD';
  const card = document.createElement('article');
  card.className = 'dip-card' + (item.active ? ' is-on' : ' is-off');
  card.dataset.symbol = item.symbol;
  card.dataset.state = item.state;

  const head = document.createElement('header');
  head.className = 'dip-top';
  const nameBox = document.createElement('div');
  nameBox.className = 'dip-name';
  const h3 = document.createElement('h3');
  h3.textContent = item.name || item.symbol;
  const ticker = document.createElement('span');
  ticker.className = 'dip-ticker mono';
  ticker.textContent = item.symbol;
  nameBox.append(h3, ticker);

  const priceBox = document.createElement('div');
  priceBox.className = 'dip-price';
  const price = document.createElement('strong');
  price.textContent = item.current_price ? fmtPrice(item.current_price, cur) : '—';
  const change = document.createElement('span');
  const pct = item.change_pct === null || item.change_pct === undefined ? null : Number(item.change_pct);
  change.textContent = pct === null || !Number.isFinite(pct)
    ? '현재가'
    : `현재가 · ${pct > 0 ? '+' : ''}${pct.toFixed(2)}%`;
  if (pct !== null && Number.isFinite(pct)) change.className = pct < 0 ? 'is-down' : 'is-up';
  priceBox.append(price, change);
  head.append(nameBox, priceBox);

  const tags = document.createElement('div');
  tags.className = 'dip-tags';
  const badge = document.createElement('span');
  badge.className = 'dip-badge ' + dipBadgeClass(item.paused ? 'paused' : item.state);
  badge.textContent = item.state_label || '미설정';
  tags.appendChild(badge);

  // 켜기/끄기 스위치 — 7종목 카드 모두. 끄면 목표·금액은 그대로 두고 감시만 쉰다.
  const swBox = document.createElement('label');
  swBox.className = 'dip-switch';
  const sw = document.createElement('input');
  sw.type = 'checkbox';
  sw.className = 'cfg-switch';
  sw.setAttribute('role', 'switch');
  sw.setAttribute('aria-checked', String(Boolean(item.active)));
  sw.setAttribute('aria-label', `${item.name || item.symbol} 저점 매수 켜기/끄기`);
  sw.checked = Boolean(item.active);
  sw.disabled = Boolean(item.pending);
  if (item.pending) sw.title = '매수 주문이 접수·확인 중이라 바꿀 수 없습니다';
  const swText = document.createElement('span');
  swText.className = 'cfg-switch-text';
  swText.textContent = item.active ? '켜짐' : '꺼짐';
  swBox.append(sw, swText);
  tags.appendChild(swBox);
  if (item.enabled) {
    const targetTag = document.createElement('span');
    targetTag.className = 'dip-tag';
    targetTag.textContent = `목표 ${fmtPrice(item.target_price, cur)}`;
    const budgetTag = document.createElement('span');
    budgetTag.className = 'dip-tag';
    budgetTag.textContent = `매수 ${fmtMoney(item.budget, cur)}`;
    tags.append(targetTag, budgetTag);
  }

  const form = document.createElement('div');
  form.className = 'dip-form';
  form.append(
    dipField('목표 저점', '$', 'dip-target', item.target_text, item.name || item.symbol),
    dipField('매수 금액', '$', 'dip-budget', item.budget_text, item.name || item.symbol),
  );

  // 카드 안 강조 안내 — 목표·금액이 비었거나 0 일 때 스위치를 누르면 입력칸 바로 아래에 띄운다
  const alert = document.createElement('p');
  alert.className = 'dip-alert';
  alert.setAttribute('role', 'alert');
  const alertText = dipAlerts.get(item.symbol);
  alert.hidden = !alertText;
  if (alertText) alert.textContent = alertText;

  // 스위치 하나로 '저장 + 켜기'까지 — 카드의 입력칸 값과 안내 영역을 넘긴다 (2026-12-11)
  sw.addEventListener('change', () => {
    swText.textContent = sw.checked ? '켜짐' : '꺼짐';
    sw.setAttribute('aria-checked', String(sw.checked));
    toggleDip(item, sw, swText, form.querySelector('.dip-target'),
      form.querySelector('.dip-budget'), alert);
  });

  const actions = document.createElement('div');
  actions.className = 'kis-actions dip-actions';
  const saveBtn = document.createElement('button');
  saveBtn.type = 'button';
  saveBtn.className = 'kis-save dip-save';
  saveBtn.textContent = '저장';
  saveBtn.addEventListener('click', () => saveDip(item, card, saveBtn));
  actions.appendChild(saveBtn);
  if (item.in_targets) {
    const offBtn = document.createElement('button');
    offBtn.type = 'button';
    offBtn.className = 'kis-reset dip-off';
    offBtn.textContent = '설정 지우기';
    offBtn.disabled = Boolean(item.pending);
    offBtn.title = item.pending
      ? '매수 주문이 접수·확인 중이라 해제할 수 없습니다. 주문 결과가 확정된 뒤 다시 시도해 주세요.'
      : '이 종목의 목표 저점·매수 금액을 지웁니다(잠시 끄려면 스위치를 끄세요)';

    offBtn.addEventListener('click', () => disableDip(item, offBtn));
    actions.appendChild(offBtn);
  }
  if (item.can_reset) {
    const resetBtn = document.createElement('button');
    resetBtn.type = 'button';
    resetBtn.className = 'kis-reset dip-reset';
    resetBtn.textContent = '다시 대기';
    resetBtn.title = '터치·최저가 기록을 지워 처음부터 다시 봅니다';
    resetBtn.addEventListener('click', () => resetDip(item, resetBtn));
    actions.appendChild(resetBtn);
  }

  card.append(head, tags, form, alert, actions);

  // 지금 봇이 보는 기준 — 최저가·터치 시각·체결 결과·반등 폭
  const notes = [];
  if (item.low_price) {
    notes.push(`최저가 ${fmtPrice(item.low_price, cur)}${item.touched_at ? ` (${fmtTime(item.touched_at)} 터치)` : ''}`);
  }
  if (item.state === 'completed' && item.filled_qty) {
    notes.push(`체결 ${fmtQty(item.filled_qty)}주 · 평균 ${fmtPrice(item.filled_price, cur)}${item.filled_at ? ` (${fmtTime(item.filled_at)})` : ''}`);
  } else if (item.order_id && (item.state === 'ordered' || item.state === 'placing')) {
    notes.push(`주문 접수 ${item.ordered_at ? fmtTime(item.ordered_at) : ''} — 체결되면 3단계 매도 감시로 넘어갑니다`);
  }
  notes.push(`반등 확인 ${item.rebound_text} · 추격 상한 ${item.ceiling_text}`
    + (item.limit_offset_text ? ` · 지정가 ${item.limit_offset_text}` : '')
    + (item.limit_timeout_sec ? ` · 미체결 ${item.limit_timeout_sec}초 취소` : ''));
  card.appendChild(dipSmall(notes.join(' · ')));
  if (item.error) card.appendChild(dipSmall(String(item.error), 'is-warn'));
  return card;
}

function dipField(label, unit, cls, value, name) {
  const row = document.createElement('label');
  row.className = 'kis-field dip-field';
  const text = document.createElement('span');
  text.className = 'kis-label';
  text.textContent = label;
  const small = document.createElement('small');
  small.textContent = `(${unit})`;
  text.appendChild(small);
  const box = document.createElement('span');
  box.className = 'kis-input';
  const input = document.createElement('input');
  input.className = cls;
  input.type = 'text';
  input.inputMode = 'decimal';
  input.autocomplete = 'off';
  input.value = value || '';
  input.placeholder = '0.00';
  input.setAttribute('aria-label', `${name} ${label} 입력`);
  input.addEventListener('input', () => {
    const symbol = row.closest('.dip-card').dataset.symbol;
    dipDirty.add(symbol);
    setDipAlert(symbol, '');          // 값을 고치기 시작하면 강조 안내를 지운다
  });
  // 입력칸에서 손을 떼었을 때 서버 값과 같아졌으면 '수정 중' 표시를 풀어 10초 갱신을 다시 켠다
  input.addEventListener('blur', () => {
    const card = row.closest('.dip-card');
    if (!card) return;
    const symbol = card.dataset.symbol;
    if (!dipDirty.has(symbol)) return;
    const item = (dipItems || []).find((i) => i.symbol === symbol) || {};
    const t = card.querySelector('.dip-target');
    const b = card.querySelector('.dip-budget');
    const same = String(t ? t.value : '').trim() === String(item.target_text || '')
      && String(b ? b.value : '').trim() === String(item.budget_text || '');
    if (same) {
      dipDirty.delete(symbol);
      renderDip();
    }
  });
  const unitNode = document.createElement('span');
  unitNode.className = 'kis-unit';
  unitNode.textContent = unit;
  box.append(input, unitNode);
  row.append(text, box);
  return row;
}

async function confirmIfRunning(item, title, body, okLabel) {
  const bot = (bots || []).find((b) => b.id === 'toss');
  if (!bot || bot.state !== 'running') return true;
  return askConfirm(title, body, okLabel);
}

async function postDip(item, body, btn, busyText) {
  dipSaving = item.symbol;
  if (btn) {
    btn.disabled = true;
    btn.textContent = busyText || '저장 중…';
  }
  setDipMsg('');
  try {
    const res = await apiFetch('/api/toss/dip-buy/' + encodeURIComponent(item.symbol),
      { method: 'POST', body });
    dipDirty.delete(item.symbol);
    dipSaving = '';
    toast((res && res.message) || '저장했습니다.');
    const notes = (res && res.notes) || [];
    if (notes.length) setDipMsg(notes.join(' '));
    await loadDip({ silent: true });
    return true;
  } catch (err) {
    const message = (err && err.message) || '저장하지 못했습니다.';
    setDipMsg(message);
    toast(message);
    return false;
  } finally {
    dipSaving = '';
    if (btn) {
      btn.disabled = false;
      btn.textContent = btn.classList.contains('dip-save') ? '저장'
        : (btn.classList.contains('dip-off') ? '설정 지우기' : '다시 대기');
    }
  }
}

/* 카드 안 강조 안내 — 비었거나 0 인 입력칸을 알려 준다(값을 고치면 지운다) */
function setDipAlert(symbol, message) {
  if (!symbol) return;
  if (message) dipAlerts.set(symbol, message);
  else dipAlerts.delete(symbol);
  const card = els.dipGrid
    && els.dipGrid.querySelector(`.dip-card[data-symbol="${symbol}"]`);
  const el = card && card.querySelector('.dip-alert');
  if (!el) return;
  el.hidden = !message;
  el.textContent = message || '';
}

/* 입력칸 값 검사 — 저장과 스위치 켜기가 같은 규칙을 본다.
   모자란 값을 만나면 그 칸에 포커스를 주고, 카드 안에 무엇을 넣어야 하는지 알린다. */
function dipValidate(card) {
  const tIn = card && card.querySelector('.dip-target');
  const bIn = card && card.querySelector('.dip-budget');
  const rawTarget = String((tIn && tIn.value) || '').trim().replace(/,/g, '');
  const rawBudget = String((bIn && bIn.value) || '').trim().replace(/,/g, '');
  const target = Number(rawTarget);
  const budget = Number(rawBudget);
  const targetOk = Boolean(rawTarget) && Number.isFinite(target) && target > 0;
  const budgetOk = Boolean(rawBudget) && Number.isFinite(budget) && budget > 0;
  if (!targetOk || !budgetOk) {
    const what = !targetOk && !budgetOk ? 'both' : (targetOk ? 'budget' : 'target');
    return {
      ok: false,
      focus: targetOk ? bIn : tIn,
      message: what === 'both'
        ? '목표 저점($)과 매수 금액($)을 먼저 입력한 뒤 저장하거나 켜 주세요.'
        : (what === 'target'
          ? '목표 저점($)을 먼저 입력한 뒤 저장하거나 켜 주세요.'
          : '매수 금액($)을 먼저 입력한 뒤 저장하거나 켜 주세요.'),
    };
  }
  const pLo = Number(dipLimits.price_min);
  const pHi = Number(dipLimits.price_max);
  if (target < pLo || target > pHi) {
    return {
      ok: false, focus: tIn,
      message: `목표 저점은 $${pLo} ~ $${pHi.toLocaleString('ko-KR')} 사이에서 정할 수 있습니다.`,
    };
  }
  const bLo = Number(dipLimits.budget_min);
  const bHi = Number(dipLimits.budget_max);
  if (budget < bLo || budget > bHi) {
    return {
      ok: false, focus: bIn,
      message: `매수 금액은 $${bLo} ~ $${bHi.toLocaleString('ko-KR')} 사이에서 정할 수 있습니다.`,
    };
  }
  return { ok: true, target, budget };
}

async function saveDip(item, card, btn) {
  if (dipSaving) return;
  const check = dipValidate(card);
  if (!check.ok) {
    setDipAlert(item.symbol, check.message);
    toast(check.message);
    if (check.focus) check.focus.focus();
    return;
  }
  const { target, budget } = check;
  const ok = await confirmIfRunning(
    item,
    `${item.name || item.symbol} 저점 매수 저장`,
    `목표 저점 $${target} · 매수 금액 $${budget} 로 저장합니다. `
      + '지금 토스 봇이 실행 중이라 잠시 멈췄다 다시 켜서 바로 반영합니다. 진행할까요?',
    '저장·재시작',
  );
  if (!ok) return;
  setDipAlert(item.symbol, '');
  await postDip(item, { target_price: target, budget }, btn, '저장 중…');
}

async function toggleDip(item, input, swText, tIn, bIn, noteEl) {
  const put = (on) => {
    input.checked = on;
    swText.textContent = on ? '켜짐' : '꺼짐';
    input.setAttribute('aria-checked', String(on));
  };
  if (dipSaving) {
    put(!input.checked);
    return;
  }
  // 카드 안 안내 영역(noteEl)에 바로 쓰고, 다시 그려도 남도록 심볼별로도 기억한다
  const showAlert = (message) => {
    if (noteEl) {
      noteEl.hidden = !message;
      noteEl.textContent = message || '';
    }
    setDipAlert(item.symbol, message);
  };
  const on = Boolean(input.checked);
  if (!on) {
    showAlert('');
  }
  if (on && !item.in_targets) {
    // 아직 설정이 없는 종목 — 카드에 숫자가 이미 들어 있으면 저장과 켜기를 한 번에 한다.
    const check = dipValidate(tIn && tIn.closest('.dip-card'));
    if (!check.ok) {
      put(false);
      showAlert(check.message);
      toast(check.message);
      if (check.focus) check.focus.focus();
      return;
    }
    const name = item.name || item.symbol;
    const okSave = await confirmIfRunning(
      item,
      `${name} 저점 매수 저장·켜기`,
      `목표 저점 $${check.target} · 매수 금액 $${check.budget} 로 저장하고 감시를 켭니다. `
        + '지금 토스 봇이 실행 중이라 잠시 멈췄다 다시 켜서 바로 반영합니다. 진행할까요?',
      '저장·켜기',
    );
    if (!okSave) {
      put(false);
      return;
    }
    showAlert('');
    const saved = await postDip(item, { target_price: check.target, budget: check.budget }, null, '');
    if (!saved) put(false);
    return;
  }
  const name = item.name || item.symbol;
  const ok = await confirmIfRunning(
    item,
    `${name} 저점 매수 ${on ? '켜기' : '끄기'}`,
    on
      ? '저장해 둔 목표 저점·매수 금액 그대로 다시 감시합니다. 지금 토스 봇이 실행 중이라 '
        + '잠시 멈췄다 다시 켜서 바로 반영합니다. 진행할까요?'
      : '이 종목만 봇 감시에서 뺍니다. 목표 저점·매수 금액은 지우지 않아 다시 켜면 그대로 '
        + '돌아옵니다. 진행할까요?',
    on ? '켜기' : '끄기',
  );
  if (!ok) {
    put(!on);
    return;
  }
  showAlert('');
  const saved = await postDip(item, { paused: !on }, null, '');
  if (!saved) put(!on);
}

async function disableDip(item, btn) {
  if (dipSaving) return;
  const ok = await confirmIfRunning(
    item,
    `${item.name || item.symbol} 저점 매수 해제`,
    '이 종목의 목표 저점·매수 금액을 지워 저점 자동매수를 끕니다. '
      + '이미 접수된 매수 주문은 그대로 두고 봇이 계속 감시합니다. 진행할까요?',
    '해제',
  );
  if (!ok) return;
  await postDip(item, { target_price: 0 }, btn, '해제 중…');
}

async function resetDip(item, btn) {
  if (dipSaving) return;
  const ok = await confirmIfRunning(
    item,
    `${item.name || item.symbol} 다시 대기`,
    '터치·최저가 기록을 지워 처음부터 다시 봅니다(목표 저점·매수 금액은 그대로). '
      + '1회 매수가 끝난 종목을 다시 사고 싶을 때 누르세요. 진행할까요?',
    '다시 대기',
  );
  if (!ok) return;
  await postDip(item, { reset: true }, btn, '되돌리는 중…');
}

/* ── ⚙️ 전체 봇 세부 수치 설정 그리기 ──────────────────────── */
function cfgNum(value) {
  const n = Number(value);
  return Number.isFinite(n) ? String(Math.round(n * 100) / 100) : String(value);
}

function cfgRangeText(f) {
  if (f.kind === 'bool') return '켜기 · 끄기';
  const unit = f.unit || '';
  if (String(f.kind || '').startsWith('pct')) {
    return `${cfgNum(f.min)}% ~ ${cfgNum(f.max)}%`;
  }
  return `${Number(f.min).toLocaleString('ko-KR')} ~ ${Number(f.max).toLocaleString('ko-KR')}${unit}`;
}

/* 음수 전용 칸(손절 -15% ~ -1%, 매수 지정가 할인 -3% ~ 0% 등)인지.
   안드로이드 숫자 키패드에는 `-` 키가 없어서, 이런 칸은 양수만 쳐도 부호를 맞춰 준다. */
function cfgNegOnly(f) {
  const lo = Number(f.min);
  const hi = Number(f.max);
  return Number.isFinite(lo) && Number.isFinite(hi) && lo < 0 && hi <= 0;
}

function cfgAllowsNeg(f) {
  return Number.isFinite(Number(f.min)) && Number(f.min) < 0;
}

/* 입력칸의 부호를 저장 가능한 모양으로 맞춘다 — 음수 전용 칸에 8 을 넣으면 -8 로.
   0 은 그대로 둔다(0 이 범위에 드는 칸은 0 그대로, 아니면 저장할 때 범위 안내). */
function cfgFixSign(input) {
  if (!input) return '';
  let raw = String(input.value).trim();
  const ascii = cfgSignText(raw);
  if (ascii !== raw) {
    raw = ascii;
    input.value = ascii;
  }
  if (!raw || input.dataset.negOnly !== '1') return raw;
  const num = Number(raw);
  if (!Number.isFinite(num) || num <= 0) return raw;
  const fixed = cfgNum(-num);
  input.value = fixed;
  return fixed;
}

function cfgSignText(value) {
  const text = String(value).trim();
  return text.startsWith('−') ? '-' + text.slice(1) : text;   // 전각 마이너스도 받아 준다
}

/* ± 버튼 — 부호를 바꾼다. 음수 전용 칸에서 이미 음수면 그대로 두고 이유를 알린다
   (양수로 바꾸면 범위 밖이라 저장이 막히기 때문). */
function cfgFlipSign(input, field) {
  if (!input) return;
  const raw = cfgSignText(input.value);
  const num = Number(raw);
  const lo = Number(input.dataset.min);
  const hi = Number(input.dataset.max);
  const clamp = (v) => {
    if (Number.isFinite(lo) && v < lo) return lo;
    if (Number.isFinite(hi) && v > hi) return hi;
    return v;
  };
  let next;
  if (!raw || !Number.isFinite(num) || num === 0) {
    next = clamp(-(Math.abs(Number(input.step)) || 0.1));
  } else if (num > 0) {
    next = clamp(-num);
  } else if (Number.isFinite(hi) && hi > 0) {
    next = clamp(-num);
  } else {
    toast(`${(field && field.label) || '이 항목'}은 − 값만 넣을 수 있습니다.`);
    input.focus();
    return;
  }
  input.value = cfgNum(next);
  input.focus();
}

/* 켜기/끄기 스위치 (kind === 'bool') — 숫자 칸 대신 미끄럼 스위치 하나.
   토스 '양자주 자동 재매수' 처럼 실제 주문이 나가는 스위치도 여기다. */
function renderCfgSwitch(bot, f) {
  const id = `cfg-${bot.id}-${f.key}`;
  const on = Number(f.value) >= 0.5;
  const row = document.createElement('div');
  row.className = 'cfg-field cfg-field-switch';

  const label = document.createElement('label');
  label.className = 'cfg-label';
  label.setAttribute('for', id);
  const name = document.createElement('span');
  name.className = 'cfg-name';
  name.textContent = f.label;
  const range = document.createElement('span');
  range.className = 'cfg-range';
  range.textContent = cfgRangeText(f);
  label.append(name, range);

  const box = document.createElement('div');
  box.className = 'cfg-switch-box' + (on ? ' is-on' : '');
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.id = id;
  input.className = 'cfg-input-el cfg-switch';
  input.checked = on;
  input.setAttribute('role', 'switch');
  input.setAttribute('aria-checked', String(on));
  input.setAttribute('aria-label', f.label);
  input.dataset.key = f.key;
  input.dataset.label = f.label;
  input.dataset.kind = 'bool';
  const text = document.createElement('span');
  text.className = 'cfg-switch-text';
  text.textContent = on ? '켜짐' : '꺼짐';
  const sync = () => {
    const now = Boolean(input.checked);
    input.setAttribute('aria-checked', String(now));
    box.classList.toggle('is-on', now);
    text.textContent = now ? '켜짐' : '꺼짐';
  };
  input.addEventListener('change', sync);
  box.append(input, text);
  row.append(label, box);

  if (f.note) {
    const note = document.createElement('p');
    note.className = 'cfg-note';
    note.textContent = f.note;
    row.appendChild(note);
  }
  return row;
}

function renderCfgField(bot, f) {
  if (f.kind === 'bool') return renderCfgSwitch(bot, f);
  const row = document.createElement('div');
  row.className = 'cfg-field';
  const id = `cfg-${bot.id}-${f.key}`;
  const label = document.createElement('label');
  label.className = 'cfg-label';
  label.setAttribute('for', id);
  const name = document.createElement('span');
  name.className = 'cfg-name';
  name.textContent = f.label;
  const range = document.createElement('span');
  range.className = 'cfg-range';
  range.textContent = cfgRangeText(f);
  label.append(name, range);

  const box = document.createElement('div');
  box.className = 'cfg-input';
  const negOnly = cfgNegOnly(f);
  const negOk = cfgAllowsNeg(f);
  const input = document.createElement('input');
  input.id = id;
  // 안드로이드 숫자 키패드(− 키 없음)에서도 손절 같은 음수 칸을 고칠 수 있게
  // 음수 범위 칸은 숫자 키패드(text+decimal)로 두고 `-`·`.`·전각 마이너스를 받는다.
  input.type = negOk ? 'text' : 'number';
  input.className = 'cfg-input-el';
  input.inputMode = String(f.kind || '').startsWith('pct') || negOk ? 'decimal' : 'numeric';
  input.step = String(f.step || 1);
  input.min = String(f.min);
  input.max = String(f.max);
  input.autocomplete = 'off';
  input.value = f.text !== undefined ? f.text : cfgNum(f.value);
  input.dataset.key = f.key;
  input.dataset.label = f.label;
  input.dataset.min = String(f.min);
  input.dataset.max = String(f.max);
  if (negOnly) input.dataset.negOnly = '1';
  if (negOk) {
    input.setAttribute('inputmode', 'decimal');
  }
  const unit = document.createElement('span');
  unit.className = 'cfg-unit';
  unit.textContent = f.unit || '';
  if (negOk) {
    const sign = document.createElement('button');
    sign.type = 'button';
    sign.className = 'cfg-sign';
    sign.textContent = '±';
    sign.setAttribute('aria-label', `${f.label} 부호 바꾸기 (양수로 넣어도 −로 맞춰 집니다)`);
    sign.title = negOnly
      ? '양수로 넣어도 저장할 때 −로 맞춰 줍니다'
      : '부호 바꾸기 (−/+). 키보드에 − 키가 없어도 됩니다';
    sign.addEventListener('click', () => cfgFlipSign(input, f));
    box.append(sign);
  }
  box.append(input, unit);
  input.addEventListener('blur', () => cfgFixSign(input));
  input.addEventListener('change', () => cfgFixSign(input));
  row.append(label, box);

  if (f.note) {
    const note = document.createElement('p');
    note.className = 'cfg-note';
    note.textContent = f.note;
    row.appendChild(note);
  }
  return row;
}

function renderCfgBot(bot) {
  const wrap = document.createElement('details');
  wrap.className = 'cfg-bot' + (bot.error ? ' has-error' : '');
  wrap.dataset.id = bot.id;
  wrap.open = cfgOpen.has(bot.id);

  const sum = document.createElement('summary');
  const name = document.createElement('span');
  name.className = 'cfg-bot-name';
  name.textContent = `${bot.flag || ''} ${bot.name}`.trim();
  const state = document.createElement('span');
  state.className = 'cfg-bot-state' + (bot.active ? ' is-live' : '');
  state.textContent = bot.active ? '실행 중' : '중지';
  const brief = document.createElement('span');
  brief.className = 'cfg-bot-brief';
  brief.textContent = bot.error
    ? '설정을 읽지 못했습니다'
    : (bot.summary || `${bot.field_count || 0}개 항목`);
  const chevron = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  chevron.setAttribute('viewBox', '0 0 24 24');
  chevron.setAttribute('width', '14');
  chevron.setAttribute('height', '14');
  chevron.setAttribute('fill', 'none');
  chevron.setAttribute('stroke', 'currentColor');
  chevron.setAttribute('stroke-width', '2.4');
  chevron.setAttribute('stroke-linecap', 'round');
  chevron.setAttribute('stroke-linejoin', 'round');
  chevron.setAttribute('aria-hidden', 'true');
  chevron.innerHTML = '<path d="M6 9l6 6 6-6"/>';
  sum.append(name, state, brief, chevron);
  wrap.appendChild(sum);
  wrap.addEventListener('toggle', () => {
    if (wrap.open) cfgOpen.add(bot.id);
    else cfgOpen.delete(bot.id);
  });

  if (bot.error) {
    const note = document.createElement('p');
    note.className = 'cfg-note';
    note.textContent = bot.error;
    wrap.appendChild(note);
    return wrap;
  }

  const body = document.createElement('div');
  body.className = 'cfg-body';
  for (const group of bot.groups || []) {
    const section = document.createElement('section');
    section.className = 'cfg-group';
    const title = document.createElement('h4');
    title.textContent = group.title;
    section.appendChild(title);
    for (const f of group.fields || []) section.appendChild(renderCfgField(bot, f));
    body.appendChild(section);
  }

  const actions = document.createElement('div');
  actions.className = 'cfg-actions';
  const save = document.createElement('button');
  save.type = 'button';
  save.className = 'cfg-save';
  save.textContent = '저장';
  save.setAttribute('aria-label', `${bot.name} 설정 저장`);
  const hint = document.createElement('span');
  hint.className = 'cfg-hint';
  hint.textContent = bot.active
    ? '지금 실행 중 — 저장하면 봇을 재시작해 바로 반영'
    : '봇이 꺼져 있어 다음 기동 때 반영';
  save.addEventListener('click', () => saveCfgBot(bot, body, save));
  actions.append(save, hint);
  body.appendChild(actions);
  wrap.appendChild(body);
  return wrap;
}

function renderConfigs() {
  const list = cfgBots || [];
  if (els.configCount) {
    const fields = list.reduce((sum, b) => sum + (b.field_count || 0), 0);
    els.configCount.textContent = list.length ? `${list.length}개 봇 · ${fields}개 항목` : '—';
  }
  if (!els.configList) return;
  if (!list.length) {
    const empty = document.createElement('p');
    empty.className = 'muted cfg-empty';
    empty.textContent = cfgError || '봇 설정을 불러오는 중…';
    els.configList.replaceChildren(empty);
    return;
  }
  const frag = document.createDocumentFragment();
  for (const bot of list) frag.appendChild(renderCfgBot(bot));
  els.configList.replaceChildren(frag);
}

async function saveCfgBot(bot, body, saveBtn) {
  if (!bot || !body || saveBtn.disabled) return;
  const inputs = Array.from(body.querySelectorAll('.cfg-input-el'));
  const values = {};
  for (const input of inputs) {
    // 켜기/끄기 스위치는 참·거짓을 그대로 보낸다(서버 bot_configs 가 bool 로 받는다).
    if (input.dataset.kind === 'bool') {
      values[input.dataset.key] = Boolean(input.checked);
      continue;
    }
    // 음수 전용 손절 칸에 양수만(8 · 4.5) 쳐도 저장 전에 부호를 맞춘다 (안드로이드 − 키 없음).
    const raw = cfgFixSign(input);
    const num = Number(raw);
    if (!raw || !Number.isFinite(num)) {
      toast(`${input.dataset.label} 값을 숫자로 넣어 주세요.`);
      input.focus();
      return;
    }
    const lo = Number(input.dataset.min !== undefined ? input.dataset.min : input.min);
    const hi = Number(input.dataset.max !== undefined ? input.dataset.max : input.max);
    if (num < lo - 1e-9 || num > hi + 1e-9) {
      toast(`안내된 범위를 벗어났습니다 — ${input.dataset.label} (${cfgNum(lo)} ~ ${cfgNum(hi)})`);
      input.focus();
      return;
    }
    values[input.dataset.key] = num;
  }
  if (!Object.keys(values).length) return;
  if (bot.active) {
    const ok = await askConfirm(
      `${bot.name} 설정 저장`,
      '지금 봇이 실행 중입니다. 저장하면 .env 를 바꾸고 봇을 재시작해 바로 반영합니다. 진행할까요?',
      '저장·재시작',
    );
    if (!ok) return;
  }
  saveBtn.disabled = true;
  saveBtn.textContent = '저장 중…';
  setConfigMsg('');
  try {
    const res = await apiFetch('/api/bot-configs', {
      method: 'POST',
      body: { bot: bot.id, values },
    });
    if (res && res.bot) {
      cfgBots = (cfgBots || []).map((b) => (b.id === res.bot.id ? res.bot : b));
      cfgSig = '';
      renderConfigs();
    }
    toast((res && res.message) || '저장했습니다.');
    await loadBots({ silent: true });
  } catch (err) {
    const message = (err && err.message) || '저장하지 못했습니다.';
    setConfigMsg(message);
    toast(message);
  } finally {
    saveBtn.disabled = false;
    saveBtn.textContent = '저장';
  }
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
      // 상태를 서버 기준으로 다시 그린다(장중·시각 표시는 마지막 응답 그대로)
      render(lastData
        ? { ...lastData, bots }
        : { bots, now: new Date().toISOString(), market_window: false });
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
  const n = (lastData && lastData.bots ? lastData.bots.length : bots.length) || 0;
  const ok = await askConfirm('전체 일괄 중지', `봇 ${n}개를 모두 정지합니까? 진행할까요?`, '전체 중지');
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
  if (els.tossRefreshBtn) els.tossRefreshBtn.addEventListener('click', () => loadToss());
  if (els.dipRefreshBtn) els.dipRefreshBtn.addEventListener('click', () => loadDip());
  if (els.kisRefreshBtn) els.kisRefreshBtn.addEventListener('click', () => loadKis());
  if (els.tabBots) els.tabBots.addEventListener('click', () => selectTab('bots'));
  if (els.tabKis) els.tabKis.addEventListener('click', () => selectTab('kis'));
  if (els.tabToss) els.tabToss.addEventListener('click', () => selectTab('toss'));
  if (els.stopAllBtn) els.stopAllBtn.addEventListener('click', onStopAll);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && auth && auth.currentUser) {
      loadBots({ silent: true });
      if (activeTab === 'toss') {
        loadToss({ silent: true });
        loadDip({ silent: true });
      }
      if (activeTab === 'kis') loadKis({ silent: true });
    }
  });
  window.addEventListener('keydown', (e) => {
    const t = e.target;
    const typing = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);
    if (!typing && (e.key === 'r' || e.key === 'R')) {
      if (activeTab === 'toss') {
        loadToss();
        loadDip();
      } else if (activeTab === 'kis') loadKis();
      else loadBots();
    }
    if (!typing && (e.key === 't' || e.key === 'T')) els.themeBtn && els.themeBtn.click();
  });
  initAuth();
  // Firebase 응답이 아주 늦거나 실패하면 로그인 화면으로 되돌린다
  setTimeout(() => {
    if (!authReady && els.loading && !els.loading.hidden) show('gate');
  }, 4000);
}

boot();
