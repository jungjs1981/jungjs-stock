#!/usr/bin/env python3
"""
UI 스모크 테스트 (개발용, 선택 사항)

실제 Chromium으로 public/ 을 띄워 주요 기능을 확인하고 스크린샷을 남깁니다.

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
import socketserver
import sys
import threading
import time

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
PORT = 8151
checks: list[tuple[str, bool, str]] = []


def is_expected_noise(text: str) -> bool:
    """테스트 중 의도적으로 발생시키는 네트워크 오류(없는 종목 404, CORS 차단)는 제외."""
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "data/s/", "query1.finance.yahoo.com")
    return any(n in text for n in noise)


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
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

        # 1) 첫 화면
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(2500)
        check("페이지 로드", page.title().startswith("주식 분석"), page.title())
        check("관심종목 5개 기본 표시", page.locator(".watch-item").count() == 5, str(page.locator(".watch-item").count()))
        check("종목명 표시", page.locator("#stockName").inner_text() == "삼성전자", page.locator("#stockName").inner_text())
        check("현재가 표시", "원" in page.locator("#stockPrice").inner_text(), page.locator("#stockPrice").inner_text())
        check("지표 카드 8개", page.locator(".metric").count() == 8, str(page.locator(".metric").count()))
        check("차트 3패널 렌더", page.locator("#priceChart canvas").count() > 0 and page.locator("#volumeChart canvas").count() > 0 and page.locator("#rsiChart canvas").count() > 0)
        check("RSI 값 표시", page.locator("#rsiValue").inner_text() != "—", page.locator("#rsiValue").inner_text())
        check("데이터 칩 표시", "데이터" in page.locator("#dataChipText").inner_text(), page.locator("#dataChipText").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "01-desktop-dark.png"), full_page=True)

        # 2) 차트 패널 정렬 (세 차트의 보이는 시간 범위가 같아야 함)
        dbg = page.evaluate("window.Charts._debug()")
        ranges = [dbg[k]["range"] for k in ("price", "volume", "rsi")]
        same = all(r == ranges[0] for r in ranges) and ranges[0] is not None
        check("차트 3패널 시간축 동기화", same, json.dumps(ranges, ensure_ascii=False))
        check("가격축 폭 동일", len({dbg[k]["axis"] for k in ("price", "volume", "rsi")}) == 1,
              str([dbg[k]["axis"] for k in ("price", "volume", "rsi")]))

        # 3) 기간/봉/이동평균 토글
        page.click('#intervalSeg button[data-interval="w"]')
        page.click('#rangeSeg button[data-range="2y"]')
        page.wait_for_timeout(900)
        check("주봉 전환", "주" in page.locator("#volumeNote").inner_text(), page.locator("#volumeNote").inner_text())
        page.locator(".chart-card").screenshot(path=os.path.join(SHOTS, "02-weekly-2y.png"))
        page.click('#maSeg button[data-ma="5"]')
        page.wait_for_timeout(400)
        check("MA5 토글 해제", page.get_attribute('#maSeg button[data-ma="5"]', "aria-pressed") == "false")
        page.click('#maSeg button[data-ma="5"]')
        page.click('#intervalSeg button[data-interval="d"]')
        page.click('#rangeSeg button[data-range="1y"]')
        page.wait_for_timeout(700)

        # 4) 테마
        page.click("#themeBtn")
        page.wait_for_timeout(600)
        check("라이트 테마 전환", page.evaluate("document.documentElement.dataset.theme") == "light")
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=os.path.join(SHOTS, "03-desktop-light.png"), full_page=True)
        page.click("#themeBtn")
        page.wait_for_timeout(400)

        # 5) 검색으로 종목 추가 (사전 번들에 없는 종목)
        page.click("#searchInput")
        page.fill("#searchInput", "카카오")
        page.wait_for_timeout(500)
        results = page.locator(".search-item").count()
        check("검색 결과 표시", results > 0, str(results))
        page.locator(".search-item").first.click()
        page.wait_for_timeout(2000)
        check("추가한 종목 표시", page.locator("#stockName").inner_text() == "카카오", page.locator("#stockName").inner_text())
        check("추가한 종목 차트 렌더", page.locator("#priceChart canvas").count() > 0)
        check("관심종목 6개", page.locator(".watch-item").count() == 6, str(page.locator(".watch-item").count()))

        # 6) 없는 종목 → 안내 상태
        page.click("#searchInput")
        page.fill("#searchInput", "ZZZZ")
        page.wait_for_timeout(300)
        page.keyboard.press("Enter")
        page.wait_for_timeout(8000)
        missing_txt = page.locator("#emptyState h2").inner_text() if page.locator("#emptyState").is_visible() else ""
        check("미지원 종목 안내", "데이터가 없습니다" in missing_txt or "ZZZZ" in missing_txt, missing_txt)

        # 정리: ZZZZ 삭제 후 카카오 선택
        page.locator('.watch-item[data-symbol="ZZZZ"] .w-del').click(force=True)
        page.wait_for_timeout(600)
        page.locator('.watch-item[data-symbol="035720.KS"]').click()
        page.wait_for_timeout(1200)

        # 7) 메모 저장 + 새로고침 후 유지
        memo_text = "스모크 테스트 메모 — 3분기 실적 확인 후 분할 매수 검토"
        page.fill("#memo", memo_text)
        page.wait_for_timeout(1200)
        check("메모 자동 저장 표시", "저장됨" in page.locator("#memoStatus").inner_text(), page.locator("#memoStatus").inner_text())
        page.reload(wait_until="load")
        page.wait_for_timeout(2500)
        check("새로고침 후 종목 유지", page.locator("#stockName").inner_text() == "카카오", page.locator("#stockName").inner_text())
        check("새로고침 후 메모 유지", page.input_value("#memo") == memo_text)

        # 8) 삭제 + 실행 취소
        before = page.locator(".watch-item").count()
        page.locator('.watch-item[data-symbol="TSLA"] .w-del').click(force=True)
        page.wait_for_timeout(500)
        after = page.locator(".watch-item").count()
        check("관심종목 삭제", after == before - 1, f"{before}→{after}")
        page.locator("#toast .undo").click()
        page.wait_for_timeout(500)
        check("삭제 실행 취소", page.locator(".watch-item").count() == before)

        # 9) 백업 내보내기
        with page.expect_download() as dl:
            page.click("#exportBtn")
        download = dl.value
        path = os.path.join(SHOTS, "backup.json")
        download.save_as(path)
        data = json.load(open(path, encoding="utf-8"))
        check("백업 파일 생성", data.get("app") == "stock-dashboard" and len(data.get("watchlist", [])) >= 5,
              str(len(data.get("watchlist", []))))

        # 10) 모바일 레이아웃
        mob = ctx.new_page()
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.goto(base, wait_until="networkidle")
        mob.wait_for_timeout(2200)
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        check("모바일 관심종목 가로 배치", mob.evaluate("getComputedStyle(document.querySelector('.watchlist')).flexDirection") == "row")
        mob.screenshot(path=os.path.join(SHOTS, "04-mobile.png"), full_page=True)

        check("콘솔 오류 없음", len(errors) == 0, "; ".join(errors[:3]))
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
