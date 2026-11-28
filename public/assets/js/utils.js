/* ==========================================================================
   utils.js — 서식/계산 유틸리티 (전역 네임스페이스: window.U)
   ========================================================================== */
(function (global) {
  'use strict';

  const KR_MARKETS = { KSE: '코스피', KOSDAQ: '코스닥', KOE: '코넥스' };

  function isKR(symbol) {
    return /\.(KS|KQ)$/i.test(String(symbol || ''));
  }

  function currencyOf(stock) {
    return (stock && stock.currency) || (isKR(stock && stock.symbol) ? 'KRW' : 'USD');
  }

  function marketLabel(stock) {
    if (!stock) return '—';
    const ex = String(stock.exchange || '').toUpperCase();
    if (stock.market === 'KR' || isKR(stock.symbol)) {
      if (ex.includes('KOSDAQ') || /\.KQ$/i.test(stock.symbol)) return '코스닥';
      return '코스피';
    }
    if (ex.includes('NASDAQ') || ex === 'NMS' || ex === 'NGM' || ex === 'NCM') return '나스닥';
    if (ex.includes('NYSE')) return '뉴욕';
    if (ex.includes('AMEX') || ex.includes('ARCA')) return '아멕스';
    return stock.exchange || '미국';
  }

  /* ---------- 숫자 서식 ---------- */
  function fmtNum(v, digits) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    const d = digits === undefined ? (Math.abs(v) >= 100 ? 0 : 2) : digits;
    return Number(v).toLocaleString('ko-KR', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function fmtPrice(v, currency) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    const abs = Math.abs(v);
    if (currency === 'KRW') {
      return Math.round(v).toLocaleString('ko-KR') + '원';
    }
    const d = abs >= 1000 ? 2 : abs >= 10 ? 2 : 3;
    return '$' + Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  /** 축/카드용 짧은 가격(단위 없이) */
  function fmtPriceShort(v, currency) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    if (currency === 'KRW') return Math.round(v).toLocaleString('ko-KR');
    const d = Math.abs(v) >= 10 ? 2 : 3;
    return Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  /** 시가총액: KRW → 조/억, USD → T/B/M */
  function fmtMarketCap(v, currency) {
    if (v === null || v === undefined || Number.isNaN(v) || v === 0) return '—';
    if (currency === 'KRW') {
      const jo = v / 1e12;
      if (jo >= 100) return fmtNum(jo, 0) + '조';
      if (jo >= 10) return fmtNum(jo, 1) + '조';
      if (jo >= 1) return fmtNum(jo, 2) + '조';
      const eok = v / 1e8;
      return fmtNum(eok, 0) + '억';
    }
    if (v >= 1e12) return '$' + fmtNum(v / 1e12, 2) + 'T';
    if (v >= 1e9) return '$' + fmtNum(v / 1e9, 1) + 'B';
    if (v >= 1e6) return '$' + fmtNum(v / 1e6, 1) + 'M';
    return '$' + fmtNum(v, 0);
  }

  function fmtVolume(v) {
    if (!v && v !== 0) return '—';
    if (v >= 1e12) return fmtNum(v / 1e12, 1) + '조주';
    if (v >= 1e8) return fmtNum(v / 1e8, 1) + '억주';
    if (v >= 1e4) return fmtNum(v / 1e4, v >= 1e6 ? 0 : 1) + '만주';
    return fmtNum(v, 0) + '주';
  }

  /** 차트 축용 짧은 거래량 표기 (축 폭을 일정하게 유지) */
  function fmtVolumeAxis(v) {
    if (!v) return '0';
    const a = Math.abs(v);
    if (a >= 1e12) return fmtNum(v / 1e12, 1) + '조';
    if (a >= 1e8) return fmtNum(v / 1e8, a >= 1e9 ? 0 : 1) + '억';
    if (a >= 1e4) return fmtNum(v / 1e4, 0) + '만';
    return fmtNum(v, 0);
  }

  function fmtPercent(v, withSign) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    const sign = withSign !== false && v > 0 ? '+' : '';
    return sign + fmtNum(v, Math.abs(v) >= 100 ? 1 : 2) + '%';
  }

  function fmtChange(v, currency) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    const sign = v > 0 ? '+' : v < 0 ? '−' : '';
    const abs = Math.abs(v);
    if (currency === 'KRW') return sign + Math.round(abs).toLocaleString('ko-KR') + '원';
    return sign + '$' + abs.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function dirClass(v) {
    if (v === null || v === undefined || Number.isNaN(v) || Number(v) === 0) return 'flat';
    return Number(v) > 0 ? 'up' : 'down';
  }

  function fmtRatio(v, suffix) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    return fmtNum(v, v >= 100 ? 0 : 2) + (suffix === undefined ? '배' : suffix);
  }

  /* ---------- 날짜 ---------- */
  function parseDate(s) {
    // 'YYYY-MM-DD' → UTC 자정 (차트 축/주봉 집계용, 시간대 흔들림 방지)
    const p = String(s).split('-').map(Number);
    return new Date(Date.UTC(p[0], (p[1] || 1) - 1, p[2] || 1));
  }

  function isoDate(d) {
    const y = d.getUTCFullYear();
    const m = String(d.getUTCMonth() + 1).padStart(2, '0');
    const day = String(d.getUTCDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  }

  function fmtDateTime(iso, opts) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    const o = opts || {};
    const date = d.toLocaleDateString('ko-KR', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' });
    if (o.dateOnly) return date.replace(/\./g, '.').replace(/\s/g, '');
    const time = d.toLocaleTimeString('ko-KR', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hour12: false });
    return `${date} ${time}`;
  }

  function fmtRelative(iso) {
    if (!iso) return '';
    const t = new Date(iso).getTime();
    if (Number.isNaN(t)) return '';
    const diff = Date.now() - t;
    const min = Math.floor(diff / 60000);
    if (min < 1) return '방금';
    if (min < 60) return min + '분 전';
    const hr = Math.floor(min / 60);
    if (hr < 24) return hr + '시간 전';
    const day = Math.floor(hr / 24);
    if (day < 30) return day + '일 전';
    return Math.floor(day / 30) + '개월 전';
  }

  /* ---------- 지표 ---------- */
  /** 단순이동평균: 입력과 같은 길이, 값이 없는 앞 구간은 null */
  function sma(values, period) {
    const out = new Array(values.length).fill(null);
    let sum = 0;
    for (let i = 0; i < values.length; i++) {
      const v = values[i];
      sum += v;
      if (i >= period) sum -= values[i - period];
      if (i >= period - 1) out[i] = sum / period;
    }
    return out;
  }

  /** Wilder 방식 RSI */
  function rsi(values, period) {
    const p = period || 14;
    const out = new Array(values.length).fill(null);
    if (values.length <= p) return out;
    let gain = 0;
    let loss = 0;
    for (let i = 1; i <= p; i++) {
      const d = values[i] - values[i - 1];
      if (d >= 0) gain += d;
      else loss -= d;
    }
    let avgGain = gain / p;
    let avgLoss = loss / p;
    out[p] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    for (let i = p + 1; i < values.length; i++) {
      const d = values[i] - values[i - 1];
      const g = d > 0 ? d : 0;
      const l = d < 0 ? -d : 0;
      avgGain = (avgGain * (p - 1) + g) / p;
      avgLoss = (avgLoss * (p - 1) + l) / p;
      out[i] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
    }
    return out;
  }

  /** 일봉 → 주봉 (월요일 시작 주 단위) */
  function toWeekly(candles) {
    if (!candles || !candles.length) return [];
    const out = [];
    let cur = null;
    let curKey = null;
    for (const c of candles) {
      const d = parseDate(c.t);
      const dow = (d.getUTCDay() + 6) % 7; // 월=0
      const monday = new Date(d.getTime() - dow * 86400000);
      const key = isoDate(monday);
      if (key !== curKey) {
        if (cur) out.push(cur);
        curKey = key;
        cur = { t: c.t, o: c.o, h: c.h, l: c.l, c: c.c, v: c.v || 0 };
      } else {
        cur.h = Math.max(cur.h, c.h);
        cur.l = Math.min(cur.l, c.l);
        cur.c = c.c;
        cur.v += c.v || 0;
        cur.t = c.t; // 마지막 거래일을 봉의 시간으로
      }
    }
    if (cur) out.push(cur);
    return out;
  }

  /* ---------- DOM ---------- */
  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const k in attrs) {
        const v = attrs[k];
        if (v === null || v === undefined) continue;
        if (k === 'class') node.className = v;
        else if (k === 'text') node.textContent = v;
        else if (k === 'html') node.innerHTML = v;
        else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2), v);
        else node.setAttribute(k, v);
      }
    }
    (children || []).forEach((c) => {
      if (c === null || c === undefined) return;
      node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    });
    return node;
  }

  function debounce(fn, wait) {
    let t;
    return function () {
      const args = arguments;
      const self = this;
      clearTimeout(t);
      t = setTimeout(() => fn.apply(self, args), wait);
    };
  }

  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  /** 관심종목 미니 스파크라인 (SVG 문자열) */
  function sparkline(candles, width, height, up) {
    const w = width || 58;
    const h = height || 22;
    if (!candles || candles.length < 2) return '';
    const slice = candles.slice(-30).map((c) => c.c);
    const min = Math.min.apply(null, slice);
    const max = Math.max.apply(null, slice);
    const span = max - min || 1;
    const pts = slice.map((v, i) => {
      const x = (i / (slice.length - 1)) * (w - 2) + 1;
      const y = h - 2 - ((v - min) / span) * (h - 4);
      return x.toFixed(1) + ',' + y.toFixed(1);
    }).join(' ');
    const color = up ? 'var(--up)' : 'var(--down)';
    return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">
      <polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" opacity="0.9"/></svg>`;
  }

  global.U = {
    isKR, currencyOf, marketLabel,
    fmtNum, fmtPrice, fmtPriceShort, fmtMarketCap, fmtVolume, fmtVolumeAxis, fmtPercent, fmtChange, fmtRatio, dirClass,
    parseDate, isoDate, fmtDateTime, fmtRelative,
    sma, rsi, toWeekly,
    el, debounce, escapeHtml, sparkline,
    KR_MARKETS,
  };
})(window);
