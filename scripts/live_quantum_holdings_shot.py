#!/usr/bin/env python3
"""라이브 확인 — https://jungjs-stock.web.app ⚛️ 양자주 탭(모바일 390px) 토스 보유 표시.

실제 로그인·제어 API 호출은 하지 않고, 서버 응답(`GET /api/toss-holdings`) 모양 그대로를
테스트 주입으로 넣어 라이브 화면이 어떻게 보이는지 스크린샷으로 남긴다.

  python scripts/live_quantum_holdings_shot.py
스크린샷: stock-site/screenshots/140-live-quantum-holdings-*.png
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "screenshots")
LIVE = "https://jungjs-stock.web.app/"
for _p in ("/workspace/.libs/usr/lib/x86_64-linux-gnu", "/workspace/.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

# 2026-12-09 12:49 토스 Open API 실응답을 그대로 쓴 모의 값(계좌 번호·토큰 없음)
TOSS = [
    {"symbol": "ARQQ", "name": "아킷 퀀텀", "marketCountry": "US", "currency": "USD",
     "quantity": "0.186634", "averagePurchasePrice": "23.69", "lastPrice": "17.73",
     "purchaseAmount": "4.42", "marketValue": {"amount": "3.31", "amountAfterCost": "3.31"},
     "profitLoss": {"amount": "-1.11", "amountAfterCost": "-1.11", "rate": "-25.16", "rateAfterCost": "-25.16"},
     "dailyProfitLoss": {"amount": "-0.13", "rate": "-2.82"}, "cost": {"commission": "0", "tax": None}},
    {"symbol": "IONQ", "name": "아이온큐", "marketCountry": "US", "currency": "USD",
     "quantity": "68.289492", "averagePurchasePrice": "26.71", "lastPrice": "30.26",
     "purchaseAmount": "1823.76", "marketValue": {"amount": "2066.44", "amountAfterCost": "2062.59"},
     "profitLoss": {"amount": "242.68", "amountAfterCost": "238.83", "rate": "13.31", "rateAfterCost": "13.09"},
     "dailyProfitLoss": {"amount": "-64.55", "rate": "-3.03"}, "cost": {"commission": "3.85", "tax": None}},
    {"symbol": "LAES", "name": "실SQ", "marketCountry": "US", "currency": "USD",
     "quantity": "0.858019", "averagePurchasePrice": "2.1837", "lastPrice": "2.81",
     "purchaseAmount": "1.87", "marketValue": {"amount": "2.41", "amountAfterCost": "2.41"},
     "profitLoss": {"amount": "0.55", "amountAfterCost": "0.55", "rate": "28.67", "rateAfterCost": "28.67"},
     "dailyProfitLoss": {"amount": "-0.04", "rate": "-2.93"}, "cost": {"commission": "0", "tax": None}},
    {"symbol": "QTEX", "name": "큐트렉스", "marketCountry": "US", "currency": "USD",
     "quantity": "116", "averagePurchasePrice": "0.9723", "lastPrice": "0.799",
     "purchaseAmount": "112.79", "marketValue": {"amount": "92.68", "amountAfterCost": "92.68"},
     "profitLoss": {"amount": "-20.11", "amountAfterCost": "-20.11", "rate": "-17.83", "rateAfterCost": "-17.98"},
     "dailyProfitLoss": {"amount": "0", "rate": "0"}, "cost": {"commission": "0", "tax": None}},
    {"symbol": "QUBT", "name": "퀀텀 컴퓨팅", "marketCountry": "US", "currency": "USD",
     "quantity": "0.657333", "averagePurchasePrice": "5.7812", "lastPrice": "5.4",
     "purchaseAmount": "3.80", "marketValue": {"amount": "3.55", "amountAfterCost": "3.55"},
     "profitLoss": {"amount": "-0.25", "amountAfterCost": "-0.25", "rate": "-6.59", "rateAfterCost": "-6.59"},
     "dailyProfitLoss": {"amount": "-0.06", "rate": "-1.55"}, "cost": {"commission": "0", "tax": None}},
    {"symbol": "RGTI", "name": "리게티 컴퓨팅", "marketCountry": "US", "currency": "USD",
     "quantity": "107.165069", "averagePurchasePrice": "9.8102", "lastPrice": "10.67",
     "purchaseAmount": "1051.31", "marketValue": {"amount": "1143.45", "amountAfterCost": "1141.30"},
     "profitLoss": {"amount": "92.14", "amountAfterCost": "89.99", "rate": "8.76", "rateAfterCost": "8.55"},
     "dailyProfitLoss": {"amount": "-28.93", "rate": "-2.75"}, "cost": {"commission": "2.15", "tax": None}},
]
META = {
    "now": "2026-12-09T12:49:23+09:00",
    "fx": {"usdkrw": 1317.66, "at": "2026-12-09T12:49:23+09:00", "source": "Yahoo USDKRW=X"},
    "totals": {"total_usd": "3305.66", "total_krw": "49987", "profit_loss_after_cost_usd": "307.71"},
    "source": "toss-openapi /api/v1/holdings",
}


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
        page.wait_for_timeout(3000)

        info = page.evaluate("""() => ({
            tossModule: !!(window.TossHoldings && window.TossHoldings.init),
            enabled: window.TossHoldings ? window.TossHoldings.enabled() : false,
            status: window.TossHoldings ? window.TossHoldings.state.status : null,
            scripts: Array.from(document.querySelectorAll('script[src]')).map((s) => s.getAttribute('src')),
            cards: document.querySelectorAll('.qcard').length,
        })""")
        print("live:", {
            "tossModule": info["tossModule"], "enabled": info["enabled"], "status": info["status"],
            "cards": info["cards"],
            "v": [s for s in info["scripts"] if "holdings.js" in s or "quantum.js" in s or "app.js" in s],
        })
        if not info["tossModule"]:
            print("!! 라이브에 TossHoldings 모듈이 아직 없습니다(배포 미반영)")
            browser.close()
            return 1

        page.click("#tabQuantum")
        page.wait_for_timeout(1200)
        page.screenshot(path=os.path.join(SHOTS, "140-live-quantum-holdings-390-signed-out.png"))

        page.evaluate("([items, meta]) => window.TossHoldings.__test.injectForTest(items, meta)", [TOSS, META])
        page.wait_for_timeout(800)
        state = page.evaluate("""() => ({
            status: window.TossHoldings.state.status,
            own: document.querySelectorAll('.qown').length,
            bar: (document.getElementById('qTossBar') || {}).innerText || '',
            barHidden: (document.getElementById('qTossBar') || {}).hidden,
            overflow: document.documentElement.scrollWidth - window.innerWidth,
        })""")
        print("injected:", state)
        page.screenshot(path=os.path.join(SHOTS, "141-live-quantum-holdings-390.png"))
        page.locator("#quantumPanel").screenshot(path=os.path.join(SHOTS, "142-live-quantum-holdings-390-panel.png"))
        page.locator("#qHoldGrid").screenshot(path=os.path.join(SHOTS, "143-live-quantum-holdings-390-cards.png"))
        page.evaluate("document.getElementById('qTossBar').scrollIntoView({block: 'center'})")
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, "144-live-quantum-holdings-390-bar.png"))

        page.click('.qcard[data-symbol="IONQ"]')
        page.wait_for_timeout(2500)
        page.evaluate("([items, meta]) => window.TossHoldings.__test.injectForTest(items, meta)", [TOSS, META])
        page.wait_for_timeout(600)
        detail = page.evaluate("""() => {
            const c = document.getElementById('tossHoldCard');
            return {url: location.hash, visible: c ? !c.hidden : false,
                    text: c ? c.innerText.replace(/\\s+/g, ' ').slice(0, 200) : ''};
        }""")
        print("detail:", detail)
        if page.locator("#tossHoldCard").count() and page.locator("#tossHoldCard").is_visible():
            page.locator("#tossHoldCard").screenshot(path=os.path.join(SHOTS, "145-live-quantum-holdings-390-detail.png"))
            page.screenshot(path=os.path.join(SHOTS, "146-live-quantum-holdings-390-detail-page.png"))

        print("errors:", errors[:5])
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
