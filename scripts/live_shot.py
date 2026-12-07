#!/usr/bin/env python3
"""라이브 사이트 모바일(390x844) 스크린샷 — 양자주 탭 특정 섹션까지 스크롤해 찍는다.

  python scripts/live_shot.py 46-live-quantum-added-qtum.png qWatchTitle
  python scripts/live_shot.py 47-live-quantum-kr.png qKrTitle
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


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else "live-quantum.png"
    anchor = sys.argv[2] if len(sys.argv) > 2 else "qHoldTitle"
    os.makedirs(SHOTS, exist_ok=True)
    out = os.path.join(SHOTS, name)
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                            has_touch=True, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(LIVE, wait_until="networkidle")
        page.wait_for_timeout(1500)
        page.click("#tabQuantum")
        page.wait_for_selector("#qHoldGrid .qcard", timeout=15000)
        page.wait_for_timeout(1200)
        el = page.locator(f"#{anchor}")
        if el.count():
            el.scroll_into_view_if_needed()
            page.evaluate("(a) => { const r = document.getElementById(a).getBoundingClientRect();"
                          " window.scrollBy(0, r.top - 90); }", anchor)
        page.wait_for_timeout(900)
        page.screenshot(path=out)
        info = page.evaluate("""() => ({
          hold: Array.from(document.querySelectorAll('#qHoldGrid .qcard')).map(c=>c.dataset.symbol),
          watch: Array.from(document.querySelectorAll('#qWatchGrid .qcard')).map(c=>c.dataset.symbol),
          kr: Array.from(document.querySelectorAll('#qKrGrid .qcard')).map(c=>c.dataset.symbol),
          overflow: document.documentElement.scrollWidth - window.innerWidth,
        })""")
        print(out)
        print(info)
        b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
