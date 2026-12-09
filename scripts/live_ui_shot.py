#!/usr/bin/env python3
"""라이브 확인 — https://jungjs-stock.web.app 모바일 390px 화면(2026-12-09).

1) 코인 탭 — 보유 거래소 컬러 칩(빗썸·업비트)과 확대된 글씨
2) ⚛️ 양자주 탭 — 토스 보유 평단·평가손익과 확대된 글씨
3) 주식 탭 목록 — 확대된 글씨

실제 로그인은 하지 않고, 서버 응답 모양 그대로를 테스트 주입해 화면만 확인한다.

  python scripts/live_ui_shot.py
스크린샷: stock-site/screenshots/150-live-coin-exchange-badges-390.png 외
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "screenshots")
LIVE = "https://jungjs-stock.web.app/"
for _p in ("/workspace/.libs/usr/lib/x86_64-linux-gnu",
           "/workspace/.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

# 서버(/api/coin-holdings) 실응답 모양 그대로 — 빗썸·업비트가 같은 코인을 들고 있는 경우
COIN = [
    {"symbol": "ESP", "market": "KRW-ESP", "ticker": "ESP", "name": "에스프레소", "currency": "KRW",
     "exchange": "bithumb", "exchange_label": "빗썸", "qty": "75.18796992", "entry_price": "133",
     "last_price": "133", "return_pct": "0.00", "strategy": "단기", "strategy_label": "단기 스윙",
     "bot": "bithumb-trader", "bot_label": "빗썸 스윙"},
    {"symbol": "ESP", "market": "KRW-ESP", "ticker": "ESP", "name": "에스프레소", "currency": "KRW",
     "exchange": "upbit", "exchange_label": "업비트", "qty": "75.18796992", "entry_price": "133",
     "last_price": "132", "return_pct": "-0.75", "strategy": "단기", "strategy_label": "단기 스윙",
     "bot": "upbit-trader", "bot_label": "업비트 스윙"},
    {"symbol": "BTC", "market": "KRW-BTC", "ticker": "BTC", "name": "비트코인", "currency": "KRW",
     "exchange": "bithumb", "exchange_label": "빗썸", "qty": "0.0041", "entry_price": "145000000",
     "last_price": "146800000", "return_pct": "1.24", "strategy": "중기", "strategy_label": "중기 스윙",
     "bot": "bithumb-trader", "bot_label": "빗썸 스윙"},
]

# 토스 보유 6종목 — 앞선 라이브 확인 스크립트의 실응답 모의 값(계좌 번호·토큰 없음)을 그대로 쓴다
from live_quantum_holdings_shot import META, TOSS  # noqa: E402  (같은 scripts/ 폴더)

def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True, device_scale_factor=2)
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(LIVE, wait_until="networkidle")
        page.wait_for_timeout(2500)
        css = page.evaluate("getComputedStyle(document.querySelector('.sc-name')).fontSize")
        print("라이브 종목명 크기:", css)
        print("styles.css:", page.evaluate("Array.from(document.styleSheets).map(s=>s.href).filter(Boolean)"))

        # 1) 주식 목록
        page.wait_for_selector(".stock-card", timeout=20000)
        page.wait_for_timeout(800)
        page.screenshot(path=os.path.join(SHOTS, "152-live-stock-typography-390.png"))
        print("stock overflow:", page.evaluate("document.documentElement.scrollWidth - window.innerWidth"))

        # 2) 코인 탭 — 거래소 컬러 칩
        page.click("#tabCoin")
        page.wait_for_selector(".coin-card", timeout=20000)
        page.evaluate("(items) => window.CoinHoldings.__test.injectForTest(items)", COIN)
        page.wait_for_timeout(1000)
        chips = page.evaluate("""() => Array.from(document.querySelectorAll('.coin-card .ex-chip')).map((c) => ({
            label: c.textContent.trim(), color: getComputedStyle(c).color, bg: getComputedStyle(c).backgroundColor,
            px: getComputedStyle(c).fontSize }))""")
        print("라이브 코인 거래소 칩:", chips)
        print("coin overflow:", page.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
        page.screenshot(path=os.path.join(SHOTS, "150-live-coin-exchange-badges-390.png"))
        page.locator('.coin-card[data-market="KRW-ESP"]').click()
        page.wait_for_timeout(1200)
        page.locator("#coinHoldCard").screenshot(path=os.path.join(SHOTS, "150b-live-coin-hold-card-390.png"))
        page.click("#coinBackBtn")
        page.wait_for_timeout(700)

        # 3) 양자주 탭 — 토스 보유 + 확대된 글씨
        page.click("#tabQuantum")
        page.wait_for_selector("#qHoldGrid .qcard", timeout=20000)
        page.evaluate("([items, meta]) => window.TossHoldings.__test.injectForTest(items, meta)", [TOSS, META])
        page.wait_for_timeout(1000)
        print("quantum overflow:", page.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
        print("QTEX badges:", page.evaluate(
            """() => Array.from(document.querySelectorAll('#qHoldGrid .qcard[data-symbol="QTEX"] .qtag')).map(n=>n.textContent)"""))
        page.screenshot(path=os.path.join(SHOTS, "151-live-quantum-typography-390.png"))
        page.locator(".qtoss").screenshot(path=os.path.join(SHOTS, "151b-live-quantum-toss-bar-390.png"))
        print("pageerror:", errors[:3])
        ctx.close()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
