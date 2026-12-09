#!/usr/bin/env python3
"""라이브 확인 — https://jungjs-stock.web.app
   ⭐ 종수 관심종목(미국 바이오 4종목) 카드 + 종목 분석 카드 글씨 크기(폰 390px).

  1) ⭐ 종수 관심종목 탭: VRTX·GILD·LLY·CORT 카드와 '추천 사유' 줄 확인
  2) VRTX 상세 → 📋 종목 분석 카드 글씨 크기(본문 18px 기준) 확인
  3) ⚛️ 양자주 탭 → IONQ 상세 → 같은 분석 카드 확인

  python scripts/live_watchlist_analysis_shot.py
스크린샷: stock-site/screenshots/15x-live-*.png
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

BIO = ["VRTX", "GILD", "LLY", "CORT"]


def analysis_fonts(page) -> dict:
    return page.evaluate("""() => {
      const card = document.getElementById('analysisCard');
      if (!card || card.hidden) return {visible: false};
      const px = (sel) => { const e = card.querySelector(sel); return e ? parseFloat(getComputedStyle(e).fontSize) : null; };
      return {
        visible: true,
        heads: Array.from(card.querySelectorAll('.an-sec h4')).map((h) => h.textContent.trim()),
        tags: Array.from(card.querySelectorAll('.an-tag')).map((t) => t.textContent.trim()),
        h3: px('.an-head h3'), h4: px('.an-sec h4'), body: px('.an-p'), list: px('.an-list'),
        news: px('.an-news a'), meta: px('.an-news-meta'), src: px('.an-src'), foot: px('.an-foot'),
        overflow: document.documentElement.scrollWidth - window.innerWidth,
      };
    }""")


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    out: dict = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True, device_scale_factor=2)
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and "Failed to load resource" not in m.text else None)

        # ── 1) ⭐ 종수 관심종목 ────────────────────────────────
        page.goto(LIVE, wait_until="networkidle")
        page.wait_for_timeout(2500)
        page.click("#tabWatchlist")
        page.wait_for_selector("#wWatchGrid .qcard", timeout=15000)
        page.wait_for_timeout(800)
        out["watchlist"] = page.evaluate("""() => {
          const cards = Array.from(document.querySelectorAll('#watchlistLayout .qcard'));
          return {
            count: cards.length,
            symbols: cards.map((c) => c.dataset.symbol),
            picks: Array.from(document.querySelectorAll('#wWatchGrid .w-pick')).map((e) => e.textContent.replace(/\\s+/g, ' ').trim()),
            pickFont: (() => { const e = document.querySelector('.w-pick'); return e ? parseFloat(getComputedStyle(e).fontSize) : null; })(),
            overflow: document.documentElement.scrollWidth - window.innerWidth,
            v: Array.from(document.querySelectorAll('script[src]')).map((s) => s.getAttribute('src')).filter((s) => s.includes('watchlist.js') || s.includes('app.js')),
          };
        }""")
        page.screenshot(path=os.path.join(SHOTS, "150-live-watchlist-390.png"), full_page=True)
        page.screenshot(path=os.path.join(SHOTS, "150b-live-watchlist-390-top.png"))
        page.locator("#wWatchGrid").screenshot(path=os.path.join(SHOTS, "151-live-watchlist-bio-cards-390.png"))

        # ── 2) VRTX 상세 → 종목 분석 카드 ──────────────────────
        page.locator('#wWatchGrid .qcard[data-symbol="VRTX"]').click()
        page.wait_for_timeout(3000)
        page.wait_for_function("() => { const c = document.getElementById('analysisCard'); return c && !c.hidden; }", timeout=15000)
        out["vrtx"] = analysis_fonts(page)
        page.evaluate("""() => { const c = document.getElementById('analysisCard');
          window.scrollTo(0, window.scrollY + c.getBoundingClientRect().top - 215); }""")
        page.wait_for_timeout(500)
        page.screenshot(path=os.path.join(SHOTS, "152-live-vrtx-analysis-390.png"))
        page.locator("#analysisCard").screenshot(path=os.path.join(SHOTS, "152b-live-vrtx-analysis-card-390.png"))

        # ── 3) ⚛️ 양자주 IONQ 상세 → 같은 분석 카드 ─────────────
        page.goto(LIVE, wait_until="networkidle")
        page.wait_for_timeout(2000)
        page.click("#tabQuantum")
        page.wait_for_selector("#qHoldGrid .qcard", timeout=15000)
        page.wait_for_timeout(800)
        page.locator('#qHoldGrid .qcard[data-symbol="IONQ"]').first.click()
        page.wait_for_timeout(3000)
        page.wait_for_function("() => { const c = document.getElementById('analysisCard'); return c && !c.hidden; }", timeout=15000)
        out["ionq"] = analysis_fonts(page)
        page.evaluate("""() => { const c = document.getElementById('analysisCard');
          window.scrollTo(0, window.scrollY + c.getBoundingClientRect().top - 215); }""")
        page.wait_for_timeout(500)
        page.screenshot(path=os.path.join(SHOTS, "153-live-ionq-analysis-390.png"))
        page.locator("#analysisCard").screenshot(path=os.path.join(SHOTS, "153b-live-ionq-analysis-card-390.png"))

        out["errors"] = errors[:5]
        browser.close()

    print(json.dumps(out, ensure_ascii=False, indent=2))
    w = out.get("watchlist") or {}
    ok = (w.get("count") == 6 and all(s in (w.get("symbols") or []) for s in BIO)
          and len(w.get("picks") or []) == 4
          and (out.get("vrtx") or {}).get("visible") and ((out.get("vrtx") or {}).get("body") or 0) >= 17
          and (out.get("ionq") or {}).get("visible") and ((out.get("ionq") or {}).get("body") or 0) >= 17)
    print("\n라이브 확인:", "통과" if ok else "확인 필요")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
