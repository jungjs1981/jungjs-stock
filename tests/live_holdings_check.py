#!/usr/bin/env python3
"""라이브 화면 확인 — https://jungjs-stock.web.app 메인 주식 탭(모바일 390px).

한투 보유 종목은 테스트 대역으로 주입한다(실제 로그인·제어 API 호출 없음).
스크린샷: stock-site/screenshots/90~93
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

URL = "https://jungjs-stock.web.app/"
SHOTS = "/workspace/stock-site/screenshots"
HOLDINGS = [
    {"symbol": "011200", "code": "011200", "name": "HMM", "market": "KR", "currency": "KRW",
     "exchange": "KOSPI", "qty": "1", "entry_price": "24500", "last_price": "24050",
     "return_pct": "-1.84", "entry_time": "2026-12-07T13:03:16+09:00",
     "bot": "kis-signal-trader", "bot_label": "한투 국내 스윙"},
    {"symbol": "032830", "code": "032830", "name": "삼성생명", "market": "KR", "currency": "KRW",
     "exchange": "KOSPI", "qty": "1", "entry_price": "274000", "last_price": "276000",
     "return_pct": "0.73", "entry_time": "2026-12-08T13:39:00+09:00",
     "bot": "kis-signal-trader", "bot_label": "한투 국내 스윙"},
    {"symbol": "WMB", "code": "WMB", "name": "윌리엄스 컴퍼니스", "market": "US", "currency": "USD",
     "exchange": "NYSE", "qty": "3", "entry_price": "74.35", "last_price": "73.50",
     "return_pct": "-1.14", "entry_time": "2026-12-03T10:14:04-05:00",
     "bot": "kis-us-signal-trader", "bot_label": "한투 미국 스윙"},
]


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(URL, wait_until="networkidle")
        page.wait_for_timeout(3500)

        info = page.evaluate("""() => ({
            hasHoldings: !!(window.Holdings && window.Holdings.init),
            status: window.Holdings ? window.Holdings.state.status : null,
            scripts: Array.from(document.querySelectorAll('script[src]')).map((s) => s.getAttribute('src')),
            css: (document.querySelector('link[rel=stylesheet]:not([href^="https"])') || {}).getAttribute
                 ? document.querySelector('link[rel=stylesheet]:not([href^="https"])').getAttribute('href') : null,
            cards: document.querySelectorAll('.stock-card').length,
            holdBtn: !!document.querySelector('#filterSeg button[data-filter=\"hold\"]'),
            indexCount: window.Data.indexList.length,
        })""")
        print(json.dumps(info, ensure_ascii=False, indent=1))
        page.screenshot(path=os.path.join(SHOTS, "90-live-mobile-390-before.png"))

        page.evaluate("(items) => window.Holdings.__test.injectForTest(items)", HOLDINGS)
        page.wait_for_timeout(600)
        page.screenshot(path=os.path.join(SHOTS, "91-live-mobile-390-holdings-top.png"))
        page.locator("#stockListView").screenshot(path=os.path.join(SHOTS, "92-live-mobile-390-holdings-list.png"))

        page.click('#filterSeg button[data-filter="hold"]')
        page.wait_for_timeout(600)
        page.screenshot(path=os.path.join(SHOTS, "93-live-mobile-390-holdings-filter.png"))
        rows = page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card')).map((c) => ({
            sym: c.dataset.symbol, held: c.dataset.holding === 'true',
            badge: (c.querySelector('.sc-hold-tag') || {}).textContent || '',
            hold: (c.querySelector('.sc-hold') || {}).textContent || ''}))""")
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        print("errors:", errs)
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
