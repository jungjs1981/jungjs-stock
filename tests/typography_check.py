#!/usr/bin/env python3
"""
모바일 글자 크기 검사 (2026-12-09 · 2차 확대)

사용자 요청: "폰에서 글자가 너무 작아서 안 보인다" → "근데 글씨 크기가 작아 나이제 나이가 ㅜㅜ"
네이버 앱 날씨·코스피 카드 수준을 기준으로 잡았다.
  · 주요 숫자·종목명 18~21px 이상
  · 보조 글자(등락률·평단·거래대금·지표 라벨·탭·버튼) 14~15px
  · 배지·태그·칩 13~13.5px (2차에서 11~12px대를 모두 끌어올림)
  · 화면에 보이는 글씨 중 12.5px 미만은 없어야 한다(전체 훑기).
  · 390/360/320px 에서 가로 넘침·탭 잘림·칩 겹침이 없어야 한다.

실제 Chromium을 390x844(폰)로 띄워 모든 탭의 getComputedStyle(fontSize)를 읽고,
가로 스크롤·글자 잘림 없이 목표 크기에 닿았는지 확인한다.
코인·한투·토스 보유 줄은 서버 응답 모양 그대로를 테스트 주입해 확인한다.
데스크톱(1440)은 기존 크기·다열 그리드가 그대로인지 회귀 검사만 한다.

준비:  pip install playwright && python -m playwright install chromium
실행:  python tests/typography_check.py
결과 스크린샷: screenshots/100-* ~ 107-*
"""
from __future__ import annotations

import functools
import http.server
import os
import socket
import socketserver
import sys
import threading

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

# 샌드박스에서 chromium 이 요구하는 라이브러리(libnspr4 등)를 작업폴더에서 찾도록 한다.
for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu",
                "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.path.dirname(HERE), "public")
SHOTS = os.path.join(os.path.dirname(HERE), "screenshots")

checks: list[tuple[str, bool, str]] = []

# 서버 응답 모양 그대로의 보유 종목 (로그인 없이 보유 줄·거래소 칩을 확인하려고 주입한다)
COIN_HOLDINGS = [
    {"symbol": "ESP", "market": "KRW-ESP", "ticker": "ESP", "name": "에스프레소", "currency": "KRW",
     "exchange": "bithumb", "exchange_label": "빗썸", "qty": "75.18796992", "entry_price": "133",
     "last_price": "133", "return_pct": "0.00", "strategy": "단기", "strategy_label": "단기 스윙",
     "bot": "bithumb-trader", "bot_label": "빗썸 스윙"},
    {"symbol": "ESP", "market": "KRW-ESP", "ticker": "ESP", "name": "에스프레소", "currency": "KRW",
     "exchange": "upbit", "exchange_label": "업비트", "qty": "75.18796992", "entry_price": "133",
     "last_price": "132", "return_pct": "-0.75", "strategy": "단기", "strategy_label": "단기 스윙",
     "bot": "upbit-trader", "bot_label": "업비트 스윙"},
]
KIS_HOLDINGS = [
    {"symbol": "AAPL", "name": "애플", "market": "US", "currency": "USD", "qty": "1",
     "entry_price": "240.10", "last_price": "251.20", "return_pct": "4.62",
     "bot": "kis-us", "bot_label": "한투 미국 스윙"},
]
TOSS_HOLDINGS = [
    {"symbol": "QTEX", "name": "큐트렉스", "marketCountry": "US", "currency": "USD",
     "quantity": "116", "averagePurchasePrice": "0.9723", "lastPrice": "0.799",
     "purchaseAmount": "112.79", "marketValue": {"amount": "92.68", "amountAfterCost": "92.68"},
     "profitLoss": {"amount": "-20.11", "amountAfterCost": "-20.11",
                    "rate": "-17.83", "rateAfterCost": "-17.98"},
     "dailyProfitLoss": {"amount": "0", "rate": "0"}, "cost": {"commission": "0", "tax": None}},
]
TOSS_META = {"now": "2026-12-09T12:49:23+09:00",
             "fx": {"usdkrw": 1317.66, "at": "2026-12-09T12:49:23+09:00", "source": "Yahoo"},
             "totals": {"total_usd": "3305.66", "total_krw": "49987",
                        "profit_loss_after_cost_usd": "307.71"}}


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def font_px(page, selector: str):
    """첫 요소의 계산된 글자 크기(px). 요소가 없으면 None."""
    return page.evaluate(
        """(sel) => {
             const el = document.querySelector(sel);
             return el ? parseFloat(getComputedStyle(el).fontSize) : null;
           }""", selector)


def expect_sizes(page, group: str, table: list[tuple[str, str, float]]) -> None:
    """(라벨, 선택자, 최소 px) 표를 돌며 크기를 확인한다."""
    for label, sel, least in table:
        px = font_px(page, sel)
        ok = px is not None and px >= least - 0.01
        check(f"{group} · {label} {least:g}px 이상", ok,
              "요소 없음" if px is None else f"{px:g}px")


def expect_sizes_any(page, group: str, table: list[tuple[str, str, float]]) -> None:
    """선택자에 요소가 없으면 건너뛰는 판(카드에 보유·승률 칩이 없을 수 있다)."""
    for label, sel, least in table:
        px = font_px(page, sel)
        if px is None:
            continue
        check(f"{group} · {label} {least:g}px 이상", px >= least - 0.01, f"{px:g}px")


def no_overflow(page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def check_overflow(page, label: str) -> None:
    over = no_overflow(page)
    check(f"{label} · 가로 넘침 없음", over <= 1, f"overflow={over}px")


def first_screen_shot(page, name: str, full: bool = False) -> None:
    os.makedirs(SHOTS, exist_ok=True)
    page.screenshot(path=os.path.join(SHOTS, name), full_page=full)


def clipped_count(page, selector: str, limit: int = 6) -> int:
    """말줄임(...)으로 잘린 요소 수 — 글자를 키워 넘치는지 본다."""
    return page.evaluate(
        """([sel, limit]) => {
             return Array.from(document.querySelectorAll(sel)).slice(0, limit)
               .filter((el) => el.scrollWidth > el.clientWidth + 1).length;
           }""", [selector, limit])


def tiny_text(page, min_px: float = 12.5) -> list[dict]:
    """화면에 보이는 글씨 중 min_px 미만인 요소 — 2차 확대 뒤 남은 작은 글씨 찾기."""
    return page.evaluate(
        """(minPx) => {
             const out = [];
             const seen = new Set();
             document.querySelectorAll('body *').forEach((el) => {
               const cs = getComputedStyle(el);
               if (cs.display === 'none' || cs.visibility === 'hidden') return;
               if (parseFloat(cs.opacity) === 0) return;
               const r = el.getBoundingClientRect();
               if (r.width < 2 || r.height < 2) return;
               let own = '';
               el.childNodes.forEach((n) => { if (n.nodeType === 3) own += n.textContent; });
               own = own.trim();
               if (!own) return;
               const px = parseFloat(cs.fontSize);
               if (px >= minPx - 0.01) return;
               const cls = el.tagName.toLowerCase()
                 + (typeof el.className === 'string' && el.className.trim()
                    ? '.' + el.className.trim().split(/\\s+/).join('.') : '');
               if (seen.has(cls)) return;
               seen.add(cls);
               out.push({ sel: cls, px: Math.round(px * 10) / 10, text: own.slice(0, 24) });
             });
             return out;
           }""", min_px)


def check_no_tiny_text(page, label: str, min_px: float = 12.5) -> None:
    tiny = tiny_text(page, min_px)
    check(f"{label} · {min_px:g}px 미만 글씨 없음", not tiny,
          ", ".join(f"{t['sel']}={t['px']}px({t['text']})" for t in tiny[:6]))


def run(p) -> int:
    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    httpd.allow_reuse_address = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/"

    browser = p.chromium.launch(args=["--no-sandbox"])
    try:
        # ── 폰 390x844 ──────────────────────────────────────────
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(base, wait_until="networkidle")
        page.wait_for_selector(".stock-card", timeout=20000)
        # 한투 보유 줄(평단·수량)도 이 화면에서 함께 재도록 보유 종목을 넣는다
        page.evaluate("(items) => window.Holdings.__test.injectForTest(items)", KIS_HOLDINGS)
        page.wait_for_timeout(1500)

        check_overflow(page, "주식 목록")
        cols = page.evaluate(
            "getComputedStyle(document.querySelector('.stock-grid')).gridTemplateColumns.split(' ').length")
        check("모바일 목록 카드 1열", cols == 1, f"{cols}열")
        expect_sizes(page, "주식 목록", [
            ("종목명", ".sc-name", 18),
            ("현재가", ".sc-price", 20),
            ("등락률", ".sc-chg", 14),
            ("시장·티커", ".sc-meta", 13.5),
            ("시장 배지", ".sc-meta .tag", 13),
            ("탭", "#tabNav .tab", 14),
            ("검색창", "#searchInput", 15),
            ("툴 버튼(종목 추가)", "#addBtn", 14),
            ("필터 칩", '#filterSeg button[data-filter="all"]', 14),
            ("정렬 탭", '#sortSeg button[data-sort="signal"]', 14),
            ("목록 안내", ".list-note", 14),
        ])
        expect_sizes_any(page, "주식 목록", [
            ("신호 배지", ".sig-badge", 13.5),
            ("승률 칩", ".bt-chip", 13),
            ("스윙 태그", ".swing-tag", 13),
            ("보유 평단 줄", ".sc-hold", 14.5),
        ])
        check("모바일 목록 · 종목명 잘림 없음", clipped_count(page, ".sc-name") == 0,
              f"{clipped_count(page, '.sc-name')}개 잘림")
        tabs_line = page.evaluate("""() => {
          const btns = Array.from(document.querySelectorAll('#tabNav .tab'));
          return btns.length === 4 && new Set(btns.map((b) => Math.round(b.getBoundingClientRect().top))).size === 1;
        }""")
        check("모바일 · 탭 4개 한 줄", tabs_line)
        check_no_tiny_text(page, "주식 목록")
        first_screen_shot(page, "100-mobile390-stock-list.png")
        first_screen_shot(page, "100b-mobile390-stock-list-full.png", full=True)

        # ── 종목 상세 ──────────────────────────────────────────
        page.locator(".stock-card").first.click()
        page.wait_for_selector("#priceChart canvas", timeout=20000)
        page.wait_for_timeout(1200)
        check_overflow(page, "종목 상세")
        expect_sizes(page, "종목 상세", [
            ("종목명", "#stockName", 22),
            ("현재가", ".quote-price", 28),
            ("등락", ".quote-change", 15),
            ("전일 종가 줄", ".quote-sub", 14),
            ("지표 이름", ".metric .k", 14),
            ("지표 값", ".metric .v", 18),
            ("지표 보조", ".metric .s", 14),
            ("차트 기간 버튼", "#rangeSeg button", 13.5),
            ("차트 범례", ".chart-legend", 13.5),
            ("메모 제목", ".memo-head h3", 14),
            ("뒤로 버튼", "#backToListBtn", 13.5),
            ("시장 배지", ".badge", 13),
        ])
        check_no_tiny_text(page, "종목 상세")
        first_screen_shot(page, "101-mobile390-stock-detail.png")
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(300)
        first_screen_shot(page, "101b-mobile390-stock-detail-top.png")

        # ── 코인 탭 ────────────────────────────────────────────
        page.click("#tabStock")
        page.wait_for_timeout(300)
        page.click("#tabCoin")
        page.wait_for_selector(".coin-card", timeout=20000)
        page.evaluate("(items) => window.CoinHoldings.__test.injectForTest(items)", COIN_HOLDINGS)
        page.wait_for_timeout(900)
        check_overflow(page, "코인 탭")
        ccols = page.evaluate(
            "getComputedStyle(document.querySelector('.coin-grid')).gridTemplateColumns.split(' ').length")
        check("모바일 코인 카드 1열", ccols == 1, f"{ccols}열")
        expect_sizes(page, "코인 목록", [
            ("코인 이름", ".coin-card .sc-name", 18),
            ("코인 현재가", ".coin-card .sc-price", 20),
            ("코인 등락", ".coin-card .sc-chg", 14),
            ("코인 거래대금", ".coin-card .coin-value", 14.5),
            ("거래대금 비중", ".coin-card .cv-split", 13),
            ("코인 순위 배지", ".coin-card .coin-rank", 13),
            ("코인 검색", "#coinSearchInput", 15),
            ("코인 필터", '#coinFilterSeg button[data-filter="all"]', 14),
            ("코인 정렬", '#coinSortSeg button[data-sort="value"]', 14),
            ("보유 평단 줄", ".coin-card .hold-line", 15),
            ("거래소 칩(빗썸)", ".coin-card .ex-chip.is-bithumb", 13),
            ("거래소 칩(업비트)", ".coin-card .ex-chip.is-upbit", 13),
        ])
        chips = page.evaluate("""() => {
          const card = document.querySelector('.coin-card[data-market="KRW-ESP"]');
          const chips = Array.from(card.querySelectorAll('.sc-hold .ex-chip'));
          return chips.map((c) => ({
            label: c.textContent.trim(),
            cls: c.className,
            color: getComputedStyle(c).color,
            bg: getComputedStyle(c).backgroundColor,
            weight: getComputedStyle(c).fontWeight,
          }));
        }""")
        check("에스프레소 보유 줄에 거래소 칩 2개", len(chips) == 2,
              str([c["label"] for c in chips]))
        check("빗썸 칩 = 주황 계열", any("is-bithumb" in c["cls"] and c["label"] == "빗썸" for c in chips),
              str(chips))
        check("업비트 칩 = 파랑 계열", any("is-upbit" in c["cls"] and c["label"] == "업비트" for c in chips),
              str(chips))
        colors = {c["label"]: (c["color"], c["bg"]) for c in chips}
        check("두 거래소 칩 색이 서로 다름",
              len(colors.get("빗썸", ()) and colors.get("업비트", ())) == 2
              and colors["빗썸"] != colors["업비트"], str(colors))
        check("거래소 칩 굵기 700 이상", all(int(c["weight"]) >= 700 for c in chips),
              str([c["weight"] for c in chips]))
        check("모바일 코인 목록 · 이름 잘림 없음", clipped_count(page, ".coin-card .sc-name") == 0,
              f"{clipped_count(page, '.coin-card .sc-name')}개 잘림")
        check_no_tiny_text(page, "코인 목록")
        first_screen_shot(page, "102-mobile390-coin.png")
        first_screen_shot(page, "102b-mobile390-coin-holdings.png", full=True)

        # ── 코인 상세 (💼 보유 중 카드) ─────────────────────────
        page.locator('.coin-card[data-market="KRW-ESP"]').click()
        page.wait_for_selector("#coinHoldCard", timeout=20000)
        page.wait_for_timeout(900)
        check_overflow(page, "코인 상세")
        expect_sizes(page, "코인 상세 보유 카드", [
            ("보유 제목", ".chc-head", 15),
            ("거래소 칩", ".chc-top .ex-chip", 13),
            ("전략 태그", ".chc-tag", 13),
            ("수량·평단 줄", ".chc-sub", 15),
        ])
        detail_chips = page.evaluate(
            "Array.from(document.querySelectorAll('.chc-top .ex-chip')).map((c) => c.className)")
        check("상세 보유 카드에 빗썸·업비트 칩", sum("is-bithumb" in c for c in detail_chips) >= 1
              and sum("is-upbit" in c for c in detail_chips) >= 1, str(detail_chips))
        check_no_tiny_text(page, "코인 상세")
        page.locator("#coinHoldCard").screenshot(path=os.path.join(SHOTS, "102c-mobile390-coin-hold-card.png"))
        page.click("#coinBackBtn")
        page.wait_for_timeout(600)

        # ── 양자주 탭 ──────────────────────────────────────────
        page.click("#tabQuantum")
        page.wait_for_selector("#qHoldGrid .qcard", timeout=20000)
        page.evaluate("([items, meta]) => window.TossHoldings.__test.injectForTest(items, meta)",
                      [TOSS_HOLDINGS, TOSS_META])
        page.wait_for_timeout(900)
        check_overflow(page, "양자주 탭")
        expect_sizes(page, "양자주", [
            ("탭 제목", ".q-head h1", 20),
            ("종목명", "#qHoldGrid .qname", 17),
            ("현재가", "#qHoldGrid .qprice", 18),
            ("등락", "#qHoldGrid .qchg", 14),
            ("상태 배지", "#qHoldGrid .qstatus", 13.5),
            ("티커", "#qHoldGrid .qticker", 13.5),
            ("보유 태그", "#qHoldGrid .qtag", 13),
            ("지지선 이름", "#qHoldGrid .qk", 14.5),
            ("지지선 값", "#qHoldGrid .qv", 14),
            ("지표 줄", "#qHoldGrid .qinds", 14),
            ("섹션 제목", ".q-section-head h2", 16),
            ("토스 합산 바", ".qtoss-head", 14.5),
            ("토스 합산 이름", ".qtoss-k", 13.5),
            ("내 평단 이름", "#qHoldGrid .qown-k", 13.5),
            ("보유 수량", "#qHoldGrid .qown-qty", 14),
        ])
        check_no_tiny_text(page, "양자주")
        first_screen_shot(page, "103-mobile390-quantum.png", full=True)

        # ── 종수 관심종목 탭 ───────────────────────────────────
        page.click("#tabWatchlist")
        page.wait_for_selector("#wWatchGrid .qcard", timeout=20000)
        page.wait_for_timeout(900)
        check_overflow(page, "관심종목 탭")
        expect_sizes(page, "관심종목", [
            ("종목명", "#watchlistLayout .qname", 17),
            ("현재가", "#watchlistLayout .qprice", 18),
            ("지지선 값", "#watchlistLayout .qv", 14),
            ("지지선 이름", "#watchlistLayout .qk", 14.5),
            ("티커", "#watchlistLayout .qticker", 13.5),
        ])
        check_no_tiny_text(page, "관심종목")
        first_screen_shot(page, "104-mobile390-watchlist.png", full=True)
        ctx.close()

        # ── 좁은 폰 360px — 넘침·잘림만 회귀 ───────────────────
        nctx = browser.new_context(viewport={"width": 360, "height": 800}, is_mobile=True,
                                   has_touch=True, device_scale_factor=2)
        np_ = nctx.new_page()
        np_.goto(base, wait_until="networkidle")
        np_.wait_for_selector(".stock-card", timeout=20000)
        np_.wait_for_timeout(1200)
        check_overflow(np_, "360px 주식 목록")
        np_.click("#tabCoin")
        np_.wait_for_selector(".coin-card", timeout=20000)
        np_.evaluate("(items) => window.CoinHoldings.__test.injectForTest(items)", COIN_HOLDINGS)
        np_.wait_for_timeout(800)
        check_overflow(np_, "360px 코인 목록")
        np_.click("#tabQuantum")
        np_.wait_for_selector("#qHoldGrid .qcard", timeout=20000)
        np_.wait_for_timeout(700)
        check_overflow(np_, "360px 양자주")
        nctx.close()

        # ── 아주 좁은 폰 320px — 탭 4개가 칩과 겹치지 않고 글자가 잘리지 않는지 ──
        wctx = browser.new_context(viewport={"width": 320, "height": 800}, is_mobile=True,
                                   has_touch=True, device_scale_factor=2)
        wp = wctx.new_page()
        wp.goto(base, wait_until="networkidle")
        wp.wait_for_selector(".stock-card", timeout=20000)
        wp.wait_for_timeout(900)
        check_overflow(wp, "320px 주식 목록")
        geo = wp.evaluate("""() => {
          const tabs = document.querySelector('#tabNav').getBoundingClientRect();
          const chip = document.querySelector('#dataChip').getBoundingClientRect();
          const overlap = !(tabs.right <= chip.left || chip.right <= tabs.left
                            || tabs.bottom <= chip.top || chip.bottom <= tabs.top);
          const clipped = Array.from(document.querySelectorAll('#tabNav .tab'))
            .filter((b) => b.scrollWidth > b.clientWidth + 1).length;
          return { overlap, clipped, tabs: [Math.round(tabs.left), Math.round(tabs.right)],
                   chip: [Math.round(chip.left), Math.round(chip.right)] };
        }""")
        check("320px · 탭 4개 글자 잘림 없음", geo["clipped"] == 0, str(geo))
        check("320px · 탭과 데이터 칩이 겹치지 않음", not geo["overlap"], str(geo))
        wctx.close()

        # ── 데스크톱 회귀(그대로여야 한다) ─────────────────────
        dctx = browser.new_context(viewport={"width": 1440, "height": 1000})
        dpage = dctx.new_page()
        dpage.goto(base, wait_until="networkidle")
        dpage.wait_for_selector(".stock-card", timeout=20000)
        dpage.wait_for_timeout(1200)
        check_overflow(dpage, "데스크톱 목록")
        dcols = dpage.evaluate(
            "getComputedStyle(document.querySelector('.stock-grid')).gridTemplateColumns.split(' ').length")
        check("데스크톱 목록 다열 유지(5열 이상)", dcols >= 5, f"{dcols}열")
        for label, sel, want in [("종목명", ".sc-name", 13.5), ("현재가", ".sc-price", 16),
                                 ("탭", "#tabNav .tab", 13)]:
            px = font_px(dpage, sel)
            check(f"데스크톱 · {label} {want:g}px 유지", px is not None and abs(px - want) < 0.01,
                  "요소 없음" if px is None else f"{px:g}px")
        dpage.screenshot(path=os.path.join(SHOTS, "107-desktop1440-stock-list.png"))
        dctx.close()

        # ── /auto (로그인·API 대역) ────────────────────────────
        try:
            import auto_mobile_check as amc  # 같은 tests/ 폴더 — 로그인·API 목업 재사용
        except Exception as exc:  # pragma: no cover
            check("/auto 검사 준비", False, f"auto_mobile_check 불러오기 실패: {exc}")
        else:
            actx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                       has_touch=True, device_scale_factor=2)
            ap = actx.new_page()
            amc.stub_routes(ap)
            ap.goto(base + "auto.html", wait_until="domcontentloaded")
            ap.wait_for_selector(".bot-card", timeout=15000)
            ap.wait_for_timeout(600)
            check_overflow(ap, "/auto 봇 제어")
            expect_sizes(ap, "/auto 봇 제어", [
                ("페이지 제목", ".auto-summary h1", 18),
                ("봇 이름", ".bot-head h2", 16),
                ("탭", ".auto-tab", 14),
                ("상태 배지", ".state-pill", 13),
                ("규칙 펼치기 줄", ".bot-more", 13),
            ])
            ap.locator(".bot-more").first.click()
            ap.wait_for_timeout(400)
            expect_sizes(ap, "/auto 봇 규칙", [
                ("운영 정보", ".bot-meta", 14),
                ("규칙 문장", ".bot-rules li", 14),
            ])
            # ⚙️ 전체 봇 세부 수치 설정 — 묶음·봇 카드·항목 입력칸
            ap.locator("#configFold summary").first.click()
            ap.wait_for_timeout(400)
            ap.locator('#configList .cfg-bot[data-id="kis-swing"] summary').click()
            ap.wait_for_timeout(400)
            expect_sizes(ap, "/auto 봇 설정", [
                ("묶음 제목", ".cfg-fold-title", 16),
                ("봇 이름", ".cfg-bot-name", 16),
                ("그룹 제목", ".cfg-group h4", 14),
                ("항목 이름", ".cfg-name", 15),
                ("안전 범위", ".cfg-range", 12.5),
                ("입력칸", ".cfg-input input", 17),
                ("부호 바꾸기 버튼", ".cfg-sign", 15),
                ("단위", ".cfg-unit", 13.5),
                ("저장 버튼", ".cfg-save", 15.5),
                ("안내 문구", ".cfg-note", 13),
            ])
            check_overflow(ap, "/auto 봇 설정")
            check_overflow(ap, "/auto 봇 규칙 펼침")
            check_no_tiny_text(ap, "/auto 봇 규칙 펼침")
            first_screen_shot(ap, "105-mobile390-auto-bots.png")
            ap.locator("#tabToss").click()
            ap.wait_for_selector("#tossGrid .toss-card", timeout=15000)
            ap.wait_for_timeout(600)
            check_overflow(ap, "/auto 토스 종목")
            expect_sizes(ap, "/auto 토스 종목", [
                ("종목명", ".toss-title h2", 16),
                ("현재가", ".toss-price strong", 19),
                ("단계 이름", ".toss-strip .ts-label", 13),
                ("예정가", ".toss-strip .ts-level", 15),
                ("태그", ".toss-tag", 13),
                ("직접 매수 한 줄 설명", ".toss-card.is-manual .toss-note", 13),
            ])
            ap.locator(".toss-more").first.click()
            ap.wait_for_timeout(400)
            check_overflow(ap, "/auto 토스 상세 펼침")
            expect_sizes(ap, "/auto 토스 상세", [
                ("단계", ".toss-card.is-open .toss-tiers td:nth-child(1)", 13.5),
                ("예정가", ".toss-card.is-open .toss-tiers td:nth-child(3)", 14),
                ("기준", ".toss-card.is-open .toss-tiers th", 13),
            ])
            check_no_tiny_text(ap, "/auto 토스 상세 펼침")
            # ⚛️ 양자주 저점 반등 매수 (2026-12-11) — 토스 탭 아래 섹션
            ap.locator("#dipSection").scroll_into_view_if_needed()
            ap.wait_for_timeout(300)
            expect_sizes(ap, "/auto 저점 매수", [
                ("섹션 제목", ".dip-head h2", 18),
                ("섹션 안내", ".dip-lead", 13.5),
                ("종목명", ".dip-name h3", 18),
                ("현재가", ".dip-price strong", 21),
                ("상태 배지", ".dip-badge", 13.5),
                ("안내 문구", ".dip-note", 13.5),
                ("목표가 입력칸", ".dip-target", 18),
                ("저장 버튼", ".dip-save", 15.5),
            ])
            check_overflow(ap, "/auto 저점 매수")
            check_no_tiny_text(ap, "/auto 저점 매수")
            # 빈 칸으로 스위치를 켜면 뜨는 카드 안 강조 안내도 같은 크기여야 한다
            ap.locator('#dipGrid .dip-card[data-symbol="QUBT"] .dip-switch input').click()
            ap.wait_for_timeout(400)
            alert_px = ap.evaluate(
                "() => { const el = document.querySelector('#dipGrid .dip-card[data-symbol=\"QUBT\"] .dip-alert');"
                " if (!el || el.hidden) return null; return parseFloat(getComputedStyle(el).fontSize); }")
            check("/auto 입력 안내 14px 이상", alert_px is not None and alert_px >= 13.9,
                  "없음" if alert_px is None else f"{alert_px:g}px")
            check_overflow(ap, "/auto 입력 안내")
            first_screen_shot(ap, "106b-mobile390-auto-dip.png")
            first_screen_shot(ap, "106-mobile390-auto-toss.png")
            # 한투 카드 한 줄 설명
            ap.locator("#tabKis").click()
            ap.wait_for_selector(".kis-card", timeout=15000)
            ap.wait_for_timeout(400)
            expect_sizes(ap, "/auto 한투 종목", [
                ("카드 한 줄 설명", ".kis-card-note", 13),
            ])
            check_overflow(ap, "/auto 한투 종목")
            check_no_tiny_text(ap, "/auto 한투 종목")
            actx.close()
    finally:
        browser.close()
        httpd.shutdown()

    passed = sum(1 for _, ok, _ in checks if ok)
    print(f"\n결과: {passed}/{len(checks)} 통과 — 스크린샷 {SHOTS}")
    failed = [c for c in checks if not c[1]]
    if failed:
        print("실패 항목:")
        for name, _, detail in failed:
            print(f"  - {name} ({detail})")
        return 1
    return 0


if __name__ == "__main__":
    with sync_playwright() as p:
        sys.exit(run(p))
