/* ==========================================================================
   store.js — 관심종목 · 메모 · 설정 저장소
   --------------------------------------------------------------------------
   기본은 localStorage. Firestore로 바꾸고 싶을 때는 같은 인터페이스의
   어댑터를 만들어 Store.setAdapter()로 갈아끼우면 UI 코드는 그대로 둘 수 있다.

   데이터 모델
     {
       version: 1,
       watchlist: [ { symbol: 'AAPL', addedAt: '2026-11-28T...' } ],
       memos:     { 'AAPL': { text: '...', updatedAt: '...' } },
       settings:  { selected, range, interval, ma: {5:true,20:true,60:true} }
     }
   ========================================================================== */
(function (global) {
  'use strict';

  const KEY = 'sajong.v1';
  const MAX_MEMO = 5000;

  const defaultState = () => ({
    version: 1,
    watchlist: [],
    memos: {},
    settings: {},
  });

  /* ---------------- localStorage 어댑터 (기본) ---------------- */
  const LocalAdapter = {
    name: 'local',
    load() {
      try {
        const raw = localStorage.getItem(KEY);
        if (!raw) return defaultState();
        const parsed = JSON.parse(raw);
        return normalize(parsed);
      } catch (e) {
        console.warn('저장된 데이터를 읽지 못했습니다.', e);
        return defaultState();
      }
    },
    save(state) {
      try {
        localStorage.setItem(KEY, JSON.stringify(state));
        return true;
      } catch (e) {
        console.warn('저장에 실패했습니다. (용량 초과?)', e);
        return false;
      }
    },
  };

  /* ---------------- Firestore 어댑터 (선택, 뼈대) ----------------
     사용 방법
       1. config.js 의 firebase.enabled = true, config 값 채우기
       2. index.html 에 Firebase SDK(compat) 스크립트 추가
       3. 로그인 후 아래 init 에서 uid를 확정하고, load/save 를 아래 주석의
          문서 구조에 맞춰 구현한 뒤 Store.setAdapter(FirestoreAdapter) 호출

     문서 구조
       users/{uid}                    { watchlist: [...], settings: {...}, updatedAt }
       users/{uid}/memos/{symbol}     { text, updatedAt }
  ------------------------------------------------------------------ */
  const FirestoreAdapter = {
    name: 'firestore',
    db: null,
    uid: null,
    async init(firebaseApp) {
      if (!global.firebase || !global.firebase.firestore) {
        throw new Error('Firebase SDK가 로드되지 않았습니다.');
      }
      this.db = firebaseApp.firestore();
      const cred = await firebaseApp.auth().signInAnonymously();
      this.uid = cred.user.uid;
      return this;
    },
    async load() {
      const ref = this.db.collection('users').doc(this.uid);
      const snap = await ref.get();
      const data = snap.exists ? snap.data() : {};
      const memos = {};
      const memoSnap = await ref.collection('memos').get();
      memoSnap.forEach((doc) => {
        memos[doc.id] = doc.data();
      });
      return normalize({ ...data, memos });
    },
    async save(state) {
      const ref = this.db.collection('users').doc(this.uid);
      await ref.set(
        {
          watchlist: state.watchlist,
          settings: state.settings,
          updatedAt: new Date().toISOString(),
        },
        { merge: true }
      );
      // 메모는 종목 문서로 나누어 저장 (동시 편집 충돌 최소화)
      const batch = this.db.batch();
      Object.keys(state.memos).forEach((symbol) => {
        batch.set(ref.collection('memos').doc(symbol), state.memos[symbol], { merge: true });
      });
      await batch.commit();
      return true;
    },
  };

  function normalize(input) {
    const state = defaultState();
    if (!input || typeof input !== 'object') return state;
    if (Array.isArray(input.watchlist)) {
      const seen = new Set();
      state.watchlist = input.watchlist
        .map((w) => (typeof w === 'string' ? { symbol: w, addedAt: null } : w))
        .filter((w) => w && w.symbol && !seen.has(String(w.symbol).toUpperCase()) && seen.add(String(w.symbol).toUpperCase()))
        .map((w) => ({ symbol: String(w.symbol).toUpperCase(), addedAt: w.addedAt || null }));
    }
    if (input.memos && typeof input.memos === 'object') {
      Object.keys(input.memos).forEach((k) => {
        const m = input.memos[k];
        if (!m) return;
        state.memos[String(k).toUpperCase()] = {
          text: typeof m === 'string' ? m : String(m.text || ''),
          updatedAt: (m && m.updatedAt) || null,
        };
      });
    }
    if (input.settings && typeof input.settings === 'object') state.settings = input.settings;
    return state;
  }

  const Store = {
    state: defaultState(),
    adapter: LocalAdapter,
    _saveTimer: null,

    init() {
      this.state = this.adapter.load();
      return this.state;
    },

    /** 어댑터 교체 (Firestore 등). 비동기 로드 후 반환 */
    async setAdapter(adapter) {
      this.adapter = adapter;
      this.state = normalize(await adapter.load());
      return this.state;
    },

    /** 즉시 저장 (어댑터가 비동기여도 UI는 기다리지 않음) */
    flush() {
      clearTimeout(this._saveTimer);
      this._saveTimer = null;
      const result = this.adapter.save(this.state);
      if (result && typeof result.catch === 'function') result.catch((e) => console.warn('저장 실패', e));
      return result;
    },

    /** 잦은 저장을 묶어서 (메모 입력 등) */
    saveSoon(delay) {
      clearTimeout(this._saveTimer);
      this._saveTimer = setTimeout(() => this.flush(), delay || 400);
    },

    /* ---- 관심종목 ---- */
    get watchlist() {
      return this.state.watchlist;
    },
    has(symbol) {
      return this.state.watchlist.some((w) => w.symbol === String(symbol).toUpperCase());
    },
    add(symbol) {
      const s = String(symbol).toUpperCase();
      if (!s || this.has(s)) return false;
      this.state.watchlist.push({ symbol: s, addedAt: new Date().toISOString() });
      this.flush();
      return true;
    },
    remove(symbol) {
      const s = String(symbol).toUpperCase();
      const idx = this.state.watchlist.findIndex((w) => w.symbol === s);
      if (idx < 0) return null;
      const [removed] = this.state.watchlist.splice(idx, 1);
      this.flush();
      return removed;
    },
    restore(item, index) {
      if (!item) return;
      const at = Math.min(index === undefined ? this.state.watchlist.length : index, this.state.watchlist.length);
      this.state.watchlist.splice(at, 0, item);
      this.flush();
    },
    seed(symbols) {
      let changed = false;
      (symbols || []).forEach((s) => {
        if (!this.has(s)) {
          this.state.watchlist.push({ symbol: String(s).toUpperCase(), addedAt: new Date().toISOString() });
          changed = true;
        }
      });
      if (changed) this.flush();
    },

    /* ---- 메모 ---- */
    getMemo(symbol) {
      const m = this.state.memos[String(symbol).toUpperCase()];
      return m ? m.text : '';
    },
    getMemoMeta(symbol) {
      const m = this.state.memos[String(symbol).toUpperCase()];
      return m ? { length: (m.text || '').length, updatedAt: m.updatedAt } : { length: 0, updatedAt: null };
    },
    setMemo(symbol, text) {
      const s = String(symbol).toUpperCase();
      const value = String(text || '').slice(0, MAX_MEMO);
      if (!value.trim()) {
        if (this.state.memos[s]) {
          delete this.state.memos[s];
          this.flush();
        }
        return null;
      }
      const updatedAt = new Date().toISOString();
      this.state.memos[s] = { text: value, updatedAt };
      this.saveSoon(500);
      return updatedAt;
    },
    hasMemo(symbol) {
      const m = this.state.memos[String(symbol).toUpperCase()];
      return !!(m && m.text && m.text.trim());
    },

    /* ---- 설정 ---- */
    setting(key, fallback) {
      const v = this.state.settings[key];
      return v === undefined || v === null ? fallback : v;
    },
    setSetting(key, value) {
      this.state.settings[key] = value;
      this.saveSoon(300);
    },

    /* ---- 백업 ---- */
    exportAll() {
      return {
        app: 'stock-dashboard',
        version: 1,
        exportedAt: new Date().toISOString(),
        watchlist: this.state.watchlist,
        memos: this.state.memos,
        settings: this.state.settings,
      };
    },
    importAll(data, mode) {
      if (!data || typeof data !== 'object') throw new Error('형식이 올바르지 않습니다.');
      const incoming = normalize(data);
      if (mode === 'replace') {
        this.state = incoming;
      } else {
        incoming.watchlist.forEach((w) => {
          if (!this.has(w.symbol)) this.state.watchlist.push(w);
        });
        Object.keys(incoming.memos).forEach((s) => {
          const cur = this.state.memos[s];
          const next = incoming.memos[s];
          if (!cur || String(next.updatedAt || '') > String(cur.updatedAt || '')) this.state.memos[s] = next;
        });
      }
      this.flush();
      return {
        watchlist: this.state.watchlist.length,
        memos: Object.keys(this.state.memos).length,
      };
    },
  };

  global.Store = Store;
  global.StoreAdapters = { LocalAdapter, FirestoreAdapter };
})(window);
