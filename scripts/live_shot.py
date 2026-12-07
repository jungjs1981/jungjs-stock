#!/usr/bin/env python3
"""라이브 사이트 모바일(390x844) 스크린샷 — 탭과 섹션을 지정해 찍는다.

  python scripts/live_shot.py 46-live-quantum-added-qtum.png qWatchTitle
  python scripts/live_shot.py 47-live-quantum-kr.png qKrTitle
  python scripts/live_shot.py 53-live-watchlist.png wHoldTitle watchlist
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

# 탭별로 누를 버튼과 첫 카드가 그려지는 곳
TABS = {
    "quantum": {"button": "#tabQuantum", "grid": "#qHoldGrid .qcard", "layout": "#quantumLayout"},
    "watchlist": {"button": "#tabWatchlist", "grid": "#wHoldGrid .qcard", "layout": "#watchlistLayout"},
}


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else "live-quantum.png"
    anchor = sys.argv[2] if len(sys.argv) > 2 else "qHoldTitle"
    tab = sys.argv[3] if len(sys.argv) > 3 else "quantum"
    cfg = TABS.get(tab) or TABS["quantum"]
    os.makedirs(SHOTS, exist_ok=True)
    out = os.path.join(SHOTS, name)
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                            has_touch=True, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(LIVE, wait_until="networkidle")
        page.wait_for_timeout(1500)
        page.click(cfg["button"])
        page.wait_for_selector(cfg["grid"], timeout=15000)
        page.wait_for_timeout(1200)
        el = page.locator(f"#{anchor}")
        if anchor != "top" and el.count():
            el.scroll_into_view_if_needed()
            page.evaluate("(a) => { const r = document.getElementById(a).getBoundingClientRect();"
                          " window.scrollBy(0, r.top - 90); }", anchor)
        page.wait_for_timeout(900)
        page.screenshot(path=out)
        info = page.evaluate("""(sel) => {
          const layout = document.querySelector(sel);
          return {
            cards: Array.from(layout.querySelectorAll('.qcard')).map(c => c.dataset.symbol),
            names: Array.from(layout.querySelectorAll('.qname')).map(n => n.textContent.trim()),
            prices: Array.from(layout.querySelectorAll('.qprice')).map(n => n.textContent.trim()),
            overflow: document.documentElement.scrollWidth - window.innerWidth,
            tabs: Array.from(document.querySelectorAll('#tabNav .tab')).map(b => b.textContent.trim()),
            updated: (document.querySelector('#wUpdated, #qUpdated') || {}).textContent,
          };
        }""", cfg["layout"])
        print(out)
        print(info)
        b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
