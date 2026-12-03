#!/usr/bin/env python3
"""
코인 탭(빗썸) UI 스모크 테스트 (개발용)

실제 Chromium으로 public/ 을 띄워 코인 탭의 목록·검색·지표·차트·새로고침·메모를 확인합니다.
정적 스냅샷(public/data/coins.json, public/data/c/*.json)만으로 대부분을 검증하고,
빗썸 실시간 조회는 '성공하면 통과'가 아니라 '앱이 무너지지 않는지'를 확인합니다.

준비:
    pip install playwright
    python -m playwright install chromium

실행:
    python tests/coin_smoke_test.py
결과 스크린샷: tests/screenshots/
"""
from __future__ import annotations

import http.server
import json
import os
import socketserver
import sys
import threading

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
checks: list[tuple[str, bool, str]] = []


def is_expected_noise(text: str) -> bool:
    """의도적으로 발생시키는 네트워크 오류(외부 API 차단, CDN 등)는 콘솔 오류로 보지 않는다."""
    noise = (
        "Failed to load resource",
        "CORS policy",
        "net::ERR",
        "api.bithumb.com",
        "query1.finance.yahoo.com",
        "script.google.com",
        "cdn.jsdelivr.net",
    )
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

    with open(os.path.join(ROOT, "data", "coins.json"), encoding="utf-8") as f:
        coins = json.load(f)
    items = coins.get("items") or []
    total = len(items)
    no_detail = next((i for i in items if not i.get("hasCandles")), None)

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and not is_expected_noise(m.text) else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # 1) 첫 화면 — 주식 탭 기본
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(2200)
        check("페이지 로드", "코인" in page.title(), page.title())
        check("주식 탭 기본 활성", page.evaluate("document.body.dataset.tab") == "stock",
              page.evaluate("document.body.dataset.tab"))
        # 2026-12-03 개편: 주식 탭 첫 화면은 차트가 아니라 전체 종목 목록이다.
        check("주식 전체 목록 표시", page.locator(".stock-card").count() > 0,
              str(page.locator(".stock-card").count()))

        # 2) 코인 탭으로 전환
        page.click("#tabCoin")
        page.wait_for_timeout(2500)
        check("코인 탭 전환", page.evaluate("document.body.dataset.tab") == "coin",
              page.evaluate("document.body.dataset.tab"))
        check("코인 레이아웃 표시", page.locator("#coinLayout").is_visible())
        check("주식 레이아웃 숨김", not page.locator("#stockLayout").is_visible())
        check("코인 탭 활성 표시", page.get_attribute("#tabCoin", "aria-selected") == "true")
        check("코인 목록 표시(≥30)", page.locator("#coinList .coin-item").count() >= 30,
              str(page.locator("#coinList .coin-item").count()))
        check("코인 전체 종목 수 표시", page.locator("#coinCount").inner_text() == str(total),
              f"{page.locator('#coinCount').inner_text()} vs {total}")
        check("목록 정렬(거래대금 1위가 맨 위)",
              page.locator("#coinList .coin-item").first.get_attribute("data-market") == items[0]["market"],
              page.locator("#coinList .coin-item").first.get_attribute("data-market"))
        page.screenshot(path=os.path.join(SHOTS, "10-coin-tab.png"), full_page=True)

        # 3) 기본 코인(BTC) 상세
        check("코인 이름 표시", page.locator("#coinName").inner_text() == "비트코인",
              page.locator("#coinName").inner_text())
        check("코인 현재가(원)", "원" in page.locator("#coinPrice").inner_text(), page.locator("#coinPrice").inner_text())
        check("코인 등락 표시", "%" in page.locator("#coinChange").inner_text(), page.locator("#coinChange").inner_text())
        page.wait_for_timeout(800)
        check("코인 지표 카드(≥6)", page.locator("#coinMetrics .metric").count() >= 6,
              str(page.locator("#coinMetrics .metric").count()))
        metrics_text = page.locator("#coinMetrics").inner_text()
        check("24시간 거래대금 지표", "24시간 거래대금" in metrics_text)
        check("변동성 돌파 기준가 지표", "변동성 돌파" in metrics_text)
        check("RSI 지표", "RSI" in metrics_text)
        check("52주 범위 게이지", page.locator("#coinMetrics .range-bar").count() == 1)
        check("코인 차트 3패널", page.locator("#coinPriceChart canvas").count() > 0
              and page.locator("#coinVolumeChart canvas").count() > 0
              and page.locator("#coinRsiChart canvas").count() > 0)
        check("코인 RSI 값", page.locator("#coinRsiValue").inner_text() != "—",
              page.locator("#coinRsiValue").inner_text())
        check("코인 신호 배지", page.locator("#coinSignalBadge").is_visible()
              and page.locator("#coinSignalBadge .sb-level").inner_text() in ("매수 우위", "중립", "매도 주의"),
              page.locator("#coinSignalBadge .sb-level").inner_text())
        page.locator("#coinLayout .chart-card").screenshot(path=os.path.join(SHOTS, "11-coin-chart.png"))

        # 4) 코인 차트 3패널 시간축·가격축 정렬
        dbg = page.evaluate("window.Charts._debug('coin')")
        ranges = [dbg[k]["range"] for k in ("price", "volume", "rsi")]
        check("코인 차트 시간축 동기화", all(r == ranges[0] for r in ranges) and ranges[0] is not None,
              json.dumps(ranges, ensure_ascii=False))
        check("코인 차트 가격축 폭 동일", len({dbg[k]["axis"] for k in ("price", "volume", "rsi")}) == 1,
              str([dbg[k]["axis"] for k in ("price", "volume", "rsi")]))
        check("코인 신호 마커 계산", bool(dbg["signals"]) and dbg["signals"]["total"] > 0,
              json.dumps(dbg["signals"], ensure_ascii=False))

        # 5) 기간·봉·신호 토글
        page.click('#coinIntervalSeg button[data-interval="w"]')
        page.wait_for_timeout(700)
        check("코인 주봉 전환", "주" in page.locator("#coinVolumeNote").inner_text(),
              page.locator("#coinVolumeNote").inner_text())
        page.click('#coinRangeSeg button[data-range="3m"]')
        page.wait_for_timeout(500)
        check("코인 3개월 전환", "active" in (page.get_attribute('#coinRangeSeg button[data-range="3m"]', "class") or ""))
        page.click("#coinSignalToggle")
        page.wait_for_timeout(400)
        sig_off = page.evaluate("window.Charts._debug('coin').signals")
        check("코인 신호 토글 OFF", page.get_attribute("#coinSignalToggle", "aria-pressed") == "false" and sig_off["total"] == 0,
              json.dumps(sig_off, ensure_ascii=False))
        page.click("#coinSignalToggle")
        page.click('#coinIntervalSeg button[data-interval="d"]')
        page.click('#coinRangeSeg button[data-range="6m"]')
        page.wait_for_timeout(600)

        # 6) 검색 → 다른 코인 선택
        page.click("#coinSearchInput")
        page.fill("#coinSearchInput", "리플")
        page.wait_for_timeout(500)
        found = page.evaluate("Array.from(document.querySelectorAll('#coinSearchResults .search-item')).map(b => b.dataset.market)")
        check("코인 검색 ‘리플’ → KRW-XRP", "KRW-XRP" in found, json.dumps(found, ensure_ascii=False))
        page.locator("#coinSearchResults .search-item").first.click()
        page.wait_for_timeout(2000)
        check("검색한 코인 상세 표시", "리플" in page.locator("#coinName").inner_text(), page.locator("#coinName").inner_text())

        # 7) 상세 파일이 없는(상위 50 밖) 코인 선택 — 실시간 조회 시도 후에도 화면이 살아 있어야 한다
        if no_detail:
            page.evaluate("(m) => window.CoinView.selectCoin(m)", no_detail["market"])
            page.wait_for_timeout(6000)
            ok_detail = page.locator("#coinName").inner_text() != "—" and (
                page.locator("#coinChartStack").is_visible() or page.locator("#coinChartNotice").is_visible())
            check(f"상위 50 밖 코인({no_detail['market']}) 화면 유지", ok_detail,
                  page.locator("#coinName").inner_text())
        else:
            check("상위 50 밖 코인 준비", True, "모든 코인에 상세 파일 존재")

        # 8) 새로고침 버튼 — 코인 탭에서는 빗썸 시세로 갱신(성공/실패 모두 앱이 살아 있어야 함)
        page.evaluate("window.CoinView.selectCoin('KRW-BTC')")
        page.wait_for_timeout(1500)
        before = page.locator("#coinPrice").inner_text()
        page.click("#refreshBtn")
        page.wait_for_timeout(6000)
        live = page.evaluate("!!window.Coins.lastLiveAt")
        spin_done = page.evaluate("!document.getElementById('refreshBtn').classList.contains('spin')")
        check("코인 새로고침 완료", spin_done, f"live={live} price={before}")
        if live:
            check("새로고침 후 데이터 칩 실시간 표시", "실시간" in page.locator("#dataChipText").inner_text(),
                  page.locator("#dataChipText").inner_text())

        # 9) 자동 갱신 토글
        page.click("#coinAutoBtn")
        page.wait_for_timeout(300)
        check("자동 갱신 켜짐", page.get_attribute("#coinAutoBtn", "aria-pressed") == "true",
              page.locator("#coinAutoBtn").inner_text())
        page.click("#coinAutoBtn")
        page.wait_for_timeout(300)
        check("자동 갱신 꺼짐", page.get_attribute("#coinAutoBtn", "aria-pressed") == "false")

        # 10) 코인 메모 저장 + 탭 유지
        memo = "비트코인 — 변동성 돌파 기준가 위에서 분할 매수 검토"
        page.fill("#coinMemo", memo)
        page.wait_for_timeout(1200)
        check("코인 메모 자동 저장", "저장됨" in page.locator("#coinMemoStatus").inner_text(),
              page.locator("#coinMemoStatus").inner_text())
        page.reload(wait_until="load")
        page.wait_for_timeout(3000)
        check("새로고침 후 코인 탭 유지", page.evaluate("document.body.dataset.tab") == "coin",
              page.evaluate("document.body.dataset.tab"))
        check("새로고침 후 코인 메모 유지", page.input_value("#coinMemo") == memo, page.input_value("#coinMemo"))
        check("새로고침 후 코인 선택 유지", page.locator("#coinName").inner_text() == "비트코인",
              page.locator("#coinName").inner_text())

        # 11) 주식 탭 복귀 — 주식 화면·차트 유지
        page.click("#tabStock")
        page.wait_for_timeout(1200)
        check("주식 탭 복귀", page.evaluate("document.body.dataset.tab") == "stock")
        check("주식 목록 유지", page.locator(".stock-card").count() > 0,
              str(page.locator(".stock-card").count()))

        # 12) 모바일 — 가로 스크롤 없이 코인 탭 표시
        mob = ctx.new_page()
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.goto(base, wait_until="networkidle")
        mob.wait_for_timeout(2000)
        mob.click("#tabCoin")
        mob.wait_for_timeout(2500)
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 코인 탭 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        check("모바일 코인 목록 표시", mob.locator("#coinList .coin-item").count() >= 30,
              str(mob.locator("#coinList .coin-item").count()))
        mob.screenshot(path=os.path.join(SHOTS, "12-coin-mobile.png"), full_page=True)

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
