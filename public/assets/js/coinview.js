/* ==========================================================================
   coinview.js — 코인(빗썸) 탭 화면
   --------------------------------------------------------------------------
   · 왼쪽: 거래대금 상위 코인 목록(거래대금·상승·하락 정렬) + 전체 원화 마켓 검색
   · 오른쪽: 선택 코인의 시세·지표(이평선·RSI·변동성 돌파 기준가)·차트·개인 메모
   · 새로고침(R)은 빗썸 공개 API를 직접 조회해 시세와 선택 코인의 일봉을 갱신한다.
   · 자동 갱신(30초)은 코인 탭이 열려 있을 때만 시세만 갱신한다.
   ========================================================================== */
(function (global) {
  'use strict';

  const U = global.U;
  const CFG = global.APP_CONFIG || {};
  const C = () => global.Coins;

  const els = {};
  const state = {
    selected: null,
    range: '6m',
    interval: 'd',
    ma: { 5: true, 20: true, 60: true },
    signals: true,
    sort: 'value',
    auto: false,
    timer: null,
    loaded: false,
    loading: null,
    searchResults: [],
    searchIndex: -1,
    lastLive: null,
    memoPending: null,
    view: 'list',
  };

  const MOBILE_QUERY = '(max-width: 860px)';
  const isMobile = () => window.matchMedia(MOBILE_QUERY).matches;

  let toastFn = null;
  let chipFn = null;

  function $(id) { return document.getElementById(id); }

  function toast(message, opts) {
    if (toastFn) toastFn(message, opts);
  }

  /* ───────────────── 모바일: 목록 ↔ 상세 전환 ───────────────── */
  let listScrollY = 0;
  let pushedDetail = false;   // 상세로 들어갈 때 history에 쌓았는지 (뒤로가기 처리용)

  /**
   * 모바일에서는 코인 목록과 상세를 한 화면에 같이 띄우지 않고 번갈아 보여준다.
   * (주식 탭의 '전체 목록 ↔ 종목 상세'와 같은 방식)
   * CSS(#coinLayout.view-list / .view-detail)가 실제 표시를 바꾸고,
   * 데스크톱에서는 두 단이 그대로 함께 보인다.
   * 상세로 들어갈 때 history를 하나 쌓아, 폰의 뒤로가기로 목록에 돌아온다.
   */
  function setView(view, opts) {
    const o = opts || {};
    const next = view === 'detail' ? 'detail' : 'list';
    const changed = state.view !== next;
    state.view = next;
    if (els.coinLayout) {
      els.coinLayout.classList.toggle('view-list', next === 'list');
      els.coinLayout.classList.toggle('view-detail', next === 'detail');
    }
    try { global.Store.setSetting('coinView', next); } catch (e) {}
    if (!isMobile() || !changed) return;

    if (next === 'detail') {
      listScrollY = window.scrollY || window.pageYOffset || 0;
      window.scrollTo(0, 0);
      if (!pushedDetail && !o.fromHistory) {
        try {
          history.pushState({ coinDetail: state.selected || '' }, '', location.href);
          pushedDetail = true;
        } catch (e) {}
      }
    } else {
      // 브라우저가 history 스크롤을 되돌린 뒤에 우리 위치로 다시 맞춘다
      const toList = () => window.scrollTo(0, listScrollY);
      toList();
      setTimeout(toList, 0);
      setTimeout(toList, 120);
      if (pushedDetail && !o.fromHistory) {
        // 쌓아 둔 기록을 되돌리면 popstate → setView('list', {fromHistory:true})
        pushedDetail = false;
        try { history.back(); } catch (e) {}
      }
    }
    setTimeout(() => { if (global.Charts) global.Charts.resize(); }, 60);
  }

  /* ─────────────────────────── 초기화 ─────────────────────────── */
  function init(ui) {
    toastFn = (ui && ui.toast) || null;
    chipFn = (ui && ui.chip) || null;
    [
      'coinList', 'coinCount', 'coinSortSeg', 'coinSearchInput', 'coinSearchResults', 'coinAutoBtn', 'coinFootNote',
      'coinView', 'coinEmpty', 'coinName', 'coinTicker', 'coinSource', 'coinPrice', 'coinChange', 'coinSub',
      'coinSignalBadge', 'coinMetrics', 'coinRangeSeg', 'coinIntervalSeg', 'coinMaSeg', 'coinSignalToggle',
      'coinPriceChart', 'coinVolumeChart', 'coinRsiChart', 'coinChartStack', 'coinChartNotice',
      'coinRsiValue', 'coinVolumeNote', 'coinMemo', 'coinMemoStatus', 'coinMemoMeta', 'coinMemoCount', 'coinSourceNote',
      'coinLayout', 'coinBackBtn',
    ].forEach((id) => { els[id] = $(id); });

    // 설정 복원
    state.range = global.Store.setting('coinRange', window.innerWidth < 700 ? '3m' : '6m');
    state.interval = global.Store.setting('coinInterval', 'd');
    const ma = global.Store.setting('coinMa', null);
    if (ma && typeof ma === 'object') state.ma = { 5: ma[5] !== false, 20: ma[20] !== false, 60: ma[60] !== false };
    state.signals = global.Store.setting('coinSignals', true) !== false;
    state.sort = global.Store.setting('coinSort', 'value');
    state.auto = global.Store.setting('coinAuto', false) === true;
    syncToolbar();
    syncAutoBtn();
    setView(global.Store.setting('coinView', 'list'));

    bindEvents();
  }

  function bindEvents() {
    if (els.coinSortSeg) {
      els.coinSortSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-sort]');
        if (!b) return;
        state.sort = b.dataset.sort;
        global.Store.setSetting('coinSort', state.sort);
        syncToolbar();
        renderList();
      });
    }

    if (els.coinRangeSeg) {
      els.coinRangeSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-range]');
        if (!b) return;
        state.range = b.dataset.range;
        global.Store.setSetting('coinRange', state.range);
        syncToolbar();
        renderChart();
      });
    }

    if (els.coinIntervalSeg) {
      els.coinIntervalSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-interval]');
        if (!b) return;
        state.interval = b.dataset.interval;
        global.Store.setSetting('coinInterval', state.interval);
        syncToolbar();
        renderChart();
      });
    }

    if (els.coinMaSeg) {
      els.coinMaSeg.addEventListener('click', (e) => {
        const b = e.target.closest('button[data-ma]');
        if (!b) return;
        const p = b.dataset.ma;
        state.ma[p] = !state.ma[p];
        global.Store.setSetting('coinMa', state.ma);
        syncToolbar();
        renderChart();
      });
    }

    if (els.coinSignalToggle) {
      els.coinSignalToggle.addEventListener('click', () => {
        state.signals = !state.signals;
        global.Store.setSetting('coinSignals', state.signals);
        syncToolbar();
        renderChart();
        toast(state.signals ? '매수·매도 신호를 표시합니다.' : '신호 표시를 꺼습니다.');
      });
    }

    if (els.coinList) {
      els.coinList.addEventListener('click', (e) => {
        const li = e.target.closest('.coin-item');
        if (li) selectCoin(li.dataset.market, { user: true });
      });
      els.coinList.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          const li = e.target.closest('.coin-item');
          if (li) { e.preventDefault(); selectCoin(li.dataset.market, { user: true }); }
        }
      });
    }

    if (els.coinBackBtn) {
      els.coinBackBtn.addEventListener('click', () => setView('list'));
    }

    // 폰의 뒤로가기(안드로이드 제스처·버튼) → 코인 목록
    //  · 코인 탭이 열려 있을 때만 반응한다(주식 탭 뒤로가기는 app.js의 해시 라우팅이 맡는다).
    window.addEventListener('popstate', () => {
      if (state.view !== 'detail') return;
      if (document.body.getAttribute('data-tab') !== 'coin') return;
      pushedDetail = false;
      setView('list', { fromHistory: true });
    });

    // 화면 폭이 바뀌면(폰 가로↔세로·회전) 목록/상세 상태를 다시 맞춘다
    const mq = window.matchMedia(MOBILE_QUERY);
    const onMq = () => {
      if (!mq.matches) return;              // 데스크톱은 두 단 그대로
      if (state.view === 'list') setView('list');
      if (global.Charts) global.Charts.resize();
    };
    if (mq.addEventListener) mq.addEventListener('change', onMq);
    else if (mq.addListener) mq.addListener(onMq);

    if (els.coinSearchInput) {
      els.coinSearchInput.addEventListener('input', onSearchInput);
      els.coinSearchInput.addEventListener('focus', () => { if (els.coinSearchInput.value.trim()) onSearchInput(); });
      els.coinSearchInput.addEventListener('keydown', onSearchKey);
      els.coinSearchResults.addEventListener('mousedown', (e) => e.preventDefault());
      document.addEventListener('click', (e) => {
        if (els.coinSearchInput && !els.coinSearchInput.parentNode.contains(e.target)) hideSearch();
      });
    }

    if (els.coinAutoBtn) {
      els.coinAutoBtn.addEventListener('click', () => {
        setAuto(!state.auto);
        toast(state.auto ? '코인 시세를 30초마다 자동으로 갱신합니다.' : '자동 갱신을 껐습니다.');
      });
    }

    if (els.coinMemo) {
      els.coinMemo.addEventListener('input', onMemoInput);
      els.coinMemo.addEventListener('blur', flushMemoNow);
    }
  }

  function syncToolbar() {
    if (els.coinSortSeg) els.coinSortSeg.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.sort === state.sort));
    if (els.coinRangeSeg) els.coinRangeSeg.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.range === state.range));
    if (els.coinIntervalSeg) els.coinIntervalSeg.querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.interval === state.interval));
    if (els.coinMaSeg) {
      els.coinMaSeg.querySelectorAll('button').forEach((b) => {
        const on = !!state.ma[b.dataset.ma];
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', String(on));
      });
    }
    if (els.coinSignalToggle) {
      els.coinSignalToggle.classList.toggle('active', state.signals);
      els.coinSignalToggle.setAttribute('aria-pressed', String(!!state.signals));
    }
  }

  function syncAutoBtn() {
    if (!els.coinAutoBtn) return;
    els.coinAutoBtn.classList.toggle('is-on', !!state.auto);
    els.coinAutoBtn.setAttribute('aria-pressed', String(!!state.auto));
    els.coinAutoBtn.textContent = state.auto ? '자동 갱신 중 (30초)' : '자동 갱신 30초';
  }

  /* ─────────────────────────── 표시/숨김 ─────────────────────────── */
  async function show() {
    if (!state.loaded) {
      showLoadingMessage();
      try {
        await C().loadIndex();
      } catch (e) {
        showFatal('코인 데이터를 불러오지 못했습니다', 'public/data/coins.json 을 읽을 수 없습니다. 잠시 후 새로고침하거나 관리자(GitHub Actions) 실행을 확인해 주세요.');
        return;
      }
      state.loaded = true;
    }
    renderList();
    const last = global.Store.setting('coinSelected', null);
    const preferred = last && C().get(last) ? last
      : (CFG.coinDefaultMarket && C().get(CFG.coinDefaultMarket) ? CFG.coinDefaultMarket
        : (C().items[0] && C().items[0].market));
    if (preferred) await selectCoin(preferred, { silent: true });
    else showEmpty();
    resumeAuto();
    if (global.Charts && global.Charts.instances.coin) global.Charts.instances.coin.resize();
  }

  function hide() {
    pauseAuto();
    flushMemoNow();
  }

  /* ─────────────────────────── 목록 ─────────────────────────── */
  function sortedItems() {
    const items = C().items.slice();
    if (state.sort === 'up') items.sort((a, b) => ((b.changePercent || -999) - (a.changePercent || -999)));
    else if (state.sort === 'down') items.sort((a, b) => ((a.changePercent || 999) - (b.changePercent || 999)));
    else items.sort((a, b) => ((a.rank || 999) - (b.rank || 999)));
    return items;
  }

  function renderList() {
    const list = els.coinList;
    if (!list) return;
    const top = Math.max(1, CFG.coinTopCount || 50);
    const items = sortedItems().slice(0, top);
    list.innerHTML = '';
    if (els.coinCount) els.coinCount.textContent = String(C().items.length);
    if (els.coinFootNote) els.coinFootNote.textContent = `빗썸 원화 ${C().items.length}종목 · 상위 ${items.length}`;

    items.forEach((it) => {
      const cls = U.dirClass(it.changePercent);
      const li = document.createElement('li');
      li.className = 'coin-item' + (it.market === state.selected ? ' is-active' : '');
      li.dataset.market = it.market;
      li.tabIndex = 0;
      li.setAttribute('role', 'button');
      const price = it.price == null ? '—' : U.fmtPriceShort(it.price, 'KRW', U.coinDigits(it.price));
      const chg = it.changePercent == null ? '—' : U.fmtPercent(it.changePercent);
      li.setAttribute('aria-label', `${it.name} ${price}원 ${chg}`);
      li.innerHTML =
        `<span class="c-rank">${it.rank || ''}</span>` +
        `<span class="c-name">${U.escapeHtml(it.name)}<small>${U.escapeHtml(it.symbol)}</small></span>` +
        `<span class="c-price">${U.escapeHtml(price)}</span>` +
        `<span class="c-chg ${cls}">${U.escapeHtml(chg)}</span>` +
        `<span class="c-val">${U.escapeHtml(U.fmtTradeValue(it.tradeValue24h))}</span>`;
      list.appendChild(li);
    });
    markActive();
  }

  function markActive() {
    if (!els.coinList) return;
    els.coinList.querySelectorAll('.coin-item').forEach((li) => {
      li.classList.toggle('is-active', li.dataset.market === state.selected);
    });
  }

  /* ─────────────────────────── 선택 ─────────────────────────── */
  async function selectCoin(market, opts) {
    const o = opts || {};
    const m = String(market || '').toUpperCase();
    if (!m || !C().get(m)) return;
    state.selected = m;
    global.Store.setSetting('coinSelected', m);
    if (!o.silent) hideSearch();
    if (o.user) setView('detail');
    markActive();

    const item = C().get(m);
    const cached = C().state.details[m];
    renderDetail(C().toCoin(item, cached ? cached.candles : null));
    updateChip();

    if (cached && cached.candles && cached.candles.length) return;
    state.loading = m;
    const detail = await C().ensureDetail(m);
    if (state.loading === m) state.loading = null;
    if (state.selected !== m) return;
    if (detail) {
      const merged = Object.assign({}, item || {}, detail.item || {});
      renderDetail(C().toCoin(merged, detail.candles));
      updateChip();
    } else {
      notice('차트 데이터를 불러오지 못했습니다. 새로고침(R)을 눌러 다시 시도해 주세요.');
    }
  }

  function current() {
    if (!state.selected) return null;
    const item = C().get(state.selected);
    if (!item) return null;
    const cached = C().state.details[state.selected];
    return C().toCoin(item, cached ? cached.candles : null);
  }

  /* ─────────────────────────── 상세 ─────────────────────────── */
  function fmtPx(v) {
    if (v === null || v === undefined || Number.isNaN(v)) return '—';
    return U.fmtPriceShort(v, 'KRW', U.coinDigits(v)) + '원';
  }

  function renderDetail(coin) {
    if (!coin) { showEmpty(); return; }
    els.coinEmpty.hidden = true;
    els.coinView.hidden = false;

    const cls = U.dirClass(coin.changePercent);
    els.coinName.textContent = coin.name;
    els.coinTicker.textContent = coin.ticker;
    els.coinSource.textContent = coin.live ? '실시간 시세' : '스냅샷';
    els.coinPrice.textContent = fmtPx(coin.price);
    els.coinChange.className = 'quote-change ' + cls;
    els.coinChange.innerHTML = coin.changePercent == null
      ? '—'
      : `<span class="pill-chg ${cls}">${coin.change == null ? '' : (coin.change > 0 ? '+' : coin.change < 0 ? '−' : '') + fmtPx(Math.abs(coin.change)) + ' '}(${U.fmtPercent(coin.changePercent)})</span>`;

    const bits = [];
    if (coin.prevClose != null) bits.push(`전일 ${fmtPx(coin.prevClose)}`);
    if (coin.open != null) bits.push(`시가 ${fmtPx(coin.open)}`);
    if (coin.high != null && coin.low != null) bits.push(`고가 ${fmtPx(coin.high)} · 저가 ${fmtPx(coin.low)}`);
    els.coinSub.textContent = bits.join('   ') || '일봉 기준';

    renderMetrics(coin);
    renderChart(coin);
    loadMemo(coin.symbol);
    renderSourceNote(coin);
    markActive();
  }

  function renderMetrics(coin) {
    const box = els.coinMetrics;
    if (!box) return;
    box.innerHTML = '';

    const card = (k, v, sub, opts) => {
      const div = document.createElement('div');
      div.className = 'metric' + (opts && opts.wide ? ' wide' : '');
      div.innerHTML =
        `<div class="k">${U.escapeHtml(k)}${opts && opts.info ? `<span class="info" title="${U.escapeHtml(opts.info)}">?</span>` : ''}</div>` +
        `<div class="v">${v}</div>` +
        (sub ? `<div class="s">${sub}</div>` : '');
      box.appendChild(div);
      return div;
    };

    const rankKo = coin.rank ? `거래대금 ${coin.rank}위` : '순위 확인 중';
    card('24시간 거래대금', U.fmtTradeValue(coin.tradeValue), rankKo, {
      info: '빗썸 원화 마켓에서 최근 24시간 동안 거래된 금액입니다.',
    });

    card('24시간 거래량', U.fmtCoinQty(coin.volume), `${coin.ticker} 기준`);

    card('52주 최고', coin.high52w ? fmtPx(coin.high52w) : '—', coin.high52wDate ? `${coin.high52wDate}` : undefined);

    card('52주 최저', coin.low52w ? fmtPx(coin.low52w) : '—', coin.low52wDate ? `${coin.low52wDate}` : undefined);

    // 변동성 돌파 기준가 (K=0.5)
    const vb = U.volatilityTarget(coin.candles, CFG.coinVolatilityK);
    if (vb) {
      const cls = vb.broken ? 'up' : 'flat';
      card(
        `변동성 돌파(K=${vb.k})`,
        fmtPx(vb.target),
        `시가 ${fmtPx(vb.base)} + 전일폭 ${fmtPx(vb.prevRange)}×${vb.k} · ` +
          `<span class="${cls}">${vb.broken ? '돌파' : '미돌파'} ${U.fmtPercent(vb.gapPercent)}</span>`,
        { info: '래리 윌리엄스 변동성 돌파 전략의 매수 기준가입니다. 오늘 시가 + (전일 고가−전일 저가)×K.' }
      );
    } else {
      card(`변동성 돌파(K=${CFG.coinVolatilityK || 0.5})`, '—', '일봉 2개 이상 필요');
    }

    const closes = (coin.candles || []).map((c) => c.c);
    let rsiLast = null;
    if (closes.length > 15) {
      const arr = U.rsi(closes, 14);
      rsiLast = arr[arr.length - 1];
    }
    card(
      'RSI (14)',
      rsiLast == null ? '—' : U.fmtNum(rsiLast, 1),
      rsiLast == null ? '일봉 15개 이상 필요' : (rsiLast >= 70 ? '과매수 구간' : rsiLast <= 30 ? '과매도 구간' : '중립 구간'),
      { info: '70 이상은 과매수, 30 이하는 과매도로 보는 참고 지표입니다.' }
    );

    // 52주 범위 게이지
    if (coin.high52w && coin.low52w && coin.price != null && coin.high52w > coin.low52w) {
      const pos = Math.min(100, Math.max(0, ((coin.price - coin.low52w) / (coin.high52w - coin.low52w)) * 100));
      const div = document.createElement('div');
      div.className = 'metric wide';
      div.innerHTML =
        `<div class="k">52주 범위</div>` +
        `<div class="range-bar"><span class="marker" style="left:${pos.toFixed(1)}%"></span></div>` +
        `<div class="range-ends"><span>${fmtPx(coin.low52w)}</span>` +
        `<span>현재 ${fmtPx(coin.price)}</span>` +
        `<span>${fmtPx(coin.high52w)}</span></div>`;
      box.appendChild(div);
    }
  }

  function notice(text) {
    if (!els.coinChartNotice) return;
    els.coinChartNotice.textContent = text;
    els.coinChartNotice.hidden = false;
    if (els.coinChartStack) els.coinChartStack.hidden = true;
  }

  function renderChart(coin) {
    const c = coin || current();
    if (!c) return;
    const inst = global.Charts && global.Charts.instances && global.Charts.instances.coin;
    const has = !!(c.candles && c.candles.length);
    if (els.coinChartStack) els.coinChartStack.hidden = !has;
    if (els.coinChartNotice) {
      els.coinChartNotice.hidden = has;
      if (!has) els.coinChartNotice.textContent = '차트 데이터를 불러오는 중입니다…';
    }
    if (!has) {
      if (inst) inst.reset();
      renderBadge(c, null);
      return;
    }
    if (!inst || !global.Charts.isAvailable()) {
      notice('차트 라이브러리를 불러오지 못했습니다. 인터넷 연결(CDN)을 확인해 주세요.');
      renderBadge(c, null);
      return;
    }
    if (els.coinChartNotice) els.coinChartNotice.hidden = true;

    const res = inst.render(c, {
      range: state.range,
      interval: state.interval,
      ma: state.ma,
      signals: state.signals,
    });
    renderBadge(c, res.signal || null);

    if (els.coinRsiValue) {
      const rsi = res.rsiLast;
      if (rsi == null) {
        els.coinRsiValue.textContent = '—';
        els.coinRsiValue.className = 'rsi-value';
      } else {
        els.coinRsiValue.textContent = rsi.toFixed(1) + (rsi >= 70 ? ' · 과매수' : rsi <= 30 ? ' · 과매도' : ' · 중립');
        els.coinRsiValue.className = 'rsi-value' + (rsi >= 70 ? ' over' : rsi <= 30 ? ' under' : '');
      }
    }
    if (els.coinVolumeNote) {
      els.coinVolumeNote.textContent = res.avgVolume
        ? `최근 20${state.interval === 'w' ? '주' : '일'} 평균 ${U.fmtCoinQty(res.avgVolume)} ${c.ticker}`
        : '';
    }
  }

  function renderBadge(coin, computed) {
    const box = els.coinSignalBadge;
    if (!box) return;
    const hasBars = !!(coin && coin.candles && coin.candles.length);
    const sig = computed || (hasBars ? U.signalState(coin.candles) : null);
    if (!sig) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    const unitKo = sig.unit === 'w' ? '주봉' : '일봉';
    box.hidden = false;
    box.className = 'signal-badge is-' + sig.level;
    box.innerHTML =
      `<span class="sb-dot" aria-hidden="true"></span>` +
      `<span class="sb-level">${U.escapeHtml(sig.label)}</span>` +
      `<span class="sb-reason">${U.escapeHtml(sig.reason)}</span>`;
    box.title = `${sig.label} — ${sig.reason}\n${unitKo}·이동평균·RSI 기반 참고용 기술적 지표이며 투자 권유가 아닙니다.`;
    box.setAttribute('aria-label', `기술적 신호 ${sig.label}. ${sig.reason}. ${unitKo} 참고용 지표이며 투자 권유가 아닙니다.`);
  }

  function renderSourceNote(coin) {
    const gen = C().generatedAt;
    const bits = [];
    bits.push('시세·일봉: 빗썸 공개 API');
    bits.push('갱신: ' + (gen ? U.fmtDateTime(gen) + ' (KST)' : '—'));
    bits.push(coin.live ? '이 코인은 방금 빗썸에서 다시 받은 시세입니다.' : 'GitHub Actions가 주기적으로 갱신하는 스냅샷입니다.');
    if (els.coinSourceNote) els.coinSourceNote.textContent = bits.join(' · ');
  }

  /* ─────────────────────────── 메모 ─────────────────────────── */
  function loadMemo(symbol) {
    flushMemoNow();
    const meta = global.Store.getMemoMeta(symbol);
    els.coinMemo.value = global.Store.getMemo(symbol);
    els.coinMemoCount.textContent = (meta.length || 0).toLocaleString('ko-KR') + '자';
    els.coinMemoMeta.textContent = meta.updatedAt ? '마지막 저장 ' + U.fmtDateTime(meta.updatedAt) : '아직 저장된 메모가 없습니다';
    els.coinMemoStatus.textContent = '자동 저장';
    els.coinMemoStatus.classList.remove('saved');
  }

  function onMemoInput() {
    const symbol = state.selected;
    if (!symbol) return;
    const value = els.coinMemo.value;
    els.coinMemoCount.textContent = value.length.toLocaleString('ko-KR') + '자';
    els.coinMemoStatus.textContent = '입력 중…';
    els.coinMemoStatus.classList.remove('saved');
    if (state.memoPending) clearTimeout(state.memoPending.timer);
    state.memoPending = {
      symbol,
      value,
      timer: setTimeout(() => {
        const at = global.Store.setMemo(symbol, value);
        state.memoPending = null;
        if (at && state.selected === symbol) {
          els.coinMemoStatus.textContent = '저장됨 ' + new Date(at).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
          els.coinMemoStatus.classList.add('saved');
          const meta = global.Store.getMemoMeta(symbol);
          els.coinMemoMeta.textContent = meta.updatedAt ? '마지막 저장 ' + U.fmtDateTime(meta.updatedAt) : '아직 저장된 메모가 없습니다';
        }
      }, CFG.memoDebounceMs || 600),
    };
  }

  function flushMemoNow() {
    if (!state.memoPending) return;
    clearTimeout(state.memoPending.timer);
    global.Store.setMemo(state.memoPending.symbol, state.memoPending.value);
    state.memoPending = null;
  }

  /* ─────────────────────────── 검색 ─────────────────────────── */
  function onSearchInput() {
    const q = els.coinSearchInput.value;
    if (!q.trim()) { hideSearch(); return; }
    state.searchResults = C().search(q, 10);
    state.searchIndex = -1;
    renderSearchResults();
  }

  function renderSearchResults() {
    const box = els.coinSearchResults;
    box.innerHTML = '';
    if (!state.searchResults.length) {
      box.innerHTML = '<div class="search-empty">일치하는 코인이 없습니다.<br />심볼(예: BTC)이나 한글 이름으로 검색해 보세요.</div>';
      box.hidden = false;
      return;
    }
    state.searchResults.forEach((it, i) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'search-item' + (i === state.searchIndex ? ' active' : '');
      btn.setAttribute('role', 'option');
      btn.dataset.market = it.market;
      const price = it.price == null ? '—' : U.fmtPriceShort(it.price, 'KRW', U.coinDigits(it.price)) + '원';
      btn.innerHTML =
        `<span class="nm"><strong>${U.escapeHtml(it.name)}</strong>` +
        `<small>${U.escapeHtml(it.symbol)} · 빗썸 원화${it.rank ? ' · 거래대금 ' + it.rank + '위' : ''}</small></span>` +
        `<span class="c-price">${U.escapeHtml(price)}</span>` +
        `<span class="c-chg ${U.dirClass(it.changePercent)}">${U.escapeHtml(it.changePercent == null ? '—' : U.fmtPercent(it.changePercent))}</span>`;
      btn.addEventListener('click', () => { els.coinSearchInput.value = ''; selectCoin(it.market, { user: true }); });
      box.appendChild(btn);
    });
    box.hidden = false;
  }

  function onSearchKey(e) {
    const box = els.coinSearchResults;
    if (!box || box.hidden) {
      if (e.key === 'Enter' && state.searchResults[0]) selectCoin(state.searchResults[0].market, { user: true });
      return;
    }
    const items = box.querySelectorAll('.search-item');
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!items.length) return;
      state.searchIndex = e.key === 'ArrowDown'
        ? Math.min(state.searchIndex + 1, items.length - 1)
        : Math.max(state.searchIndex - 1, 0);
      items.forEach((b, i) => b.classList.toggle('active', i === state.searchIndex));
      if (items[state.searchIndex]) items[state.searchIndex].scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const pick = state.searchResults[state.searchIndex >= 0 ? state.searchIndex : 0];
      if (pick) { els.coinSearchInput.value = ''; selectCoin(pick.market, { user: true }); }
    } else if (e.key === 'Escape') {
      hideSearch();
    }
  }

  function hideSearch() {
    if (!els.coinSearchResults) return;
    els.coinSearchResults.hidden = true;
    state.searchIndex = -1;
  }

  /* ─────────────────────────── 새로고침 ─────────────────────────── */
  async function refresh(opts) {
    const o = opts || {};
    if (!state.loaded) { await show(); return null; }
    try {
      const map = await C().fetchTickers(C().items.map((i) => i.market));
      C().applyTickers(map);
      state.lastLive = Date.now();
      renderList();
      const m = state.selected;
      let candles = null;
      if (m && !o.tickerOnly) {
        try { candles = await C().fetchCandles(m, CFG.coinLiveDays || 760); } catch (e) { candles = null; }
      }
      if (m) {
        const item = C().get(m);
        const cached = C().state.details[m];
        if (candles && candles.length >= 20) {
          C().state.details[m] = { item: item, candles: candles, at: Date.now(), from: 'live' };
        }
        if (state.selected === m) renderDetail(C().toCoin(item, candles && candles.length >= 20 ? candles : (cached ? cached.candles : null)));
      }
      updateChip();
      if (!o.silent) {
        toast(`빗썸 시세로 갱신했습니다 — ${Object.keys(map).length}개 코인${candles && candles.length ? ', 선택 코인 일봉 ' + candles.length + '일' : ''}.`);
      }
      return map;
    } catch (e) {
      updateChip();
      if (!o.silent) {
        toast('빗썸 시세를 받지 못했습니다. 저장된 스냅샷을 표시합니다.', { duration: 5000 });
      }
      return null;
    }
  }

  function setAuto(on) {
    state.auto = !!on;
    global.Store.setSetting('coinAuto', state.auto);
    syncAutoBtn();
    if (state.auto) startTimer();
    else pauseAuto();
  }

  function startTimer() {
    pauseAuto();
    if (!state.auto) return;
    state.timer = setInterval(() => {
      if (document.hidden) return;
      refresh({ silent: true, tickerOnly: true });
    }, CFG.coinAutoRefreshMs || 30000);
  }

  function pauseAuto() {
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
  }

  function resumeAuto() {
    if (state.auto) startTimer();
  }

  /* ─────────────────────────── 상태 화면 ─────────────────────────── */
  function showLoadingMessage() {
    if (!els.coinEmpty) return;
    els.coinView.hidden = true;
    els.coinEmpty.hidden = false;
    els.coinEmpty.innerHTML = '<div class="empty-icon">⏳</div><h2>빗썸 코인 데이터를 불러오는 중…</h2><p>잠시만 기다려 주세요.</p>';
  }

  function showEmpty() {
    if (!els.coinEmpty) return;
    els.coinView.hidden = true;
    els.coinEmpty.hidden = false;
    els.coinEmpty.innerHTML =
      '<div class="empty-icon">🪙</div><h2>코인을 선택하세요</h2>' +
      '<p>왼쪽 목록은 거래대금 상위 코인입니다. 위 검색창에서 전체 빗썸 원화 마켓(비트코인, ETH 등)을 찾을 수 있습니다.</p>';
  }

  function showFatal(title, html) {
    if (!els.coinEmpty) return;
    els.coinView.hidden = true;
    els.coinEmpty.hidden = false;
    els.coinEmpty.innerHTML = `<div class="empty-icon">⚠️</div><h2>${U.escapeHtml(title)}</h2><p>${html}</p>`;
    if (chipFn) chipFn({ mode: 'error', text: '데이터 없음' });
  }

  /* ─────────────────────────── 상단 데이터 칩 ─────────────────────────── */
  function updateChip() {
    if (!chipFn) return;
    const gen = C().generatedAt;
    if (!gen) { chipFn({ mode: 'error', text: '데이터 없음' }); return; }
    const liveAt = state.lastLive || C().lastLiveAt;
    if (liveAt && Date.now() - liveAt < 10 * 60 * 1000) {
      const t = new Date(liveAt).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
      chipFn({ mode: 'live', text: `실시간 · ${t}`, short: '실시간', title: `빗썸에서 방금 받은 시세입니다 (${t} 기준).` });
      return;
    }
    const ageDays = (Date.now() - new Date(gen).getTime()) / 86400000;
    const stale = ageDays > (CFG.staleDays || 4);
    chipFn({
      mode: stale ? 'stale' : 'bundled',
      text: `빗썸 스냅샷 · ${U.fmtRelative(gen)}`,
      short: `빗썸 ${U.fmtRelative(gen)}`,
      title: `출처: 빗썸 공개 API\n갱신: ${U.fmtDateTime(gen)} (KST)${stale ? '\n스냅샷이 오래되었습니다. 새로고침(R)을 눌러 주세요.' : ''}`,
    });
  }

  global.CoinView = {
    init,
    show,
    hide,
    refresh,
    selectCoin,
    updateChip,
    isLoaded: () => state.loaded,
    state,
  };
})(window);
