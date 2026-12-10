#!/usr/bin/env python3
"""
UI 스모크 테스트 (개발용, 선택 사항)

실제 Chromium으로 public/ 을 띄워 2026-12-03 개편(전체 종목 목록 → 종목 상세) 흐름을 확인한다.

준비:
    pip install playwright
    python -m playwright install chromium

실행:
    python tests/ui_smoke_test.py
결과 스크린샷: tests/screenshots/
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import re
import socketserver
import sys
import threading
import time
import urllib.parse

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
PORT = 8151

# 샌드박스 환경에서 chromium 이 요구하는 라이브러리(libnspr4 등)가 시스템이 아닌
# 작업폴더에 받아져 있으면 그것을 찾도록 한다. (보통 CI·일반 PC에서는 no-op)
for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu", "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

QUANTUM_SYMBOLS = [
    "IONQ", "RGTI", "QBTS", "QUBT", "ARQQ", "QTUM", "IBM",
    "046970.KQ", "115500.KQ", "356680.KQ", "056360.KQ", "203650.KQ", "158430.KQ", "123010.KQ", "062970.KQ",
]
DEFAULT_WATCHLIST = ["005930.KS", "000660.KS", "AAPL", "NVDA", "TSLA"] + QUANTUM_SYMBOLS
checks: list[tuple[str, bool, str]] = []


def is_expected_noise(text: str) -> bool:
    """테스트 중 의도적으로 발생시키는 네트워크 오류(없는 종목 404, CORS 차단)는 제외."""
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "data/s/", "query1.finance.yahoo.com")
    return any(n in text for n in noise)


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


# 매수 타이밍 정렬 규칙 — watchlist.js 의 sortByTiming 과 같다
# 상태 순위(buy → watch → wait → hot → avoid) → 1차 예상 저점(MA20) 절대 거리 → 데이터 순서
TONE_RANK = {"buy": 0, "watch": 1, "wait": 2, "hot": 3, "avoid": 4}
DIST_BUCKET = 0.5


def watchlist_timing_order() -> list[str]:
    """watchlist.json 을 화면에 보이는 순서(보유 먼저, 각 섹션 안 매수 타이밍 순)로"""
    path = os.path.join(ROOT, "data", "watchlist.json")
    if not os.path.exists(path):
        return []
    items = [(n, it) for n, it in enumerate(json.load(open(path, encoding="utf-8")).get("items") or [])
             if it.get("symbol")]

    def key(row):
        n, it = row
        tone = ((it.get("status") or {}).get("tone"))
        d = ((it.get("support1") or {}).get("distPct"))
        near = abs(float(d)) if isinstance(d, (int, float)) and not isinstance(d, bool) else float("inf")
        wr = (((it.get("backtest") or {}).get("h21")) or {}).get("winRate")
        win = -1.0 if wr is None else float(wr)
        bucket = float("inf") if near == float("inf") else near / DIST_BUCKET
        return (0 if it.get("holding") else 1, TONE_RANK.get(tone, TONE_RANK["wait"]), bucket, -win, near, n)

    return [it["symbol"] for _, it in sorted(items, key=key)]


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    # 상세·검색 테스트에 쓸 국내 종목 — 종목 목록은 자동 관리로 매일 바뀌므로
    # 삼성전자가 있으면 쓰고, 없으면 목록의 첫 국내 종목을 쓴다.
    with open(os.path.join(ROOT, "data", "index.json"), encoding="utf-8") as f:
        index_items = (json.load(f).get("items") or [])
    kr_items = [i for i in index_items if i.get("market") == "KR"] or index_items
    detail_item = next((i for i in kr_items if i.get("symbol") == "005930.KS"), kr_items[0])
    probe_sym = detail_item["symbol"]
    probe_name = detail_item["name"]
    probe_ticker = str(detail_item.get("ticker") or probe_sym.split(".")[0])
    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and not is_expected_noise(m.text) else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # ── 1) 첫 화면 = 전체 종목 목록 ────────────────────────────────
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(2200)
        check("페이지 로드", "주식" in page.title() and "코인" in page.title(), page.title())
        check("첫 화면은 전체 목록", page.locator("#stockListView").is_visible() and page.locator("#detailWrap").is_hidden())
        check("첫 화면에 차트 없음", page.locator("#priceChart canvas").count() == 0)
        index_count = page.evaluate("window.Data.indexList.length")
        card_count = page.locator(".stock-card").count()
        check("전체 종목 카드 = index.json 종목 수", card_count == index_count and card_count > 0,
              f"{card_count}/{index_count}")
        check("전체 종목 수 표시", page.locator("#listCount").inner_text() == str(card_count),
              page.locator("#listCount").inner_text())
        fields = page.evaluate("""() => {
          const cards = Array.from(document.querySelectorAll('.stock-card'));
          return cards.every((c) => {
            const name = c.querySelector('.sc-name');
            const ticker = c.querySelector('.sc-meta .ticker');
            const price = c.querySelector('.sc-price');
            const chg = c.querySelector('.sc-chg');
            const sig = c.querySelector('.sig-badge');
            const spark = c.querySelector('.sc-spark svg');
            const star = c.querySelector('.sc-star');
            return !!(name && name.textContent.trim() && ticker && price && chg && sig && star && spark);
          });
        }""")
        check("카드 구성(이름·티커·현재가·등락·신호·스파크·별)", fields)
        counts = page.evaluate("""() => ({
          all: document.getElementById('cntAll').textContent,
          kr: document.getElementById('cntKr').textContent,
          us: document.getElementById('cntUs').textContent,
          watch: document.getElementById('cntWatch').textContent,
          buy: document.getElementById('cntBuy').textContent,
        })""")
        check("필터 개수 = 전체/국내+미국", int(counts["kr"]) + int(counts["us"]) == int(counts["all"]),
              json.dumps(counts, ensure_ascii=False))
        check("국내+미국 = 카드 수", int(counts["kr"]) + int(counts["us"]) == card_count, json.dumps(counts))
        check("데이터 칩 표시", "데이터" in page.locator("#dataChipText").inner_text(), page.locator("#dataChipText").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "01-list-desktop-dark.png"), full_page=True)

        # ── 2) 필터 ────────────────────────────────────────────────
        page.click('#filterSeg button[data-filter="kr"]')
        page.wait_for_timeout(400)
        kr_ok = page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card'))
          .every((c) => c.querySelector('.sc-meta .tag').textContent.trim() === '국내')""")
        check("국내 필터", kr_ok and page.locator(".stock-card").count() == int(counts["kr"]),
              str(page.locator(".stock-card").count()))
        page.click('#filterSeg button[data-filter="us"]')
        page.wait_for_timeout(400)
        us_ok = page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card'))
          .every((c) => c.querySelector('.sc-meta .tag').textContent.trim() === '미국')""")
        check("미국 필터", us_ok and page.locator(".stock-card").count() == int(counts["us"]),
              str(page.locator(".stock-card").count()))
        page.click('#filterSeg button[data-filter="buy"]')
        page.wait_for_timeout(400)
        buy_ok = page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card'))
          .every((c) => c.querySelector('.sig-badge').classList.contains('is-buy'))""")
        check("매수 우위 필터", buy_ok and page.locator(".stock-card").count() == int(counts["buy"]),
              str(page.locator(".stock-card").count()))

        # ── 2-1) 스윙 추천 필터·배지 ──────────────────────────────────
        swing_data = page.evaluate("""() => {
          const out = { picked: [], short: 0, mid: 0 };
          window.Data.indexList.forEach((s) => {
            const sw = window.Data.swingOf(s);
            if (!sw) return;
            out.picked.push(s);
            if (sw.type === 'short') out.short++;
            else if (sw.type === 'mid') out.mid++;
          });
          return out;
        }""")
        swing_n = int(page.locator("#cntSwing").inner_text())
        check("스윙 추천 개수 = index.json", swing_n == len(swing_data["picked"]) and swing_n > 0,
              f"{swing_n}/{len(swing_data['picked'])}")
        check("스윙 추천에 단기·중기가 모두 있음", swing_data["short"] > 0 and swing_data["mid"] > 0,
              json.dumps({k: swing_data[k] for k in ("short", "mid")}))
        page.click('#filterSeg button[data-filter="swing"]')
        page.wait_for_timeout(450)
        swing_cards = page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card'))
          .map((c) => ({ sym: c.dataset.symbol, tag: (c.querySelector('.swing-tag') || {}).textContent || '' }))""")
        check("스윙 필터 = 추천 종목만", len(swing_cards) == swing_n
              and all(c["tag"].strip() for c in swing_cards),
              json.dumps(swing_cards[:4], ensure_ascii=False))
        check("스윙 카드 배지 = 단기/중기",
              all(("단기" in c["tag"]) or ("중기" in c["tag"]) for c in swing_cards),
              json.dumps([c["tag"] for c in swing_cards][:6], ensure_ascii=False))
        page.screenshot(path=os.path.join(SHOTS, "01b-swing-filter.png"), full_page=True)
        page.click('#filterSeg button[data-filter="watch"]')
        page.wait_for_timeout(400)
        watch_n = page.evaluate("window.Store.watchlist.length")
        check("관심종목 필터", page.locator(".stock-card").count() == watch_n, f"{page.locator('.stock-card').count()}/{watch_n}")
        page.click('#filterSeg button[data-filter="all"]')
        page.wait_for_timeout(400)
        check("전체로 복귀", page.locator(".stock-card").count() == card_count)

        # ── 3) 정렬 ────────────────────────────────────────────────
        page.click('#sortSeg button[data-sort="change"]')
        page.wait_for_timeout(400)
        chgs = page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card')).map((c) => {
          const t = c.querySelector('.sc-chg').textContent.replace(/[+%]/g, '');
          const v = parseFloat(t); return Number.isFinite(v) ? v : -999;
        })""")
        check("등락률순 정렬", all(chgs[i] >= chgs[i + 1] for i in range(len(chgs) - 1)), str(chgs[:5]))
        page.click('#sortSeg button[data-sort="signal"]')
        page.wait_for_timeout(400)
        check("기본 정렬 버튼 라벨 = 매수 타이밍순",
              page.locator('#sortSeg button[data-sort="signal"]').inner_text().strip() == "매수 타이밍순",
              page.locator('#sortSeg button[data-sort="signal"]').inner_text())
        cards = page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card')).map((c) => {
          const sym = c.dataset.symbol;
          const st = window.Data.get(sym);
          const sw = window.Data.swingOf(sym);
          let level = 'neutral';
          if (st) {
            if (st.candles && st.candles.length) level = window.U.signalState(st.candles).level;
            else if (st.trend && st.trend.signal) level = st.trend.signal;
          }
          const win = sw && isFinite(sw.winRate) ? sw.winRate
            : (st && isFinite(st.signalWinRate) ? st.signalWinRate : -1);
          return { sym: sym, hold: !!c.querySelector('.qtag-hold'), sw: !!sw,
                   swType: sw ? (sw.type || '') : '', level: level, win: win };
        })""")
        rest = list(cards)
        while rest and rest[0]["hold"]:
            rest.pop(0)          # 한투 보유 종목은 맨 위 고정

        def grp(c):
            if c["sw"] or c["level"] == "buy":
                return 0
            return 2 if c["level"] == "sell" else 1

        groups = [grp(c) for c in rest]
        check("주식 기본 정렬 = 매수 타이밍 우선(스윙·매수 우위 → 관망 → 매도 우위)",
              groups == sorted(groups), json.dumps([(c["sym"], grp(c)) for c in rest][:10], ensure_ascii=False))
        pairs = [(a, b) for a, b in zip(rest, rest[1:]) if grp(a) == grp(b) and a["swType"] == b["swType"]]
        check("같은 묶음 안 2년 승률 높은 순", all(a["win"] >= b["win"] for a, b in pairs),
              json.dumps([(a["sym"], a["win"], b["sym"], b["win"]) for a, b in pairs][:6], ensure_ascii=False))
        page.click('#sortSeg button[data-sort="default"]')
        page.wait_for_timeout(400)
        order = page.evaluate("Array.from(document.querySelectorAll('.stock-card')).map((c) => c.dataset.symbol)")
        check("기본순 정렬 = index.json 순서", order == page.evaluate("window.Data.indexList"), json.dumps(order[:4]))

        # ── 4) 별표(관심종목) 토글 ─────────────────────────────────
        pick = page.evaluate("""() => {
          const sym = window.Data.indexList.find((s) => !window.Store.has(s));
          return sym || null;
        }""")
        check("별표 테스트 대상 찾음", bool(pick), str(pick))
        page.locator(f'.stock-card[data-symbol="{pick}"] .sc-star').click()
        page.wait_for_timeout(500)
        check("별표로 관심종목 추가", page.evaluate(f"window.Store.has('{pick}')")
              and page.get_attribute(f'.stock-card[data-symbol="{pick}"] .sc-star', "aria-pressed") == "true")
        check("관심종목 개수 갱신", page.locator("#cntWatch").inner_text() == str(watch_n + 1),
              page.locator("#cntWatch").inner_text())
        page.locator(f'.stock-card[data-symbol="{pick}"] .sc-star').click()
        page.wait_for_timeout(500)
        check("별표로 관심종목 제거", not page.evaluate(f"window.Store.has('{pick}')"))
        page.locator(".stock-card").first.click()
        page.wait_for_timeout(2500)

        # ── 5) 카드 클릭 → 상세 화면 ───────────────────────────────
        check("카드 클릭 시 해시 전환", page.evaluate("location.hash").startswith("#stock="),
              page.evaluate("location.hash"))
        detail_sym = page.evaluate("decodeURIComponent(location.hash.replace(/^#stock=/, ''))")
        first_name = page.evaluate(f"(window.Data.get(%r) || {{}}).name || ''" % detail_sym)
        check("상세 화면 표시", page.locator("#detailWrap").is_visible() and page.locator("#stockListView").is_hidden())
        check("상세 종목명 일치", page.locator("#stockName").inner_text() == first_name, page.locator("#stockName").inner_text())
        check("상세 현재가 표시", page.locator("#stockPrice").inner_text() != "—", page.locator("#stockPrice").inner_text())
        check("지표 카드 9개", page.locator(".metric").count() == 9, str(page.locator(".metric").count()))

        # 신호 백테스트 카드 — 종목 상세에 과거 신호 승률/평균 수익률이 보여야 한다.
        bt_card = page.evaluate("""() => {
          const cards = Array.from(document.querySelectorAll('.metric'));
          const c = cards.find((el) => (el.querySelector('.k') || {}).textContent
            && el.querySelector('.k').textContent.indexOf('신호 백테스트') >= 0);
          if (!c) return null;
          const st = window.Data.get(decodeURIComponent(location.hash.replace(/^#stock=/, ''))) || {};
          const bt = st.signalBacktest || null;
          return {
            value: (c.querySelector('.v') || {}).textContent || '',
            sub: (c.querySelector('.s') || {}).textContent || '',
            trades: bt ? bt.trades : null,
            winRate: bt ? bt.winRate : null,
            enough: bt ? !!bt.enough : null,
          };
        }""")
        check("상세에 신호 백테스트 카드", bool(bt_card), json.dumps(bt_card, ensure_ascii=False))
        check("백테스트 카드 값 = 데이터(승률/표본 부족)",
              bool(bt_card) and (
                  (bt_card["enough"] and ("승률" in bt_card["value"])
                   and (f"{bt_card['trades']}회" in bt_card["value"]))
                  or (not bt_card["enough"] and bt_card["value"] == "표본 부족")
              ),
              json.dumps(bt_card, ensure_ascii=False))
        check("백테스트 카드에 평균·누적 수익률", bool(bt_card) and (
              bt_card["enough"] and ("평균" in bt_card["sub"]) and ("누적" in bt_card["sub"])
              or not bt_card["enough"]),
              json.dumps(bt_card, ensure_ascii=False))
        check("차트 3패널 렌더", page.locator("#priceChart canvas").count() > 0
              and page.locator("#volumeChart canvas").count() > 0
              and page.locator("#rsiChart canvas").count() > 0)
        check("RSI 값 표시", page.locator("#rsiValue").inner_text() != "—", page.locator("#rsiValue").inner_text())
        check("← 전체 목록 버튼", page.locator("#backToListBtn").is_visible() and "전체 목록" in page.locator("#backToListBtn").inner_text())
        want_star = page.evaluate(f"window.Store.has('{detail_sym}')")
        check("상세 별표 상태 = 관심종목 여부",
              page.get_attribute("#detailStarBtn", "aria-pressed") == ("true" if want_star else "false"),
              str(page.get_attribute("#detailStarBtn", "aria-pressed")))
        page.screenshot(path=os.path.join(SHOTS, "02-detail-desktop.png"), full_page=True)

        # 차트 패널 정렬
        dbg = page.evaluate("window.Charts._debug()")
        ranges = [dbg[k]["range"] for k in ("price", "volume", "rsi")]
        same = all(r == ranges[0] for r in ranges) and ranges[0] is not None
        check("차트 3패널 시간축 동기화", same, json.dumps(ranges, ensure_ascii=False))
        check("가격축 폭 동일", len({dbg[k]["axis"] for k in ("price", "volume", "rsi")}) == 1,
              str([dbg[k]["axis"] for k in ("price", "volume", "rsi")]))

        # ── 6) 뒤로가기 (브라우저 / 버튼) ───────────────────────────
        page.go_back()
        page.wait_for_timeout(900)
        check("브라우저 뒤로가기 → 목록", page.locator("#stockListView").is_visible() and page.evaluate("location.hash") == "",
              page.evaluate("location.hash"))
        page.locator(".stock-card").first.click()
        page.wait_for_timeout(2200)
        check("다시 상세 열림", page.locator("#detailWrap").is_visible())
        page.click("#backToListBtn")
        page.wait_for_timeout(900)
        check("'전체 목록' 버튼 → 목록", page.locator("#stockListView").is_visible() and page.evaluate("location.hash") == "",
              page.evaluate("location.hash"))
        check("목록 복귀 후 카드 유지", page.locator(".stock-card").count() == card_count,
              str(page.locator(".stock-card").count()))

        # ── 6-1) 해시로 상세 직접 열기 ─────────────────────────────
        direct = ctx.new_page()
        direct.goto(base + f"#stock={probe_sym}", wait_until="networkidle")
        direct.wait_for_timeout(2500)
        check("해시로 상세 직접 열기", direct.locator("#detailWrap").is_visible()
              and direct.locator("#stockName").inner_text() == probe_name,
              direct.locator("#stockName").inner_text())
        check("직접 연 상세도 차트 렌더", direct.locator("#priceChart canvas").count() > 0)
        direct.close()

        # ── 6-2) 스윙 관점 요약 카드 ───────────────────────────────
        if swing_data["picked"]:
            sw_sym = swing_data["picked"][0]
            sw_page = ctx.new_page()
            sw_page.set_viewport_size({"width": 1440, "height": 1000})
            sw_page.goto(base + "#stock=" + urllib.parse.quote(sw_sym), wait_until="networkidle")
            sw_page.wait_for_timeout(2400)
            sw = sw_page.evaluate("window.Data.swingOf(decodeURIComponent(location.hash.replace(/^#stock=/, '')))")
            card_text = sw_page.locator("#swingCard").inner_text() if sw_page.locator("#swingCard").is_visible() else ""
            check("스윙 상세 카드 표시", sw_page.locator("#swingCard").is_visible() and bool(sw),
                  sw_sym)
            check("스윙 카드에 유형·기간", sw["label"] in card_text and sw["period"] in card_text, card_text[:120])
            check("스윙 카드에 이유·매수 구간·손절선",
                  ("참고 매수 구간" in card_text) and ("이탈(손절) 기준선" in card_text)
                  and (sw["reason"].split(" · ")[0] in card_text),
                  card_text[:160])
            check("헤더 스윙 배지", sw_page.locator("#stockSwing").is_visible()
                  and sw["label"] in sw_page.locator("#stockSwing").inner_text(),
                  sw_page.locator("#stockSwing").inner_text())
            check("스윙 카드 가로 넘침 없음", sw_page.evaluate("""() => {
              const el = document.getElementById('swingCard');
              if (!el) return false;
              const box = el.getBoundingClientRect();
              return box.width > 0 && box.right <= window.innerWidth + 1;
            }"""))
            sw_page.locator("#swingCard").screenshot(path=os.path.join(SHOTS, "06b-swing-card.png"))
            sw_page.close()

            skip_sym = page.evaluate("""() => {
              const s = window.Data.indexList.find((x) => !window.Data.swingOf(x) && window.Data.swingSkipOf(x));
              return s || null;
            }""")
            if skip_sym:
                sk = ctx.new_page()
                sk.goto(base + "#stock=" + urllib.parse.quote(skip_sym), wait_until="networkidle")
                sk.wait_for_timeout(2200)
                skip_text = sk.locator("#swingCard").inner_text() if sk.locator("#swingCard").is_visible() else ""
                check("비추천 종목은 사유 한 줄", "스윙 추천 아님" in skip_text and len(skip_text) < 160, skip_text[:120])
                check("비추천 종목은 배지 없음", sk.locator("#stockSwing").is_hidden())
                sk.close()

        # ── 7) 상세: 기간/봉/이동평균 토글 + 신호 ───────────────────
        if not page.locator("#detailWrap").is_visible():
            page.locator(".stock-card").first.click()
            page.wait_for_timeout(2200)
        page.click('#intervalSeg button[data-interval="w"]')
        page.click('#rangeSeg button[data-range="2y"]')
        page.wait_for_timeout(900)
        check("주봉 전환", "주" in page.locator("#volumeNote").inner_text(), page.locator("#volumeNote").inner_text())
        page.locator("#stockLayout .chart-card").screenshot(path=os.path.join(SHOTS, "03-weekly-2y.png"))
        page.click('#maSeg button[data-ma="5"]')
        page.wait_for_timeout(400)
        check("MA5 토글 해제", page.get_attribute('#maSeg button[data-ma="5"]', "aria-pressed") == "false")
        page.click('#maSeg button[data-ma="5"]')
        page.click('#intervalSeg button[data-interval="d"]')
        page.click('#rangeSeg button[data-range="1y"]')
        page.wait_for_timeout(700)

        badge_level = page.locator("#signalBadge .sb-level").inner_text()
        badge_reason = page.locator("#signalBadge .sb-reason").inner_text()
        check("신호 배지 표시", page.locator("#signalBadge").is_visible() and badge_level in ("매수 우위", "중립", "매도 주의"), badge_level)
        check("신호 배지 근거 한 줄", "RSI" in badge_reason and "·" in badge_reason, badge_reason)
        sig_on = page.evaluate("window.Charts._debug().signals")
        check("차트 신호 마커 표시", bool(sig_on) and sig_on["total"] > 0, json.dumps(sig_on, ensure_ascii=False))
        check("신호 토글 기본 ON", page.get_attribute("#signalToggle", "aria-pressed") == "true")
        page.locator("#stockLayout .chart-card").screenshot(path=os.path.join(SHOTS, "04-signals.png"))
        page.locator("#stockLayout .stock-head").screenshot(path=os.path.join(SHOTS, "05-signal-badge.png"))
        page.click("#signalToggle")
        page.wait_for_timeout(500)
        sig_off = page.evaluate("window.Charts._debug().signals")
        check("신호 토글 OFF", bool(sig_off) and sig_off["total"] == 0 and sig_off["computed"] > 0, json.dumps(sig_off, ensure_ascii=False))
        page.click("#signalToggle")
        page.wait_for_timeout(500)
        sig_back = page.evaluate("window.Charts._debug().signals")
        check("신호 토글 ON 복원", bool(sig_back) and sig_back["total"] == sig_on["total"], json.dumps(sig_back, ensure_ascii=False))

        logic = page.evaluate("""(detailSymbol) => {
          const U = window.U;
          const mk = (closes) => closes.map((c, i) => {
            const d = new Date(Date.UTC(2024, 0, 1 + i));
            return { t: d.toISOString().slice(0, 10), o: c, h: c + 1, l: c - 1, c: c, v: 1000 };
          });
          const downThenUp = [];
          for (let i = 0; i < 40; i++) downThenUp.push(100 - i);
          for (let i = 1; i <= 40; i++) downThenUp.push(60 + i * 1.5);
          const upThenDown = [];
          for (let i = 0; i < 40; i++) upThenDown.push(100 + i);
          for (let i = 1; i <= 40; i++) upThenDown.push(140 - i * 1.5);
          const up = U.computeSignals(mk(downThenUp));
          const down = U.computeSignals(mk(upThenDown));
          const spyBars = (window.Data.get(detailSymbol) || {}).candles || [];
          const spy = U.computeSignals(spyBars);
          const gapOk = ['buy', 'sell'].every((type) => {
            const idx = spy.events.filter((e) => e.type === type).map((e) => e.index);
            return idx.every((v, i) => i === 0 || v - idx[i - 1] >= 5);
          });
          const reasonsOk = spy.events.every((e) => e.reasons.length > 0 && e.reasons.every((r) => /골든크로스|데드크로스|RSI/.test(r)));
          const colorsOk = spy.markers.every((m) => m.color === (m.shape === 'arrowUp' ? '#f04452' : '#3182f6') && (m.shape === 'arrowUp' ? m.position === 'belowBar' : m.position === 'aboveBar'));
          const st = U.signalState(spyBars);
          const scoreOk = st.level === (st.score >= 2 ? 'buy' : st.score <= -2 ? 'sell' : 'neutral');
          return {
            buyDetected: up.counts.buy > 0,
            sellDetected: down.counts.sell > 0,
            upReasons: up.events.map((e) => e.reasons.join('/')),
            downReasons: down.events.map((e) => e.reasons.join('/')),
            gapOk, reasonsOk, colorsOk, scoreOk,
            state: { level: st.level, reason: st.reason, score: st.score },
            markerText: Array.from(new Set(spy.markers.map((m) => m.text))).sort(),
            counts: spy.counts,
          };
        }""", probe_sym)
        check("신호 로직: 매수(골든크로스·RSI 반등) 감지", logic["buyDetected"], json.dumps(logic["upReasons"], ensure_ascii=False))
        check("신호 로직: 매도(데드크로스·RSI 이탈) 감지", logic["sellDetected"], json.dumps(logic["downReasons"], ensure_ascii=False))
        check("신호 중복 억제(5봉)", logic["gapOk"])
        check("신호 근거·색상(매수 빨강/매도 파랑)", logic["reasonsOk"] and logic["colorsOk"], json.dumps(logic, ensure_ascii=False))
        check("신호 점수와 배지 일치", logic["scoreOk"], json.dumps(logic["state"], ensure_ascii=False))
        check("신호 마커 텍스트", logic["markerText"] == ["매도", "매수"], str(logic["markerText"]))
        check("신호 안내 문구(투자 권유 아님)", "투자 권유가 아닙니다" in page.locator("body").inner_text())

        # 목록 카드 배지도 같은 점수 규칙을 쓰는지 (차트가 있는 종목)
        badge_sync = page.evaluate("""(sym) => {
          const st = window.Data.get(sym);
          if (!st || !st.candles || !st.candles.length) return { score: null, want: null, trend: null };
          const score = window.U.signalState(st.candles).score;
          const want = score >= 2 ? 'buy' : score <= -2 ? 'sell' : 'neutral';
          return { score, want, trend: st.trend ? st.trend.signal : null };
        }""", probe_sym)
        check("목록·상세 신호 기준 공유", badge_sync["trend"] in (None, badge_sync["want"]), json.dumps(badge_sync, ensure_ascii=False))

        if page.evaluate("window.Data.curation"):
            note = page.locator("#listNote").inner_text()
            check("목록 하단 자동 관리 안내", "자동 관리" in note and "편입" in note, note[:160])

        # ── 8) 테마 ────────────────────────────────────────────────
        page.click("#themeBtn")
        page.wait_for_timeout(600)
        check("라이트 테마 전환", page.evaluate("document.documentElement.dataset.theme") == "light")
        page.screenshot(path=os.path.join(SHOTS, "06-list-light.png"), full_page=True)
        page.click("#themeBtn")
        page.wait_for_timeout(400)

        # ── 9) 검색 → 상세 ─────────────────────────────────────────
        page.fill("#searchInput", "양자")
        page.wait_for_timeout(600)
        kw_symbols = page.evaluate("Array.from(document.querySelectorAll('.search-item')).map((b) => b.dataset.symbol)")
        check("‘양자’ 키워드 검색: 양자 15종목 노출", all(s in kw_symbols for s in QUANTUM_SYMBOLS),
              json.dumps(kw_symbols, ensure_ascii=False))
        check("‘양자’ 검색에 QMCO(스토리지 회사) 없음·QTUM 포함", "QMCO" not in kw_symbols and "QTUM" in kw_symbols,
              json.dumps(kw_symbols, ensure_ascii=False)[:400])
        check("‘양자’ 검색 그룹 안내", "관련 종목" in page.locator("#searchResults .group-title").inner_text(),
              page.locator("#searchResults .group-title").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "07-search-quantum.png"))
        alias_cases = [("아이온큐", "IONQ"), ("리게티", "RGTI"), ("디웨이브", "QBTS"),
                       ("퀀텀컴퓨팅", "QUBT"), ("아르킷", "ARQQ"), ("디파이언스", "QTUM"),
                       ("양자ETF", "QTUM"), ("아이비엠", "IBM")]
        for word, want in alias_cases:
            page.fill("#searchInput", word)
            page.wait_for_timeout(350)
            got = page.evaluate("Array.from(document.querySelectorAll('.search-item')).map((b) => b.dataset.symbol)")
            check(f"한글 별칭 검색 ‘{word}’ → {want}", got[:1] == [want], json.dumps(got, ensure_ascii=False))
        page.fill("#searchInput", probe_ticker)
        page.wait_for_timeout(400)
        page.locator(".search-item").first.click()
        page.wait_for_timeout(2200)
        check("검색 결과 클릭 → 상세", page.locator("#detailWrap").is_visible()
              and page.locator("#stockName").inner_text() == probe_name,
              page.locator("#stockName").inner_text())
        check("검색 이동 후 해시", page.evaluate("location.hash").startswith("#stock="), page.evaluate("location.hash"))

        # ── 10) 메모 저장 + 새로고침 유지 ───────────────────────────
        memo_text = "스모크 테스트 메모 — 3분기 실적 확인 후 분할 매수 검토"
        page.fill("#memo", memo_text)
        page.wait_for_timeout(1200)
        check("메모 자동 저장 표시", "저장됨" in page.locator("#memoStatus").inner_text(), page.locator("#memoStatus").inner_text())
        page.reload(wait_until="load")
        page.wait_for_timeout(2500)
        check("새로고침 후 상세 유지", page.locator("#stockName").inner_text() == probe_name, page.locator("#stockName").inner_text())
        check("새로고침 후 메모 유지", page.input_value("#memo") == memo_text)

        # ── 11) 관심종목 필터 + 목록 밖 종목 ───────────────────────
        page.click("#backToListBtn")
        page.wait_for_timeout(700)
        page.evaluate("window.Store.add('IONQ'); window.Store.add('AAPL')")
        page.click('#filterSeg button[data-filter="watch"]')
        page.wait_for_timeout(600)
        check("관심 필터에 직접 담은 종목 표시", page.locator('.stock-card[data-symbol="IONQ"]').count() == 1)
        outside = page.evaluate("window.Data.inIndex('IONQ')")
        if outside is False:
            check("목록 밖 종목 표시", page.locator('.stock-card[data-symbol="IONQ"] .outside-tag').count() == 1)
        page.locator('.stock-card[data-symbol="IONQ"] .sc-star').click()
        page.wait_for_timeout(500)
        check("관심 필터에서 제거", page.locator('.stock-card[data-symbol="IONQ"]').count() == 0
              and not page.evaluate("window.Store.has('IONQ')"))
        page.click('#filterSeg button[data-filter="all"]')
        page.wait_for_timeout(400)

        # ── 12) 백업 내보내기 ──────────────────────────────────────
        with page.expect_download() as dl:
            page.click("#exportBtn")
        download = dl.value
        path = os.path.join(SHOTS, "backup.json")
        download.save_as(path)
        data = json.load(open(path, encoding="utf-8"))
        check("백업 파일 생성", data.get("app") == "stock-dashboard" and len(data.get("watchlist", [])) >= 1,
              str(len(data.get("watchlist", []))))

        # ── 13) 코인 탭 ───────────────────────────────────────────
        page.click("#tabCoin")
        page.wait_for_timeout(3000)
        check("코인 탭 전환", page.locator("#coinLayout").is_visible() and page.locator("#stockLayout").is_hidden())
        coin_items = page.locator(".coin-card").count()
        check("코인 목록 표시", coin_items > 0, str(coin_items))
        if coin_items:
            page.locator(".coin-card").first.click()
            page.wait_for_timeout(3000)
            check("코인 상세 열림", page.locator("#coinView").is_visible() and page.locator("#coinName").inner_text() != "—",
                  page.locator("#coinName").inner_text())
            check("코인 차트 렌더", page.locator("#coinPriceChart canvas").count() > 0)
            page.screenshot(path=os.path.join(SHOTS, "08-coin.png"), full_page=True)
        page.click("#tabStock")
        page.wait_for_timeout(900)
        check("주식 탭 복귀 = 목록 또는 상세", page.locator("#stockLayout").is_visible())
        check("주식 목록 카드 유지", page.locator("#stockGrid .stock-card").count() == card_count or page.locator("#detailWrap").is_visible(),
              str(page.locator("#stockGrid .stock-card").count()))

        # ── 13b) ⚛️ 양자주 탭 ────────────────────────────────────
        check("탭 바에 양자주 탭", page.locator('#tabNav .tab[data-tab="quantum"]').count() == 1)
        page.click("#tabQuantum")
        page.wait_for_timeout(1500)
        check("양자주 탭 전환", page.locator("#quantumLayout").is_visible()
              and page.locator("#stockLayout").is_hidden() and page.locator("#coinLayout").is_hidden())
        q_hold = page.locator("#qHoldGrid .qcard").count()
        q_extra = page.locator("#qWatchGrid .qcard").count()
        q_kr = page.locator("#qKrGrid .qcard").count()
        check("양자주 보유 카드 6", q_hold == 6, str(q_hold))
        check("양자주 추가 관련주 카드 4", q_extra == 4, str(q_extra))
        check("양자주 국내 양자보안 카드 4", q_kr == 4, str(q_kr))
        check("국내 카드 원화 표기", page.evaluate("""() => {
          const t = Array.from(document.querySelectorAll('#qKrGrid .qcard .qprice')).map((e) => e.textContent.trim());
          return t.length === 4 && t.every((x) => x.endsWith('원'));
        }"""))
        check("보유 배지 = 보유 카드", page.locator("#qHoldGrid .qtag-hold").count() == q_hold
              and page.locator("#qWatchGrid .qtag-hold").count() == 0)
        check("양자주 카드 구성(지지선 2개·MA/RSI·스파크)", page.evaluate("""() => {
          const cards = Array.from(document.querySelectorAll('#quantumLayout .qcard'));
          return cards.length === 14 && cards.every((c) => {
            const lv = c.querySelectorAll('.qlevel').length;
            const ind = c.querySelector('.qinds');
            return !!c.querySelector('.qname') && !!c.querySelector('.qprice')
              && !!c.querySelector('.qstatus') && lv >= 2 && !!c.querySelector('.qspark svg')
              && !!ind && /MA20/.test(ind.textContent) && /RSI/.test(ind.textContent);
          });
        }"""))
        check("양자주 가이드 문구", "20일선 지지" in page.locator("#qGuide").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "10-quantum-tab.png"), full_page=True)
        page.click("#tabStock")
        page.wait_for_timeout(700)

        # ── 13c) ⭐ 종수 관심종목 탭 ────────────────────────────────
        check("탭 바에 종수 관심종목 탭", page.locator('#tabNav .tab[data-tab="watchlist"]').count() == 1)
        page.click("#tabWatchlist")
        page.wait_for_timeout(1500)
        check("관심종목 탭 전환", page.locator("#watchlistLayout").is_visible()
              and page.locator("#stockLayout").is_hidden() and page.locator("#quantumLayout").is_hidden())
        w_hold = page.locator("#wHoldGrid .qcard").count()
        w_watch = page.locator("#wWatchGrid .qcard").count()
        check("관심종목 보유 0(로그인 전 정적) · 지켜보는 12", w_hold == 0 and w_watch == 12, f"{w_hold}/{w_watch}")
        check("관심종목 보유 섹션 숨김(정적 목록)", page.locator("#wHoldSection").is_hidden())
        check("관심종목 카드 심볼 — 보유 먼저, 각 섹션 매수 타이밍 순", page.evaluate(
            "Array.from(document.querySelectorAll('#watchlistLayout .qcard')).map(c=>c.dataset.symbol).join(',')")
            == ",".join(watchlist_timing_order()),
            page.evaluate("Array.from(document.querySelectorAll('#watchlistLayout .qcard')).map(c=>c.dataset.symbol).join(',')"))
        check("관심종목 지켜보는 카드 상태 순서(buy→watch→wait→hot→avoid)", page.evaluate(
            "Array.from(document.querySelectorAll('#wWatchGrid .qcard')).map(c=>c.dataset.tone)")
            == sorted(page.evaluate(
                "Array.from(document.querySelectorAll('#wWatchGrid .qcard')).map(c=>c.dataset.tone)"),
                key=lambda t: TONE_RANK.get(t, TONE_RANK["wait"])))
        check("관심종목 3테마 배지(방산·우주·AI 전력·사이버보안)", page.evaluate("""() => {
          const t = Array.from(document.querySelectorAll('#wWatchGrid .qtag-note')).map((e) => e.textContent.trim());
          return ['방산·우주', 'AI 전력', '사이버보안'].every((k) => t.filter((x) => x === k).length === 2);
        }"""))
        check("관심종목 국내 원·미국 달러 표기", page.evaluate("""() => {
          const t = Array.from(document.querySelectorAll('#watchlistLayout .qprice')).map((e) => e.textContent.trim());
          return t.length === 12 && t.filter((x) => x.endsWith('원')).length === 2
            && t.filter((x) => x.startsWith('$')).length === 10;
        }"""))
        check("관심종목 미국 추천 사유 한 줄", page.evaluate("""() => {
          const lines = Array.from(document.querySelectorAll('#wWatchGrid .w-pick')).map((e) => e.textContent);
          return lines.length === 10 && lines.every((x) => x.indexOf('추천 사유') >= 0);
        }"""))
        check("관심종목 카드 구성(배지·지지선 2개·MA/RSI·스파크)", page.evaluate("""() => {
          const cards = Array.from(document.querySelectorAll('#watchlistLayout .qcard'));
          return cards.length === 12 && cards.every((c) => {
            const ind = c.querySelector('.qinds');
            return !!c.querySelector('.qstatus') && c.querySelectorAll('.qlevel').length >= 2
              && !!c.querySelector('.qspark svg') && !!ind
              && /MA5/.test(ind.textContent) && /MA20/.test(ind.textContent) && /RSI/.test(ind.textContent);
          });
        }"""))
        check("관심종목 보유 배지 0개(정적 목록)", page.locator("#watchlistLayout .qtag-hold").count() == 0)
        check("관심종목 토스 배지도 0개(로그인 전)", page.locator("#watchlistLayout .qtag-toss").count() == 0)
        page.screenshot(path=os.path.join(SHOTS, "10c-watchlist-tab.png"), full_page=True)
        page.click("#tabStock")
        page.wait_for_timeout(700)

        # ── 14) 모바일 ────────────────────────────────────────────
        mob = ctx.new_page()
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.goto(base, wait_until="networkidle")
        mob.wait_for_timeout(2200)
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        cols = mob.evaluate("getComputedStyle(document.querySelector('.stock-grid')).gridTemplateColumns.split(' ').length")
        # 2026-12-09: 폰에서 글자를 키우며 카드를 1열로 풀었다(네이버 카드처럼 한 장씩).
        check("모바일 목록 1열(글자 크기 확대)", cols == 1, str(cols))
        mob.set_viewport_size({"width": 700, "height": 900})
        mob.wait_for_timeout(350)
        cols_tab = mob.evaluate("getComputedStyle(document.querySelector('.stock-grid')).gridTemplateColumns.split(' ').length")
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.wait_for_timeout(350)
        check("태블릿 700px 목록 다열 유지", cols_tab >= 2, str(cols_tab))
        check("모바일에서도 전체 목록", mob.locator(".stock-card").count() == card_count, str(mob.locator(".stock-card").count()))
        check("모바일 필터 줄에 스윙 버튼", mob.locator('#filterSeg button[data-filter="swing"]').is_visible())
        check("모바일 필터 가로 넘침 없음", mob.evaluate("""() => {
          const seg = document.getElementById('filterSeg');
          return !!seg && seg.getBoundingClientRect().right <= window.innerWidth + 1;
        }"""))
        check("모바일 스윙 필터 동작", mob.evaluate("""() => {
          const btn = document.querySelector('#filterSeg button[data-filter="swing"]');
          btn.click();
          const cards = Array.from(document.querySelectorAll('.stock-card'));
          return cards.length > 0 && cards.every((c) => c.querySelector('.swing-tag'))
            && cards.length === Number(document.getElementById('cntSwing').textContent);
        }"""))
        mob.wait_for_timeout(400)
        mob.screenshot(path=os.path.join(SHOTS, "09a-mobile-swing.png"), full_page=True)
        mob.locator('#filterSeg button[data-filter="all"]').click()
        mob.wait_for_timeout(350)
        mob.locator(".stock-card").first.click()
        mob.wait_for_timeout(2200)
        check("모바일 카드 → 상세", mob.locator("#detailWrap").is_visible() and mob.locator("#priceChart canvas").count() > 0)
        check("모바일 상세 가로 스크롤 없음", mob.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1)
        check("모바일 상세에 신호 백테스트 카드", mob.evaluate("""() => {
          const c = Array.from(document.querySelectorAll('#metrics .metric')).find(
            (el) => el.textContent.indexOf('신호 백테스트') >= 0);
          if (!c) return false;
          const box = c.getBoundingClientRect();
          return box.width > 0 && box.right <= window.innerWidth + 1 && box.height > 0;
        }"""))
        check("모바일 필터 줄에 스윙 버튼", mob.locator('#filterSeg button[data-filter="swing"]').count() == 1)
        mob.screenshot(path=os.path.join(SHOTS, "09-mobile-detail.png"), full_page=True)
        mob.locator("#metrics").screenshot(path=os.path.join(SHOTS, "09b-mobile-metrics.png"))

        # 모바일 양자주 탭
        mob.click("#tabQuantum")
        mob.wait_for_timeout(1200)
        check("모바일 양자주 탭 진입", mob.locator("#quantumLayout").is_visible())
        check("모바일 양자주 가로 스크롤 없음",
              mob.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1)
        check("모바일 양자주 보유 카드", mob.locator("#qHoldGrid .qcard").count() == 6,
              str(mob.locator("#qHoldGrid .qcard").count()))
        mob.screenshot(path=os.path.join(SHOTS, "10b-quantum-mobile.png"), full_page=True)

        # 모바일 종수 관심종목 탭
        mob.click("#tabWatchlist")
        mob.wait_for_timeout(1200)
        check("모바일 관심종목 탭 진입", mob.locator("#watchlistLayout").is_visible())
        check("모바일 관심종목 가로 스크롤 없음",
              mob.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1)
        check("모바일 관심종목 카드 12", mob.locator("#watchlistLayout .qcard").count() == 12,
              str(mob.locator("#watchlistLayout .qcard").count()))
        check("모바일 탭 4개 한 줄", mob.evaluate("""() => {
          const btns = Array.from(document.querySelectorAll('#tabNav .tab'));
          return btns.length === 4 && new Set(btns.map((b) => Math.round(b.getBoundingClientRect().top))).size === 1;
        }"""))
        mob.screenshot(path=os.path.join(SHOTS, "10d-watchlist-mobile.png"), full_page=True)
        mob.close()

        check("콘솔 오류 없음", len(errors) == 0, "; ".join(errors[:3]))

        # ── 15) 기존 localStorage(5종목) → 양자 병합 ───────────────
        legacy = browser.new_context(viewport={"width": 1280, "height": 900})
        lp = legacy.new_page()
        # 주의: 페이지 스크립트보다 먼저 도는 init script 는 화살표 함수 문자열이
        # 실행되지 않는 Playwright 빌드가 있어 일반 문장으로 쓴다.
        lp.add_init_script("""
          if (!localStorage.getItem('test.legacySeeded')) {
            localStorage.setItem('test.legacySeeded', '1');
            localStorage.setItem('sajong.v1', JSON.stringify({
              version: 1,
              watchlist: ['005930.KS', '000660.KS', 'AAPL', 'NVDA', 'TSLA'].map(function (s) { return { symbol: s, addedAt: null }; }),
              memos: {}, settings: { selected: '005930.KS' },
            }));
          }
        """)
        lp.goto(base, wait_until="networkidle")
        lp.wait_for_timeout(2500)
        merged_syms = lp.evaluate("window.Store.watchlist.map((w) => w.symbol)")
        legacy_five = ["005930.KS", "000660.KS", "AAPL", "NVDA", "TSLA"]
        avail_quantum = lp.evaluate(
            "() => window.APP_CONFIG.quantumSymbols.filter((s) => window.Data.has(s) && !"
            "['005930.KS','000660.KS','AAPL','NVDA','TSLA'].includes(s))"
        )
        check("기존 5종목 + 양자(목록에 있는 종목) 병합", len(merged_syms) == 5 + len(avail_quantum),
              json.dumps(merged_syms, ensure_ascii=False))
        check("병합 시 기존 순서 유지", merged_syms[:5] == legacy_five, json.dumps(merged_syms[:6], ensure_ascii=False))
        check("병합 플래그 저장", lp.evaluate("localStorage.getItem('jungjs_quantum_v1_merged')") == "1")

        drop_sym = merged_syms[-1]
        lp.locator('#filterSeg button[data-filter="watch"]').click()
        lp.wait_for_timeout(600)
        lp.locator(f'.stock-card[data-symbol="{drop_sym}"] .sc-star').click()
        lp.wait_for_timeout(800)
        lp.reload(wait_until="networkidle")
        lp.wait_for_timeout(2500)
        after_reload = lp.evaluate("window.Store.watchlist.map((w) => w.symbol)")
        check("삭제한 종목이 다시 붙지 않음", drop_sym not in after_reload and len(after_reload) == len(merged_syms) - 1,
              json.dumps(after_reload, ensure_ascii=False))
        legacy.close()

        # ── 16) /auto ↔ 메인 페이지 오가기 ───────────────────────
        navctx = browser.new_context(viewport={"width": 1280, "height": 900})
        np = navctx.new_page()
        np.goto(base + "auto.html", wait_until="domcontentloaded")
        np.wait_for_timeout(800)
        # 로그인 게이트는 서버 응답이 필요하므로, 탭 영역만 보이게 해서 DOM 을 확인한다.
        np.evaluate("""
          () => {
            ['loadingCard', 'gateCard', 'deniedCard'].forEach(function (id) {
              var el = document.getElementById(id); if (el) el.hidden = true;
            });
            var board = document.getElementById('board'); if (board) board.hidden = false;
          }
        """)
        np.wait_for_timeout(200)
        home_tab = np.locator(".auto-tabsbar a.auto-tab-link")
        check("/auto 탭바에 메인 페이지 탭", home_tab.count() == 1)
        check("/auto 메인 페이지 탭 링크 = /",
              (home_tab.first.get_attribute("href") or "") in ("./", "/") and
              "메인" in home_tab.first.inner_text(),
              str(home_tab.first.get_attribute("href")))
        check("/auto 탭 순서: 메인 → 봇 제어 → 토스 종목",
              np.evaluate("""
                () => {
                  const labels = Array.from(document.querySelectorAll('.auto-tabsbar .auto-tab'))
                      .map((el) => el.innerText.replace(/\\s+/g, ' ').trim());
                  return labels.length === 3 && labels[0].includes('메인')
                      && labels[1].includes('봇 제어') && labels[2].includes('토스 종목');
                }
              """))
        check("/auto 상단 이동 표시(주식 링크)",
              np.locator('.auto-crumb a[href="./"]').count() == 1)
        home_tab.first.click()
        np.wait_for_load_state("domcontentloaded")
        np.wait_for_timeout(1200)
        check("/auto 메인 페이지 탭 클릭 → 메인으로 이동",
              np.url.rstrip("/").endswith(str(port)) and np.locator("#tabStock").is_visible(),
              np.url)
        auto_link = np.locator("#autoNavLink")
        check("메인 헤더에 자동매매 링크", auto_link.count() == 1 and (auto_link.get_attribute("href") or "") == "auto",
              str(auto_link.get_attribute("href") if auto_link.count() else None))
        # 2026-12-10 제보 회귀 — 손절 칸에 양수만 쳐도 −로 맞춰 저장하게 하는 장치가
        # 실제 배포되는 파일에 있고, 캐시 버전이 함께 올라갔는지(폰 브라우저가 옛 auto.js 를
        # 계속 쓰지 않게) 확인한다.
        auto_html = open(os.path.join(ROOT, "auto.html"), encoding="utf-8").read()
        auto_js = open(os.path.join(ROOT, "assets", "js", "auto.js"), encoding="utf-8").read()
        check("/auto 손절 칸 부호 정규화 구현", "cfgFixSign" in auto_js and "cfg-sign" in auto_js,
              "auto.js 에 cfgFixSign/cfg-sign 없음")
        ver_js = re.search(r"auto\.js\?v=([\w.-]+)", auto_html)
        ver_css = re.search(r"auto\.css\?v=([\w.-]+)", auto_html)
        check("/auto 캐시 버전(auto.js = auto.css, 20261210-7 이상)",
              bool(ver_js) and bool(ver_css) and ver_js.group(1) == ver_css.group(1)
              and ver_js.group(1).replace("-", "").isdigit()
              and int(ver_js.group(1).replace("-", "")) >= 202612107,
              f"{ver_js.group(1) if ver_js else None} / {ver_css.group(1) if ver_css else None}")
        navctx.close()

        browser.close()

    httpd.shutdown()

    passed = sum(1 for _, ok, _ in checks if ok)
    print(f"\n결과: {passed}/{len(checks)} 통과")
    failed = [c for c in checks if not c[1]]
    if failed:
        print("실패 항목:")
        for name, _, detail in failed:
            print(f"  - {name} ({detail})")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
