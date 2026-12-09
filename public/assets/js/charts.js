/* ==========================================================================
   charts.js — Lightweight Charts 래퍼
   · 캔들 + 이동평균선(5/20/60)
   · 거래량 차트 / RSI(14) 차트를 별도 패널로 두고 시간축을 동기화
   · 기간(3M~2Y) / 봉 주기(일·주) 전환
   · 인스턴스 방식: 주식 탭과 코인 탭이 각자의 차트 3패널을 따로 가진다.
       Charts.instances.stock / Charts.instances.coin
     (기존 전역 API Charts.render / reset / resize / _debug 는 주식 탭 기준으로 유지)
   ========================================================================== */
(function (global) {
  'use strict';

  const LWC = () => global.LightweightCharts;
  const COLORS = { ma5: '#eab308', ma20: '#14b8a6', ma60: '#a78bfa', up: '#f04452', down: '#3182f6' };
  const RANGE_BARS = {
    d: { '3m': 63, '6m': 126, '1y': 252, '2y': 520 },
    w: { '3m': 13, '6m': 26, '1y': 52, '2y': 104 },
  };
  // 폰에서는 축 글자를 13px로 키우고 가격축 폭도 조금 넓힌다(2026-12-09 2차 확대).
  const NARROW = typeof window !== 'undefined' && window.innerWidth <= 860;
  const AXIS_WIDTH = NARROW ? 92 : 80; // 세 차트의 가격축 폭을 같게 맞춰 시간축을 정확히 정렬

  function css(name, fallback) {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name);
    return (v && v.trim()) || fallback;
  }

  function palette() {
    return {
      text: css('--muted', '#75839a'),
      grid: css('--chart-grid', '#1b2330'),
      border: css('--border', '#212a38'),
      labelBg: css('--panel-2', '#161b25'),
    };
  }

  function isAvailable() {
    return !!(LWC() && LWC().createChart);
  }

  /** 가격 표기 소수 자릿수 — 종목이 precision을 주면 그 값을 쓴다(코인). */
  function precisionOf(stock) {
    if (stock && stock.precision != null) return Math.max(0, Math.min(6, Number(stock.precision) || 0));
    return (stock && stock.currency) === 'KRW' ? 0 : 2;
  }

  function baseOptions(el, p, opts, getCurrency, getPrecision) {
    const o = opts || {};
    return {
      width: el.clientWidth || 600,
      height: el.clientHeight || 300,
      autoSize: false,
      layout: {
        background: { type: 'solid', color: 'transparent' },
        textColor: p.text,
        fontSize: NARROW ? 13 : 11,
        fontFamily: getComputedStyle(document.body).fontFamily,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: p.grid, visible: o.grid !== false },
        horzLines: { color: p.grid, visible: o.grid !== false },
      },
      rightPriceScale: {
        borderColor: p.border,
        minimumWidth: AXIS_WIDTH,
        scaleMargins: o.margins || { top: 0.1, bottom: 0.08 },
        entireTextOnly: o.entireTextOnly !== false,
      },
      leftPriceScale: { visible: false },
      timeScale: {
        borderColor: p.border,
        rightOffset: 3,
        barSpacing: 7,
        fixLeftEdge: true,
        lockVisibleTimeRangeOnResize: true,
        timeVisible: false,
        secondsVisible: false,
        visible: o.timeVisible !== false,
      },
      crosshair: {
        mode: LWC().CrosshairMode.Normal,
        vertLine: { color: p.border, width: 1, style: 2, labelBackgroundColor: '#2b3444' },
        horzLine: { color: p.border, width: 1, style: 2, labelBackgroundColor: '#2b3444' },
      },
      handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { axisPressedMouseMove: { time: true, price: true }, mouseWheel: false, pinch: true },
      localization: {
        locale: 'ko-KR',
        priceFormatter: (v) => global.U.fmtPriceShort(v, getCurrency(), getPrecision()),
      },
    };
  }

  /**
   * 차트 3패널 한 벌을 만든다.
   * @param {{name:string, price:string, volume:string, rsi:string}} ids 요소 id
   */
  function createInstance(ids) {
    let priceChart = null;
    let volumeChart = null;
    let rsiChart = null;
    let charts = [];
    let s = {};
    let currency = 'KRW';
    let precision = 0;
    let interval = 'd';
    let lastApplied = null;
    let lastOpts = null;
    let lastSignals = null;

    function init() {
      if (priceChart) return true;
      if (!isAvailable()) return false;
      const p = palette();
      const priceEl = document.getElementById(ids.price);
      const volEl = document.getElementById(ids.volume);
      const rsiEl = document.getElementById(ids.rsi);
      if (!priceEl || !volEl || !rsiEl) return false;

      const getCur = () => currency;
      const getPrec = () => precision;

      priceChart = LWC().createChart(priceEl, baseOptions(priceEl, p, null, getCur, getPrec));
      volumeChart = LWC().createChart(volEl, baseOptions(volEl, p, {
        margins: { top: 0.16, bottom: 0.02 },
        timeVisible: false,
      }, getCur, getPrec));
      rsiChart = LWC().createChart(rsiEl, baseOptions(rsiEl, p, {
        margins: { top: 0.12, bottom: 0.08 },
        timeVisible: false,
        grid: false,
        entireTextOnly: false,
      }, getCur, getPrec));

      s.candles = priceChart.addCandlestickSeries({
        upColor: COLORS.up,
        downColor: COLORS.down,
        wickUpColor: COLORS.up,
        wickDownColor: COLORS.down,
        borderVisible: false,
        priceLineVisible: true,
        priceLineStyle: 2,
        priceLineColor: css('--muted', '#75839a'),
        priceLineWidth: 1,
        priceFormat: { type: 'price', precision: 0, minMove: 1 },
      });

      s.ma = {};
      [
        [5, COLORS.ma5],
        [20, COLORS.ma20],
        [60, COLORS.ma60],
      ].forEach(([period, color]) => {
        s.ma[period] = priceChart.addLineSeries({
          color: color,
          lineWidth: 1.4,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
          priceFormat: { type: 'price', precision: 0, minMove: 1 },
        });
      });

      s.volume = volumeChart.addHistogramSeries({
        priceFormat: { type: 'volume' },
        priceLineVisible: false,
        lastValueVisible: false,
        priceScaleId: 'right',
      });

      s.rsi = rsiChart.addLineSeries({
        color: '#8b5cf6',
        lineWidth: 1.6,
        priceLineVisible: false,
        lastValueVisible: false,
        priceFormat: { type: 'price', precision: 1, minMove: 0.1 },
        autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }),
      });
      // RSI는 15번째 봉부터 값이 있어 시간축이 짧아진다.
      // candle과 같은 시간축을 갖도록 보이지 않는 기준 시리즈를 둔다(패널 간 정렬용).
      s.rsiBase = rsiChart.addLineSeries({
        visible: false,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      s.rsi70 = s.rsi.createPriceLine({ price: 70, color: 'rgba(240,68,82,0.55)', lineWidth: 1, lineStyle: 2, axisLabelVisible: false });
      s.rsi30 = s.rsi.createPriceLine({ price: 30, color: 'rgba(49,130,246,0.55)', lineWidth: 1, lineStyle: 2, axisLabelVisible: false });

      // 시간축 동기화: 세 차트는 같은 시간축을 공유한다.
      // 콜백이 서로를 부르는 무한 루프를 막기 위해 '마지막으로 적용한 범위'와 같은 값은 무시한다.
      charts = [priceChart, volumeChart, rsiChart];
      charts.forEach((src) => {
        src.timeScale().subscribeVisibleLogicalRangeChange((range) => applyRange(range, src));
      });

      // 크로스헤어 동기화 (가능한 경우)
      try {
        priceChart.subscribeCrosshairMove((param) => {
          if (!param || !param.time) return;
          try { rsiChart.setCrosshairPosition(50, param.time, s.rsi); } catch (e) {}
          try { volumeChart.setCrosshairPosition(0, param.time, s.volume); } catch (e) {}
        });
      } catch (e) {}

      if (global.ResizeObserver) {
        const ro = new ResizeObserver(() => resize());
        ro.observe(priceEl);
        const panel = priceEl.closest('.main-panel');
        if (panel) ro.observe(panel);
        global['__chartRO_' + ids.name] = ro;
      }
      return true;
    }

    /** 세 차트에 같은 논리 범위를 적용 (동일 값이면 무시하여 루프 방지) */
    function applyRange(range, source) {
      if (!range) return;
      if (lastApplied && Math.abs(lastApplied.from - range.from) < 0.01 && Math.abs(lastApplied.to - range.to) < 0.01) return;
      lastApplied = { from: range.from, to: range.to };
      charts.forEach((c) => {
        if (c === source) return;
        try { c.timeScale().setVisibleLogicalRange(lastApplied); } catch (e) {}
      });
    }

    /**
     * 세 차트의 가격축 폭을 가장 넓은 차트에 맞춘다 (BTC처럼 자릿수가 큰 코인은
     * 가격축이 80px을 넘어 시간축이 어긋나므로, 측정한 최대 폭을 공통 적용한다).
     */
    function alignAxes() {
      if (!priceChart) return;
      const list = [priceChart, volumeChart, rsiChart];
      const widths = list.map((c) => {
        try { return c.priceScale('right').width() || 0; } catch (e) { return 0; }
      });
      const w = Math.max(AXIS_WIDTH, widths[0] || 0, widths[1] || 0, widths[2] || 0);
      if (widths.every((x) => x === w)) return;
      list.forEach((c) => c.applyOptions({ rightPriceScale: { minimumWidth: w } }));
      lastApplied = null;
    }

    function resize() {
      if (!priceChart) return;
      [[ids.price, priceChart], [ids.volume, volumeChart], [ids.rsi, rsiChart]].forEach(([id, chart]) => {
        const el = document.getElementById(id);
        if (el && el.clientWidth > 0 && el.clientHeight > 0) {
          chart.applyOptions({ width: el.clientWidth, height: el.clientHeight });
        }
      });
      alignAxes();
    }

    function applyTheme() {
      if (!priceChart) return;
      const p = palette();
      [priceChart, volumeChart, rsiChart].forEach((chart) => {
        chart.applyOptions({
          layout: { textColor: p.text, background: { type: 'solid', color: 'transparent' } },
          grid: { vertLines: { color: p.grid }, horzLines: { color: p.grid } },
          rightPriceScale: { borderColor: p.border },
          timeScale: { borderColor: p.border },
        });
      });
      resize();
    }

    function tickFormatter(forInterval, range) {
      return (time) => {
        let y;
        let m;
        let d;
        if (typeof time === 'string') {
          const parts = time.split('-');
          y = +parts[0];
          m = +parts[1];
          d = +parts[2];
        } else if (time && typeof time === 'object' && time.year) {
          y = time.year;
          m = time.month;
          d = time.day;
        } else {
          return '';
        }
        if (forInterval === 'w' || range === '2y') return `${String(y).slice(2)}.${String(m).padStart(2, '0')}`;
        return `${m}.${String(d).padStart(2, '0')}`;
      };
    }

    /**
     * 차트 렌더
     * @param {object} stock
     * @param {{range?:string, interval?:string, ma?:object, signals?:boolean}} opts
     */
    function render(stock, opts) {
      const o = Object.assign({ range: '1y', interval: 'd', signals: true, ma: { 5: true, 20: true, 60: true } }, opts || {});
      lastOpts = o;
      interval = o.interval;
      currency = stock.currency || 'KRW';
      precision = precisionOf(stock);

      if (!init()) return { rsiLast: null, avgVolume: null, barCount: 0, unavailable: true };

      const daily = (stock.candles || []).filter((c) => c && c.c);
      const bars = o.interval === 'w' ? global.U.toWeekly(daily) : daily;

      const priceData = bars.map((c) => ({ time: c.t, open: c.o, high: c.h, low: c.l, close: c.c }));
      const volData = bars.map((c) => ({
        time: c.t,
        value: c.v || 0,
        color: c.c >= c.o ? 'rgba(240,68,82,0.45)' : 'rgba(49,130,246,0.45)',
      }));

      const priceFormat = { type: 'price', precision, minMove: Math.pow(10, -precision) };
      s.candles.applyOptions({ priceFormat });
      [5, 20, 60].forEach((p) => s.ma[p].applyOptions({ priceFormat }));

      const tick = tickFormatter(o.interval, o.range);
      priceChart.applyOptions({
        timeScale: { tickMarkFormatter: tick },
        localization: { priceFormatter: (v) => global.U.fmtPriceShort(v, currency, precision) },
      });
      volumeChart.applyOptions({ localization: { priceFormatter: (v) => global.U.fmtVolumeAxis(v) } });
      rsiChart.applyOptions({ localization: { priceFormatter: (v) => String(Math.round(v)) } });

      s.candles.setData(priceData);
      s.volume.setData(volData);

      const closes = bars.map((c) => c.c);
      [5, 20, 60].forEach((period) => {
        const line = s.ma[period];
        if (o.ma && o.ma[period] === false) {
          line.setData([]);
          line.applyOptions({ visible: false });
          return;
        }
        line.applyOptions({ visible: true });
        const vals = global.U.sma(closes, period);
        line.setData(bars.map((c, i) => (vals[i] == null ? null : { time: c.t, value: vals[i] })).filter(Boolean));
      });

      const rsiVals = global.U.rsi(closes, 14);
      s.rsiBase.setData(bars.map((c) => ({ time: c.t, value: c.c })));
      s.rsi.setData(
        bars.map((c, i) => (rsiVals[i] == null ? null : { time: c.t, value: Math.round(rsiVals[i] * 10) / 10 })).filter(Boolean)
      );
      const rsiLast = rsiVals.length ? rsiVals[rsiVals.length - 1] : null;

      // 매수(▲)/매도(▼) 신호 마커 — 표시 중인 봉(일/주) 기준으로 계산한다.
      lastSignals = global.U.computeSignals
        ? global.U.computeSignals(bars, {
            unit: o.interval === 'w' ? 'w' : 'd',
            colors: { buy: COLORS.up, sell: COLORS.down },
          })
        : null;
      const signalsOn = o.signals !== false;
      try {
        s.candles.setMarkers(signalsOn && lastSignals ? lastSignals.markers : []);
      } catch (e) {
        s.candles.setMarkers([]);
      }

      const n = Math.min(RANGE_BARS[o.interval][o.range] || 252, bars.length);
      const from = Math.max(0, bars.length - n);
      // setData 과정에서 각 차트가 기본 범위를 서로 밀어낼 수 있으므로,
      // 마지막에 세 차트 모두에 원하는 범위를 다시 적용한다.
      lastApplied = null;
      applyRange({ from: from - 0.5, to: bars.length + 0.5 }, null);

      const vol20 = bars.slice(-20);
      const avgVolume = vol20.length ? vol20.reduce((a, b) => a + (b.v || 0), 0) / vol20.length : null;

      if (typeof requestAnimationFrame === 'function') requestAnimationFrame(alignAxes);
      else alignAxes();

      return {
        rsiLast,
        avgVolume,
        barCount: bars.length,
        signal: lastSignals && global.U.signalState ? global.U.signalState(bars, { unit: o.interval === 'w' ? 'w' : 'd' }) : null,
        signals: lastSignals && {
          on: signalsOn,
          buy: lastSignals.counts.buy,
          sell: lastSignals.counts.sell,
          total: signalsOn ? lastSignals.markers.length : 0,
          computed: lastSignals.markers.length,
        },
      };
    }

    function reset() {
      if (!priceChart) return;
      lastSignals = null;
      try { s.candles.setMarkers([]); } catch (e) {}
      [s.candles, s.volume, s.rsi, s.rsiBase, s.ma[5], s.ma[20], s.ma[60]].forEach((x) => {
        try { x.setData([]); } catch (e) {}
      });
    }

    function debug() {
      return {
        price: priceChart && { width: priceChart.timeScale().width(), axis: priceChart.priceScale('right').width(), range: priceChart.timeScale().getVisibleRange() },
        volume: volumeChart && { width: volumeChart.timeScale().width(), axis: volumeChart.priceScale('right').width(), range: volumeChart.timeScale().getVisibleRange() },
        rsi: rsiChart && { width: rsiChart.timeScale().width(), axis: rsiChart.priceScale('right').width(), range: rsiChart.timeScale().getVisibleRange() },
        signals: lastSignals && {
          on: !!(lastOpts && lastOpts.signals !== false),
          computed: lastSignals.markers.length,
          buy: lastSignals.counts.buy,
          sell: lastSignals.counts.sell,
          total: lastOpts && lastOpts.signals !== false ? lastSignals.markers.length : 0,
          minGap: lastSignals.minGap,
          unit: lastSignals.unit,
        },
      };
    }

    return {
      name: ids.name,
      init,
      render,
      reset,
      resize,
      applyTheme,
      debug,
      isReady: () => !!priceChart,
    };
  }

  const instances = {
    stock: createInstance({ name: 'stock', price: 'priceChart', volume: 'volumeChart', rsi: 'rsiChart' }),
    coin: createInstance({ name: 'coin', price: 'coinPriceChart', volume: 'coinVolumeChart', rsi: 'coinRsiChart' }),
  };

  function init() {
    return instances.stock.init();
  }

  function resize() {
    Object.keys(instances).forEach((k) => {
      if (instances[k].isReady()) instances[k].resize();
    });
  }

  function applyTheme() {
    Object.keys(instances).forEach((k) => {
      if (instances[k].isReady()) instances[k].applyTheme();
    });
  }

  function reset() {
    Object.keys(instances).forEach((k) => instances[k].reset());
  }

  global.Charts = {
    isAvailable,
    init,
    instances,
    createInstance,
    /** 기존 API 호환: 주식 탭 차트 */
    render: (stock, opts) => instances.stock.render(stock, opts),
    reset,
    resize,
    applyTheme,
    COLORS,
    precisionOf,
    // 디버깅/테스트용 (화면에는 영향 없음)
    _debug: (name) => (name && instances[name] ? instances[name].debug() : instances.stock.debug()),
  };
})(window);
