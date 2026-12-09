#!/usr/bin/env python3
"""
모바일 글자 크기 검사 (2026-12-09)

사용자 요청: "폰에서 글자가 너무 작아서 안 보인다".
네이버 앱 날씨·코스피 카드 수준을 기준으로 잡았다.
  · 주요 숫자·종목명 18~20px 이상
  · 보조 글자(등락률·평단·필터·탭·버튼) 13~15px
  · 작은 배지 11.5~12.5px

실제 Chromium을 390x844(폰)로 띄워 모든 탭의 getComputedStyle(fontSize)를 읽고,
가로 스크롤·글자 잘림 없이 목표 크기에 닿았는지 확인한다.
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
        page.wait_for_timeout(1500)

        check_overflow(page, "주식 목록")
        cols = page.evaluate(
            "getComputedStyle(document.querySelector('.stock-grid')).gridTemplateColumns.split(' ').length")
        check("모바일 목록 카드 1열", cols == 1, f"{cols}열")
        expect_sizes(page, "주식 목록", [
            ("종목명", ".sc-name", 18),
            ("현재가", ".sc-price", 20),
            ("등락률", ".sc-chg", 13.5),
            ("시장·티커", ".sc-meta", 12.5),
            ("시장 배지", ".sc-meta .tag", 11.5),
            ("탭", "#tabNav .tab", 13),
            ("검색창", "#searchInput", 15),
            ("툴 버튼(종목 추가)", "#addBtn", 13),
            ("필터 칩", '#filterSeg button[data-filter="all"]', 13),
            ("정렬 탭", '#sortSeg button[data-sort="signal"]', 13),
        ])
        expect_sizes_any(page, "주식 목록", [
            ("신호 배지", ".sig-badge", 12.5),
            ("승률 칩", ".bt-chip", 12),
            ("스윙 태그", ".swing-tag", 11.5),
            ("보유 평단", ".sc-hold", 12.5),
        ])
        check("모바일 목록 · 종목명 잘림 없음", clipped_count(page, ".sc-name") == 0,
              f"{clipped_count(page, '.sc-name')}개 잘림")
        tabs_line = page.evaluate("""() => {
          const btns = Array.from(document.querySelectorAll('#tabNav .tab'));
          return btns.length === 4 && new Set(btns.map((b) => Math.round(b.getBoundingClientRect().top))).size === 1;
        }""")
        check("모바일 · 탭 4개 한 줄", tabs_line)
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
            ("전일 종가 줄", ".quote-sub", 12.5),
            ("지표 이름", ".metric .k", 13),
            ("지표 값", ".metric .v", 18),
            ("지표 보조", ".metric .s", 12.5),
            ("차트 기간 버튼", "#rangeSeg button", 12.5),
            ("메모 제목", ".memo-head h3", 14),
            ("뒤로 버튼", "#backToListBtn", 13.5),
        ])
        first_screen_shot(page, "101-mobile390-stock-detail.png")
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(300)
        first_screen_shot(page, "101b-mobile390-stock-detail-top.png")

        # ── 코인 탭 ────────────────────────────────────────────
        page.click("#tabStock")
        page.wait_for_timeout(300)
        page.click("#tabCoin")
        page.wait_for_selector(".coin-card", timeout=20000)
        page.wait_for_timeout(900)
        check_overflow(page, "코인 탭")
        ccols = page.evaluate(
            "getComputedStyle(document.querySelector('.coin-grid')).gridTemplateColumns.split(' ').length")
        check("모바일 코인 카드 1열", ccols == 1, f"{ccols}열")
        expect_sizes(page, "코인 목록", [
            ("코인 이름", ".coin-card .sc-name", 18),
            ("코인 현재가", ".coin-card .sc-price", 20),
            ("코인 등락", ".coin-card .sc-chg", 14),
            ("코인 거래대금", ".coin-card .coin-value", 12.5),
            ("코인 순위 배지", ".coin-card .coin-rank", 11),
            ("코인 검색", "#coinSearchInput", 15),
            ("코인 필터", '#coinFilterSeg button[data-filter="all"]', 13),
            ("코인 정렬", '#coinSortSeg button[data-sort="value"]', 13),
        ])
        check("모바일 코인 목록 · 이름 잘림 없음", clipped_count(page, ".coin-card .sc-name") == 0,
              f"{clipped_count(page, '.coin-card .sc-name')}개 잘림")
        first_screen_shot(page, "102-mobile390-coin.png")

        # ── 양자주 탭 ──────────────────────────────────────────
        page.click("#tabQuantum")
        page.wait_for_selector("#qHoldGrid .qcard", timeout=20000)
        page.wait_for_timeout(900)
        check_overflow(page, "양자주 탭")
        expect_sizes(page, "양자주", [
            ("탭 제목", ".q-head h1", 20),
            ("종목명", "#qHoldGrid .qname", 17),
            ("현재가", "#qHoldGrid .qprice", 18),
            ("등락", "#qHoldGrid .qchg", 13),
            ("상태 배지", "#qHoldGrid .qstatus", 12.5),
            ("지지선 이름", "#qHoldGrid .qk", 12.5),
            ("지지선 값", "#qHoldGrid .qv", 14),
            ("지표 줄", "#qHoldGrid .qinds", 12),
            ("섹션 제목", ".q-section-head h2", 16),
        ])
        first_screen_shot(page, "103-mobile390-quantum.png", full=True)

        # ── 종수 관심종목 탭 ───────────────────────────────────
        page.click("#tabWatchlist")
        page.wait_for_selector("#wHoldGrid .qcard", timeout=20000)
        page.wait_for_timeout(900)
        check_overflow(page, "관심종목 탭")
        expect_sizes(page, "관심종목", [
            ("종목명", "#watchlistLayout .qname", 17),
            ("현재가", "#watchlistLayout .qprice", 18),
            ("지지선 값", "#watchlistLayout .qv", 14),
        ])
        first_screen_shot(page, "104-mobile390-watchlist.png", full=True)
        ctx.close()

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
                ("탭", ".auto-tab", 13),
                ("상태 배지", ".state-pill", 11.5),
                ("규칙 펼치기 줄", ".bot-more", 12.5),
            ])
            ap.locator(".bot-more").first.click()
            ap.wait_for_timeout(400)
            expect_sizes(ap, "/auto 봇 규칙", [
                ("운영 정보", ".bot-meta", 12),
                ("규칙 문장", ".bot-rules li", 12.5),
            ])
            check_overflow(ap, "/auto 봇 규칙 펼침")
            first_screen_shot(ap, "105-mobile390-auto-bots.png")
            ap.locator("#tabToss").click()
            ap.wait_for_selector("#tossGrid .toss-card", timeout=15000)
            ap.wait_for_timeout(600)
            check_overflow(ap, "/auto 토스 종목")
            expect_sizes(ap, "/auto 토스 종목", [
                ("종목명", ".toss-title h2", 16),
                ("현재가", ".toss-price strong", 19),
                ("단계 이름", ".toss-strip .ts-label", 11.5),
                ("예정가", ".toss-strip .ts-level", 13.5),
                ("태그", ".toss-tag", 11.5),
            ])
            ap.locator(".toss-more").first.click()
            ap.wait_for_timeout(400)
            check_overflow(ap, "/auto 토스 상세 펼침")
            expect_sizes(ap, "/auto 토스 상세", [
                ("단계", ".toss-card.is-open .toss-tiers td:nth-child(1)", 13),
                ("예정가", ".toss-card.is-open .toss-tiers td:nth-child(3)", 14),
            ])
            first_screen_shot(ap, "106-mobile390-auto-toss.png")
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
