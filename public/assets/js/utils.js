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
    if (stock.market === 'COIN') return '빗썸';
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

  /** 축/카드용 짧은 가격(단위 없이). digits를 주면 그 자릿수까지(뒤 0은 생략) 표시한다. */
  function fmtPriceShort(v, currency, digits) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    if (digits !== null && digits !== undefined) {
      return Number(v).toLocaleString('ko-KR', { minimumFractionDigits: 0, maximumFractionDigits: Math.max(0, digits) });
    }
    if (currency === 'KRW') return Math.round(v).toLocaleString('ko-KR');
    const d = Math.abs(v) >= 10 ? 2 : 3;
    return Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  /** 코인 가격의 표시 소수 자릿수 (1원 미만은 4~6자리) */
  function coinDigits(v) {
    const a = Math.abs(Number(v) || 0);
    if (a >= 1000) return 0;
    if (a >= 100) return 1;
    if (a >= 10) return 2;
    if (a >= 1) return 3;
    if (a >= 0.1) return 4;
    if (a >= 0.01) return 5;
    return 6;
  }

  /** 코인 현재가 — 원화, 소수 자릿수 자동 */
  function fmtCoinPrice(v) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    const d = coinDigits(v);
    return Number(v).toLocaleString('ko-KR', { minimumFractionDigits: d, maximumFractionDigits: d }) + '원';
  }

  /** 24시간 거래대금(원화) — 조/억 */
  function fmtTradeValue(v) {
    if (v === null || v === undefined || Number.isNaN(v) || v === 0) return '—';
    const a = Math.abs(v);
    if (a >= 1e12) return fmtNum(v / 1e12, 2) + '조';
    if (a >= 1e11) return fmtNum(v / 1e8, 0) + '억';
    if (a >= 1e8) return fmtNum(v / 1e8, 1) + '억';
    if (a >= 1e4) return fmtNum(v / 1e4, 0) + '만';
    return fmtNum(v, 0) + '원';
  }

  /** 코인 수량 — 억/만/개 */
  function fmtCoinQty(v) {
    if (v === null || v === undefined || Number.isNaN(v) || v === 0) return '—';
    const a = Math.abs(v);
    if (a >= 1e8) return fmtNum(v / 1e8, a >= 1e9 ? 0 : 1) + '억';
    if (a >= 1e4) return fmtNum(v / 1e4, a >= 1e6 ? 0 : 1) + '만';
    if (a >= 1000) return fmtNum(v, 0);
    if (a >= 1) return fmtNum(v, 2);
    return fmtNum(v, 4);
  }

  /**
   * 변동성 돌파 매수 기준가 (래리 윌리엄스) — 오늘 시가 + (전일 고가 − 전일 저가) × K
   * @returns {{target:number, base:number, prevRange:number, k:number, price:number, broken:boolean, date:string, gapPercent:number}|null}
   */
  function volatilityTarget(candles, k) {
    const bars = (candles || []).filter((c) => c && Number.isFinite(Number(c.c)));
    if (bars.length < 2) return null;
    const today = bars[bars.length - 1];
    const prev = bars[bars.length - 2];
    const kk = k === null || k === undefined ? 0.5 : k;
    const prevRange = Number(prev.h) - Number(prev.l);
    const base = Number(today.o);
    if (!(prevRange > 0) || !Number.isFinite(base)) return null;
    const target = base + prevRange * kk;
    const price = Number(today.c);
    return {
      target,
      base,
      prevRange,
      k: kk,
      price,
      broken: price >= target,
      gapPercent: target ? ((price - target) / target) * 100 : null,
      date: today.t,
    };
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

  /* ---------- 참고용 매수·매도 신호 ----------
     · 매수(▲): 5일선이 20일선을 상향 돌파(골든크로스) 또는 RSI(14) 30 이하 → 30 위 회복
     · 매도(▼): 5일선이 20일선을 하향 이탈(데드크로스) 또는 RSI(14) 70 이상 → 70 아래 이탈
     · 같은 방향 신호가 너무 잦지 않도록 최근 SIGNAL_MIN_GAP봉 내 중복은 버린다.
     이 값은 정보 제공용 기술적 지표이며 투자 권유가 아니다. */
  const SIGNAL_MIN_GAP = 5;
  const SIGNAL_COLORS = { buy: '#f04452', sell: '#3182f6' };

  function maLayout(ma5, ma20) {
    if (ma5 == null || ma20 == null) return null;
    if (ma5 > ma20) return 'above';
    if (ma5 < ma20) return 'below';
    return 'equal';
  }

  function rsiZone(v) {
    if (v == null) return null;
    if (v >= 70) return 'over';
    if (v <= 30) return 'under';
    return 'neutral';
  }

  /**
   * 봉 배열에서 매수/매도 신호 이벤트와 차트 마커를 계산한다.
   * @param {Array} candles [{t,o,h,l,c,v}] — 일봉 또는 주봉
   * @param {{unit?:'d'|'w', minGap?:number, colors?:{buy:string, sell:string}}} opts
   * @returns {{events:Array, markers:Array, counts:{buy:number, sell:number}, minGap:number, unit:string}}
   */
  function computeSignals(candles, opts) {
    const o = opts || {};
    const unit = o.unit === 'w' ? 'w' : 'd';
    const unitKo = unit === 'w' ? '주' : '일';
    const gap = o.minGap == null ? SIGNAL_MIN_GAP : o.minGap;
    const colors = Object.assign({}, SIGNAL_COLORS, o.colors || {});
    const bars = (candles || []).filter((c) => c && Number.isFinite(Number(c.c)));
    const closes = bars.map((c) => Number(c.c));
    const ma5 = sma(closes, 5);
    const ma20 = sma(closes, 20);
    const rsiVals = rsi(closes, 14);

    const events = [];
    const counts = { buy: 0, sell: 0 };
    const lastAt = { buy: -Infinity, sell: -Infinity };

    for (let i = 1; i < bars.length; i++) {
      const buyReasons = [];
      const sellReasons = [];

      if (ma5[i] != null && ma20[i] != null && ma5[i - 1] != null && ma20[i - 1] != null) {
        if (ma5[i - 1] <= ma20[i - 1] && ma5[i] > ma20[i]) buyReasons.push(`5·20${unitKo} 골든크로스`);
        if (ma5[i - 1] >= ma20[i - 1] && ma5[i] < ma20[i]) sellReasons.push(`5·20${unitKo} 데드크로스`);
      }
      if (rsiVals[i] != null && rsiVals[i - 1] != null) {
        if (rsiVals[i - 1] <= 30 && rsiVals[i] > 30) buyReasons.push('RSI 30 반등');
        if (rsiVals[i - 1] >= 70 && rsiVals[i] < 70) sellReasons.push('RSI 70 이탈');
      }

      // 같은 봉에서 상반된 조건이 동시에 나오면 방향을 단정하지 않고 넘어간다.
      if (buyReasons.length && sellReasons.length) continue;
      const type = buyReasons.length ? 'buy' : sellReasons.length ? 'sell' : null;
      if (!type) continue;
      // 최근 gap봉 안의 같은 방향 중복 신호는 표시하지 않는다.
      if (i - lastAt[type] < gap) continue;
      lastAt[type] = i;
      counts[type]++;
      events.push({
        index: i,
        time: bars[i].t,
        type: type,
        reasons: type === 'buy' ? buyReasons : sellReasons,
        rsi: rsiVals[i],
        ma5: ma5[i],
        ma20: ma20[i],
      });
    }

    const markers = events.map((e) => ({
      time: e.time,
      position: e.type === 'buy' ? 'belowBar' : 'aboveBar',
      color: e.type === 'buy' ? colors.buy : colors.sell,
      shape: e.type === 'buy' ? 'arrowUp' : 'arrowDown',
      text: e.type === 'buy' ? '매수' : '매도',
    }));

    return { events, markers, counts, minGap: gap, unit };
  }

  /**
   * 최근 봉 기준 종합 신호 상태를 점수화한다.
   *  + 5일선 > 20일선, + 현재가 > 60일선, + RSI 30 이하(과매도) / − RSI 70 이상(과매수)
   * @returns {{level:'buy'|'neutral'|'sell', label:string, score:number, reason:string, ...}|null}
   */
  function signalState(candles, opts) {
    const o = opts || {};
    const unit = o.unit === 'w' ? 'w' : 'd';
    const unitKo = unit === 'w' ? '주' : '일';
    const list = (candles || []).filter((c) => c && Number.isFinite(Number(c.c)));
    if (!list.length) return null;

    const closes = list.map((c) => Number(c.c));
    const n = closes.length - 1;
    const price = closes[n];
    const ma5 = sma(closes, 5)[n];
    const ma20 = sma(closes, 20)[n];
    const ma60 = sma(closes, 60)[n];
    const rv = rsi(closes, 14)[n];

    let score = 0;
    const parts = [];

    const layout = maLayout(ma5, ma20);
    if (layout === 'above') {
      score += 1;
      parts.push(`5·20${unitKo} 정배열`);
    } else if (layout === 'below') {
      score -= 1;
      parts.push(`5·20${unitKo} 역배열`);
    } else if (layout === 'equal') {
      parts.push(`5·20${unitKo} 일치`);
    } else {
      parts.push(`5·20${unitKo} 확인 중`);
    }

    if (ma60 != null) {
      if (price > ma60) {
        score += 1;
        parts.push(`60${unitKo}선 위`);
      } else if (price < ma60) {
        score -= 1;
        parts.push(`60${unitKo}선 아래`);
      }
    }

    const zone = rsiZone(rv);
    if (zone === 'over') {
      score -= 1;
      parts.push(`RSI ${fmtNum(rv, 1)} 과매수`);
    } else if (zone === 'under') {
      score += 1;
      parts.push(`RSI ${fmtNum(rv, 1)} 과매도`);
    } else if (zone === 'neutral') {
      parts.push(`RSI ${fmtNum(rv, 1)} 중립`);
    }

    let level = 'neutral';
    if (score >= 2) level = 'buy';
    else if (score <= -2) level = 'sell';
    const labels = { buy: '매수 우위', neutral: '중립', sell: '매도 주의' };

    return {
      level,
      label: labels[level],
      score,
      reason: parts.join(' · '),
      price,
      ma5,
      ma20,
      ma60,
      rsi: rv,
      unit,
      bars: list.length,
    };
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

  /* ---------- 매수 타이밍 정렬 · 2년 저점 승률 ---------- */
  // 상태 배지 순위 — buy(분할 참고) → watch(저점 근접) → wait(추세 대기) → hot(과매수) → avoid(하락)
  const TONE_RANK = { buy: 0, watch: 1, wait: 2, hot: 3, avoid: 4 };
  const DIST_BUCKET = 0.5;   // 1차 예상 저점까지 거리가 이만큼 안쪽이면 '비슷한 거리'로 본다(%).

  function toneRank(item) {
    const t = item && item.status && item.status.tone;
    return TONE_RANK[t] === undefined ? TONE_RANK.wait : TONE_RANK[t];
  }

  /** 1차 예상 저점(MA20)까지 거리 절대값 — 없으면 무한대(맨 뒤) */
  function nearOf(item) {
    const d = item && item.support1 ? item.support1.distPct : null;
    if (d === null || d === undefined || !isFinite(d)) return Infinity;
    return Math.abs(Number(d));
  }

  /** 2년 저점 백테스트 1달 승률 — 없으면 -1(같은 거리 안에서 맨 뒤) */
  function winRateOf(item) {
    const bt = item && item.backtest;
    const h = bt && (bt.h21 || bt.h20);
    const w = h && h.winRate;
    return isFinite(w) ? Number(w) : -1;
  }

  /**
   * 매수 타이밍 좋은 순 — 상태 → 1차 예상 저점 가까운 순 → (비슷한 거리면) 2년 승률 높은 순 → 원래 순서.
   * 관심종목·양자주 탭이 함께 쓴다.
   */
  function sortByTiming(list) {
    return (list || [])
      .map((item, idx) => ({ item, idx, rank: toneRank(item), near: nearOf(item), win: winRateOf(item) }))
      .sort((a, b) => (a.rank - b.rank)
        || (Math.floor(a.near / DIST_BUCKET) - Math.floor(b.near / DIST_BUCKET))
        || (b.win - a.win)
        || (a.near - b.near)
        || (a.idx - b.idx))
      .map((row) => row.item);
  }

  /** 카드 한 줄용 2년 저점 승률 문구 — 예: '2년 저점 승률 · 1달 73% (+2.7%) · 2주 53% · 30회' */
  function backtestText(bt) {
    if (!bt) return '2년 저점 승률 — (일봉 부족)';
    const signals = Number(bt.signals || 0);
    if (!signals) return '2년 저점 승률 — 2년간 저점 타점 신호 없음';
    const part = (h, label) => {
      if (!h || h.winRate === null || h.winRate === undefined) return label + ' —';
      const avg = isFinite(h.avgReturn) ? ` (${h.avgReturn > 0 ? '+' : ''}${Number(h.avgReturn).toFixed(1)}%)` : '';
      return `${label} ${Math.round(h.winRate)}%${avg}`;
    };
    return `2년 저점 승률 · ${part(bt.h21, '1달')} · ${part(bt.h10, '2주')} · ${signals}회`;
  }

  /** 카드 한 줄 HTML — 회색 줄에 승률 숫자만 위(빨강)·아래(파랑) 색을 준다 */
  function backtestHtml(bt, cls) {
    const wing = (v) => (v >= 55 ? 'up' : v < 45 ? 'down' : '');
    const sign = (v) => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(Number(v)).toFixed(1) + '%';
    const wrap = (inner, title) => `<p class="bt-line ${escapeHtml(cls || '')}" title="${escapeHtml(title)}">${inner}</p>`;
    const title = bt && bt.signals
      ? `2년 일봉에서 20일선 부근(−2.5~+2.0%)·60일선 위·RSI 60 미만 저점 타점 ${bt.signals}회를 잡아, `
        + `2주(10거래일)·1달(21거래일) 뒤 종가 수익률을 센 값 (5거래일 쿨다운, 수수료 미반영)`
        + (bt.lastSignal ? ` · 최근 신호 ${bt.lastSignal}` : '')
      : '2년 일봉 저점 타점 백테스트';
    if (!bt) return wrap('<span class="bt-k">2년 저점 승률</span><span class="bt-h">일봉 부족</span>', title);
    const signals = Number(bt.signals || 0);
    if (!signals) {
      return wrap('<span class="bt-k">2년 저점 승률</span><span class="bt-h">2년간 저점 타점 신호 없음</span>', title);
    }
    const part = (h, label) => {
      if (!h || h.winRate === null || h.winRate === undefined) {
        return `<span class="bt-h">${label} <b class="flat">—</b></span>`;
      }
      const wr = Number(h.winRate);
      const avg = isFinite(h.avgReturn)
        ? ` <i class="${dirClass(h.avgReturn)}">(${sign(h.avgReturn)})</i>` : '';
      return `<span class="bt-h">${label} <b class="${wing(wr)}">${Math.round(wr)}%</b>${avg}</span>`;
    };
    const inner = '<span class="bt-k">2년 저점 승률</span>'
      + part(bt.h21, '1달') + '<span class="bt-sep">·</span>'
      + part(bt.h10, '2주') + '<span class="bt-sep">·</span>'
      + `<span class="bt-n">${signals}회</span>`;
    return wrap(inner, title);
  }

  global.U = {
    isKR, currencyOf, marketLabel,
    fmtNum, fmtPrice, fmtPriceShort, fmtMarketCap, fmtVolume, fmtVolumeAxis, fmtPercent, fmtChange, fmtRatio, dirClass,
    coinDigits, fmtCoinPrice, fmtTradeValue, fmtCoinQty, volatilityTarget,
    parseDate, isoDate, fmtDateTime, fmtRelative,
    sma, rsi, toWeekly,
    computeSignals, signalState, maLayout, rsiZone, SIGNAL_MIN_GAP, SIGNAL_COLORS,
    el, debounce, escapeHtml, sparkline,
    sortByTiming, backtestText, backtestHtml, toneRank, nearOf, winRateOf, DIST_BUCKET,
    KR_MARKETS,
  };
})(window);
