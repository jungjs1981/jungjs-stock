#!/usr/bin/env python3
"""라이브 확인 — https://jungjs-stock.web.app ⭐ 종수 관심종목 시장 필터 (폰 390px)

  1) ⭐ 종수 관심종목 탭 → 상단 필터 버튼 전체 12 · 🇰🇷 국내 2 · 🇺🇸 미국 10
  2) 전체 → 🇰🇷 국내: 보유 두산에너빌리티 + 지켜보는 펩트론만, 요약 칩 총 2종목
  3) 🇺🇸 미국: 보유 섹션 숨김 + 지켜보는 미국 10종목(매수 타이밍 순), 요약 칩 총 10종목
  4) 세 상태 모두 390px 가로 오버플로 0건 — 스크린샷 남김

  python scripts/live_watchlist_market_filter_shot.py
스크린샷: stock-site/screenshots/155~158-live-watchlist-market-*.png
"""
from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "screenshots")
LIVE = "https://jungjs-stock.web.app/"
for _p in ("/workspace/.libs/usr/lib/x86_64-linux-gnu", "/workspace/.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")


def state(page) -> dict:
    return page.evaluate("""() => ({
      market: window.Watchlist ? window.Watchlist.market : null,
      seg: Array.from(document.querySelectorAll('#wMarketSeg button')).map((b) => ({
        k: b.dataset.market, on: b.classList.contains('active'),
        n: b.querySelector('.n') ? b.querySelector('.n').textContent : null,
        txt: b.textContent.replace(/\\s+/g, ' ').trim() })),
      hold: Array.from(document.querySelectorAll('#wHoldGrid .qcard')).map((c) => c.dataset.symbol),
      watch: Array.from(document.querySelectorAll('#wWatchGrid .qcard')).map((c) => c.dataset.symbol),
      holdHidden: document.getElementById('wHoldSection').hidden,
      summary: document.getElementById('wSummary').textContent.replace(/\\s+/g, ' ').trim(),
      overflow: document.documentElement.scrollWidth - window.innerWidth,
      versions: Array.from(document.querySelectorAll('script[src]')).map((s) => s.getAttribute('src'))
        .filter((s) => s.includes('watchlist.js') || s.includes('watchlist-admin.js')),
    })""")


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    out: dict = {}
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True, device_scale_factor=2)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and "Failed to load resource" not in m.text else None)

        page.goto(LIVE, wait_until="networkidle")
        page.wait_for_timeout(2500)
        page.click("#tabWatchlist")
        page.wait_for_selector("#wHoldGrid .qcard", timeout=15000)
        page.wait_for_timeout(900)

        out["all"] = state(page)
        page.screenshot(path=os.path.join(SHOTS, "155-live-watchlist-market-all-390.png"), full_page=True)
        page.screenshot(path=os.path.join(SHOTS, "155b-live-watchlist-market-all-390-top.png"))

        page.click('#wMarketSeg button[data-market="kr"]')
        page.wait_for_timeout(700)
        out["kr"] = state(page)
        page.screenshot(path=os.path.join(SHOTS, "156-live-watchlist-market-kr-390.png"), full_page=True)
        page.screenshot(path=os.path.join(SHOTS, "156b-live-watchlist-market-kr-390-top.png"))

        page.click('#wMarketSeg button[data-market="us"]')
        page.wait_for_timeout(700)
        out["us"] = state(page)
        page.screenshot(path=os.path.join(SHOTS, "157-live-watchlist-market-us-390.png"), full_page=True)
        page.screenshot(path=os.path.join(SHOTS, "157b-live-watchlist-market-us-390-top.png"))

        # 필터 줄만 크게 한 장 (무엇이 바뀌었는지 한눈에)
        page.locator("#wMarketSeg").screenshot(path=os.path.join(SHOTS, "158-live-watchlist-market-seg-390.png"))

        page.click('#wMarketSeg button[data-market="all"]')
        page.wait_for_timeout(500)
        out["back"] = state(page)
        out["errors"] = errors[:5]
        browser.close()

    print(json.dumps(out, ensure_ascii=False, indent=2))
    a, k, u, b = out["all"], out["kr"], out["us"], out["back"]
    ok = (
        [x["n"] for x in a["seg"]] == ["12", "2", "10"]
        and len(a["hold"]) == 1 and len(a["watch"]) == 11
        and k["market"] == "kr" and k["hold"] == ["034020.KS"] and k["watch"] == ["087010.KQ"]
        and "2" in k["summary"]
        and u["market"] == "us" and u["holdHidden"] and len(u["watch"]) == 10
        and "10" in u["summary"]
        and b["market"] == "all" and len(b["hold"]) == 1 and len(b["watch"]) == 11
        and all(s["overflow"] <= 1 for s in (a, k, u, b))
        and all("20261210-5" in v for v in a["versions"] if v and "watchlist.js" in v)
    )
    print("\n라이브 확인:", "통과" if ok else "확인 필요")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
