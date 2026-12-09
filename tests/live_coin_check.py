#!/usr/bin/env python3
"""라이브 확인용 — https://jungjs-stock.web.app 코인 탭(목록·상세)을 390px·1440px로 캡처.

배포 뒤 실제 사이트에서 코인 카드·상세(백테스트·스윙 카드)·모바일 1열을 눈으로 확인한다.
결과 스크린샷: 저장소 루트의 screenshots/ (gitignore)
"""
import os
import sys

from playwright.sync_api import sync_playwright

SH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "screenshots")
URL = "https://jungjs-stock.web.app/"


def main() -> int:
    os.makedirs(SH, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])

        # 데스크톱
        d = b.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errs = []
        d.on("pageerror", lambda e: errs.append(str(e)))
        d.goto(URL, wait_until="networkidle", timeout=60000)
        d.wait_for_timeout(2000)
        d.click("#tabCoin")
        d.wait_for_selector(".coin-card", timeout=30000)
        d.wait_for_timeout(2500)
        print("live cards", d.locator(".coin-card").count(), "count", d.locator("#coinCount").inner_text())
        print("filters", d.locator("#coinCntAll").inner_text(), d.locator("#coinCntBuy").inner_text(),
              d.locator("#coinCntSwing").inner_text())
        d.screenshot(path=os.path.join(SH, "coin-live-desktop.png"), full_page=False)
        d.evaluate("window.CoinView.selectCoin('KRW-BTC', {user:true})")
        d.wait_for_timeout(3500)
        print("live detail", d.locator("#coinName").inner_text(), d.locator("#coinPrice").inner_text())
        print("bt card", d.locator("#coinMetrics .bt-card").count(), "swing", d.locator("#coinSwingCard").inner_text()[:60].replace("\n", " | "))
        d.screenshot(path=os.path.join(SH, "coin-live-desktop-detail.png"), full_page=False)
        print("errors", errs)

        # 모바일 390
        m = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2).new_page()
        m.goto(URL, wait_until="networkidle", timeout=60000)
        m.wait_for_timeout(2000)
        m.click("#tabCoin")
        m.wait_for_selector(".coin-card", timeout=30000)
        m.wait_for_timeout(2500)
        print("mobile cards", m.locator(".coin-card").count(),
              "overflow", m.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
        m.screenshot(path=os.path.join(SH, "coin-live-mobile390-list.png"))
        m.evaluate("window.CoinView.selectCoin('KRW-BTC', {user:true})")
        m.wait_for_timeout(4000)
        m.screenshot(path=os.path.join(SH, "coin-live-mobile390-detail.png"))
        m.locator("#coinSwingCard").scroll_into_view_if_needed()
        m.wait_for_timeout(500)
        m.screenshot(path=os.path.join(SH, "coin-live-mobile390-detail-swing.png"))
        print("mobile overflow detail", m.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
        b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
