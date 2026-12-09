#!/usr/bin/env python3
"""라이브 확인 — ⭐ 종수 관심종목 직접 검색·추가·빼기 UI (폰 390px).

https://jungjs-stock.web.app 에 배포된 화면을 실제 Chromium 으로 열어 확인한다.

  1) 관심종목 탭: 검색창·로그인 안내·카드마다 × 버튼, 기본 12종목 그대로
  2) 로그인 전 검색 → '구글 로그인' 안내, × → 로그인 토스트(카드 이동·삭제 없음)
  3) 브라우저에서 오라클 제어 API(터널)까지 닿는지 — 토큰 없이 GET /api/watchlist → 401
  4) 390px 가로 오버플로 0, 콘솔 오류 0
스크린샷: stock-site/screenshots/17x-live-watchlist-admin-*.png

  python scripts/live_watchlist_admin_shot.py
"""
from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "screenshots")
LIVE = "https://jungjs-stock.web.app/"
API = "https://inventory-wisconsin-sudden-coleman.trycloudflare.com"
for _p in ("/workspace/.libs/usr/lib/x86_64-linux-gnu", "/workspace/.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True, device_scale_factor=2)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(LIVE, wait_until="networkidle")
        page.click("#tabWatchlist")
        page.wait_for_selector("#wHoldGrid .qcard", timeout=15000)
        page.wait_for_timeout(1500)

        n = page.locator("#watchlistLayout .qcard").count()
        check("라이브 관심종목 카드 12", n == 12, str(n))
        check("검색창·검색 버튼", page.locator("#wSearchInput").is_visible()
              and page.locator("#wSearchBtn").is_visible())
        check("로그인 안내", "로그인" in page.locator("#wAccount").inner_text(),
              page.locator("#wAccount").inner_text())
        dels = page.locator("#watchlistLayout .w-del").count()
        check("카드마다 × 버튼 12", dels == 12, str(dels))
        page.screenshot(path=os.path.join(SHOTS, "170-live-watchlist-admin.png"), full_page=True)

        page.fill("#wSearchInput", "삼성전자")
        page.wait_for_timeout(600)
        check("로그인 전 검색 → 구글 로그인 안내", page.locator("#wResults").is_visible()
              and "구글 로그인" in page.locator("#wResults").inner_text(),
              page.locator("#wResults").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "171-live-watchlist-admin-search.png"), full_page=True)

        first = page.locator("#wHoldGrid .qcard").first
        first.locator(".w-del").click()
        page.wait_for_timeout(500)
        check("로그인 전 × → 로그인 토스트", page.locator("#wToast").is_visible()
              and "로그인" in page.locator("#wToast").inner_text(),
              page.locator("#wToast").inner_text())
        check("로그인 전 × → 상세로 이동 안 함", page.evaluate("location.hash") == "",
              page.evaluate("location.hash"))
        page.screenshot(path=os.path.join(SHOTS, "172-live-watchlist-admin-toast.png"), full_page=True)

        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("390px 가로 오버플로 없음", overflow <= 1, f"overflow={overflow}")

        # 브라우저(라이브 origin) → 오라클 API CORS·터널 확인 (토큰 없이 401 이면 정상)
        api = page.evaluate("""async (base) => {
          try {
            const res = await fetch(base + '/api/watchlist', { cache: 'no-store' });
            let body = null;
            try { body = await res.json(); } catch (e) {}
            return { status: res.status, code: body && body.code };
          } catch (e) { return { error: String(e) }; }
        }""", API)
        check("라이브에서 오라클 API 도달(토큰 없이 401)", api.get("status") == 401, json.dumps(api))

        check("콘솔·페이지 오류 없음", not errors, "; ".join(errors[:3]))
        browser.close()

    ok = sum(1 for _, o, _ in checks if o)
    print(f"\n{ok}/{len(checks)} 통과 — 스크린샷 {SHOTS}")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
