#!/usr/bin/env python3
"""⭐ 종수 관심종목 — 직접 검색·추가·빼기 UI 스모크 테스트 (개발용)

오라클 서버(auto-control)와 구글 로그인은 실제로 부르지 않는다.
Playwright 의 page.route 로 `/api/watchlist*` 응답을 가짜로 돌려주고,
로그인 상태만 흉내 내어 화면 동작을 확인한다.

  · 로그인 전 — 검색창·× 는 보이지만 누르면 로그인 안내만 뜨고(카드 이동·삭제 없음)
  · 로그인 후 — 서버가 합친 목록(기본 − 뺀 것 + 넣은 것)으로 다시 그려지는지
  · 검색 → 결과 목록(+ 추가) → 카드가 바로 생기는지 / 토스트
  · × 한 번 = '빼기?' 확인, 두 번 = 빼기 + 토스트 '되돌리기' → 되돌리면 카드 복귀
  · 390px 폰에서 가로 오버플로 없음

실행:
    python tests/watchlist_admin_smoke_test.py
스크린샷: screenshots/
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
SHOTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "screenshots")
DATA = os.path.join(ROOT, "data", "watchlist.json")

for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu", "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def fake_item(symbol: str, name: str, market: str = "US") -> dict:
    cur = "KRW" if market == "KR" else "USD"
    price = 185000 if cur == "KRW" else 188.4
    return {
        "symbol": symbol, "ticker": symbol.split(".")[0], "name": name, "nameKo": name,
        "nameEn": name, "market": market, "group": "kr" if market == "KR" else "us",
        "currency": cur, "holding": False, "note": None,
        "price": price, "prevClose": price, "change": 0, "changePercent": 1.2,
        "ma5": price, "ma20": price * 0.97, "ma60": price * 1.05, "rsi14": 52.1, "prevRsi14": 50.0,
        "low20": price * 0.9, "low6m": price * 0.8, "high6m": price * 1.3,
        "distMa20": 3.1, "distLow20": -10.0, "distLow6m": -20.0,
        "support1": {"label": "MA20", "caption": "1차 예상 저점 (단기)", "value": price * 0.97, "distPct": 3.1},
        "support2": {"label": "6개월 최저", "caption": "2차 바닥 (6개월 최저)", "value": price * 0.8, "distPct": -20.0},
        "status": {"code": "ma_uptrend", "label": "5·20일선 정배열 상승", "tone": "wait", "hint": "추세 지속"},
        "spark": [price * (0.9 + 0.01 * i) for i in range(126)],
        "bars": 250, "updatedAt": "2026-12-10T06:00:00+00:00",
        "sparkPoints": 126, "sparkDays": 126,
    }


class FakeApi:
    """서버 대역 — added/removed 를 기억하고 payload 를 다시 만든다."""

    def __init__(self, base):
        self.base = base
        self.base_items = [i for i in base.get("items") or []]
        self.removed = []
        self.added = []

    def symbols(self):
        return [i["symbol"] for i in self.base_items if i["symbol"] not in self.removed] + \
               [i["symbol"] for i in self.added]

    def payload(self):
        items = [dict(i) for i in self.base_items if i["symbol"] not in self.removed] + \
                [dict(i) for i in self.added]
        return {
            "ok": True, "email": "jungjs1981@gmail.com",
            "generatedAt": "2026-12-10T06:00:00+09:00", "guide": "양자주 탭과 같은 기준",
            "count": len(items), "items": items,
            "summary": {"holdingCount": 1, "extraCount": len(items) - 1, "buyCount": 0,
                        "nearCount": 0, "oversoldCount": 0, "overheatCount": 0, "downtrendCount": 0},
            "custom": {"added": [i["symbol"] for i in self.added], "removed": list(self.removed)},
        }

    def search(self, q):
        ql = q.lower()
        out = []
        for c in (("NVDA", "엔비디아", "US"), ("005930.KS", "삼성전자", "KR")):
            sym, name, mk = c
            if ql in sym.lower() or q in name:
                out.append({"symbol": sym, "ticker": sym.split(".")[0], "name": name, "market": mk,
                            "currency": "KRW" if mk == "KR" else "USD", "exchange": "TEST",
                            "source": "naver", "inList": sym in self.symbols()})
        return {"ok": True, "query": q, "results": out}

    def handle(self, route):
        req = route.request
        url = req.url
        from urllib.parse import urlparse, parse_qs
        path = urlparse(url).path.rstrip("/")
        if path.endswith("/api/watchlist-search"):
            q = (parse_qs(urlparse(url).query).get("q") or [""])[0]
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(self.search(q), ensure_ascii=False))
            return True
        if path.endswith("/api/watchlist") and req.method == "GET":
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(self.payload(), ensure_ascii=False))
            return True
        if path.endswith("/api/watchlist/add"):
            body = json.loads(req.post_data or "{}")
            sym = str(body.get("symbol") or "")
            name = body.get("name") or sym
            market = "KR" if sym.endswith((".KS", ".KQ")) else "US"
            if sym in self.removed:
                self.removed.remove(sym)
                item = next(i for i in self.base_items if i["symbol"] == sym)
                route.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"ok": True, "restored": True, "symbol": sym,
                                               "item": item, "payload": self.payload()}, ensure_ascii=False))
                return True
            if not any(i["symbol"] == sym for i in self.added):
                self.added.append(fake_item(sym, name, market))
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "added": True, "symbol": sym,
                                           "item": self.added[-1], "payload": self.payload()}, ensure_ascii=False))
            return True
        if path.endswith("/api/watchlist/remove"):
            body = json.loads(req.post_data or "{}")
            sym = str(body.get("symbol") or "")
            before = len(self.added)
            self.added = [i for i in self.added if i["symbol"] != sym]
            if len(self.added) == before and sym not in self.removed:
                self.removed.append(sym)
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "removed": True, "symbol": sym,
                                           "payload": self.payload()}, ensure_ascii=False))
            return True
        return False


def is_expected_noise(text: str) -> bool:
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "query1.finance.yahoo.com",
             "script.google.com", "allorigins", "codetabs", "cdn.jsdelivr.net",
             "securetoken.googleapis.com", "identitytoolkit", "firebase")
    return any(n in text for n in noise)


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    if not os.path.exists(DATA):
        print("public/data/watchlist.json 이 없습니다 — python scripts/watchlist.py 를 먼저 실행하세요.")
        return 1
    base_data = json.load(open(DATA, encoding="utf-8"))
    total = len(base_data.get("items") or [])

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])

        # ── 1) 로그인 전 — 읽기 전용 + 로그인 안내 ───────────────────
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                  device_scale_factor=2)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.goto(base, wait_until="networkidle")
        page.click("#tabWatchlist")
        page.wait_for_selector("#wWatchGrid .qcard")
        page.wait_for_timeout(800)

        check("검색창·검색 버튼 표시", page.locator("#wSearchInput").is_visible()
              and page.locator("#wSearchBtn").is_visible())
        check("로그인 안내 문구", "로그인" in page.locator("#wAccount").inner_text(),
              page.locator("#wAccount").inner_text())
        check("카드마다 빼기(×) 버튼", page.locator("#watchlistLayout .w-del").count() == total,
              str(page.locator("#watchlistLayout .w-del").count()))

        page.fill("#wSearchInput", "엔비디아")
        page.wait_for_timeout(500)
        check("로그인 전 검색 → 로그인 안내", page.locator("#wResults").is_visible()
              and "구글 로그인" in page.locator("#wResults").inner_text(),
              page.locator("#wResults").inner_text())

        first = page.locator("#wWatchGrid .qcard").first
        sym0 = first.get_attribute("data-symbol")
        first.locator(".w-del").click()
        page.wait_for_timeout(400)
        check("로그인 전 × → 삭제 대신 로그인 토스트", page.locator("#wToast").is_visible()
              and "로그인" in page.locator("#wToast").inner_text(),
              page.locator("#wToast").inner_text())
        check("로그인 전 × → 카드 그대로·상세로 이동 안 함",
              page.locator("#wWatchGrid .qcard").count() == total and page.evaluate("location.hash") == "",
              page.evaluate("location.hash"))
        page.screenshot(path=os.path.join(SHOTS, "60-watchlist-admin-signedout.png"), full_page=True)

        # ── 2) 로그인 흉내 — 서버 목록으로 다시 그리기 ─────────────────
        api = FakeApi(base_data)
        page.route("**/api/watchlist**", lambda route: api.handle(route) or route.continue_())
        page.evaluate("""() => window.WatchlistAdmin.__test.setUser(
            { email: 'jungjs1981@gmail.com', getIdToken: () => Promise.resolve('test-token') })""")
        page.evaluate("() => window.WatchlistAdmin.fetchRemote(true)")
        page.wait_for_timeout(600)
        check("로그인 후 서버 목록 표시", page.locator("#watchlistLayout .qcard").count() == total,
              str(page.locator("#watchlistLayout .qcard").count()))
        check("로그인 상태 문구", "같이 저장" in page.locator("#wAccount").inner_text(),
              page.locator("#wAccount").inner_text())

        # 서버가 'CORT 를 뺀 목록'을 주면 카드가 사라진다
        api.removed = ["CORT"]
        page.evaluate("() => window.WatchlistAdmin.fetchRemote(true)")
        page.wait_for_timeout(500)
        check("서버에서 뺀 종목(CORT)은 안 보임",
              page.locator('#watchlistLayout .qcard[data-symbol="CORT"]').count() == 0)
        api.removed = []
        page.evaluate("() => window.WatchlistAdmin.fetchRemote(true)")
        page.wait_for_timeout(500)

        # ── 3) 검색 → + 추가 → 카드 등장 ────────────────────────────
        page.fill("#wSearchInput", "엔비디아")
        page.wait_for_timeout(800)
        rows = page.locator("#wResults .w-result")
        check("검색 결과에 NVDA", rows.count() >= 1
              and "NVDA" in page.locator("#wResults").inner_text(),
              page.locator("#wResults").inner_text())
        rows.first.locator(".w-result-add").click()
        page.wait_for_timeout(900)
        check("추가 후 NVDA 카드 생김",
              page.locator('#watchlistLayout .qcard[data-symbol="NVDA"]').count() == 1)
        check("추가 후 카드 수 +1", page.locator("#watchlistLayout .qcard").count() == total + 1,
              str(page.locator("#watchlistLayout .qcard").count()))
        check("추가 토스트", page.locator("#wToast").is_visible()
              and "담았어요" in page.locator("#wToast").inner_text(),
              page.locator("#wToast").inner_text())
        card = page.locator('#watchlistLayout .qcard[data-symbol="NVDA"]')
        check("추가된 카드 이름·가격", "엔비디아" in card.inner_text() and "$" in card.inner_text(),
              card.inner_text()[:120])
        page.screenshot(path=os.path.join(SHOTS, "61-watchlist-admin-added.png"), full_page=True)

        # ── 4) × 두 번 → 빼기 → 되돌리기 ─────────────────────────────
        card.locator(".w-del").click()
        page.wait_for_timeout(300)
        check("× 한 번 → '빼기?' 확인 상태(아직 안 뺌)",
              page.locator('#watchlistLayout .qcard[data-symbol="NVDA"]').count() == 1
              and "빼기?" in page.locator('#watchlistLayout .qcard[data-symbol="NVDA"] .w-del').inner_text(),
              page.locator('#watchlistLayout .qcard[data-symbol="NVDA"] .w-del').inner_text())
        page.locator('#watchlistLayout .qcard[data-symbol="NVDA"] .w-del').click()
        page.wait_for_timeout(900)
        check("× 두 번 → 카드 빠짐",
              page.locator('#watchlistLayout .qcard[data-symbol="NVDA"]').count() == 0)
        check("빼기 토스트 + 되돌리기 버튼", page.locator("#wToast").is_visible()
              and page.locator("#wToastAction").is_visible()
              and "되돌리기" in page.locator("#wToastAction").inner_text(),
              page.locator("#wToast").inner_text())
        page.locator("#wToastAction").click()
        page.wait_for_timeout(900)
        check("되돌리기 → NVDA 카드 복귀",
              page.locator('#watchlistLayout .qcard[data-symbol="NVDA"]').count() == 1)
        page.screenshot(path=os.path.join(SHOTS, "62-watchlist-admin-undo.png"), full_page=True)

        # ── 5) 폰 390px 가로 오버플로 ────────────────────────────────
        page.fill("#wSearchInput", "삼성")
        page.wait_for_timeout(800)
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("390px 검색 결과 열어도 가로 오버플로 없음", overflow <= 1, f"overflow={overflow}")
        wide = page.evaluate("""() => Array.from(document.querySelectorAll('#wResults .w-result, #watchlistLayout .qcard'))
          .filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1).length""")
        check("390px 결과·카드가 화면 밖으로 안 넘침", wide == 0, f"넘침 {wide}개")
        page.screenshot(path=os.path.join(SHOTS, "63-watchlist-admin-search-390.png"), full_page=True)

        # ── 6) 새로고침 뒤에도 로그인 전 화면이 정상 ──────────────────
        check("콘솔·페이지 오류 없음", not [e for e in errors if not is_expected_noise(e)],
              "; ".join(errors[:4]))
        browser.close()

    httpd.shutdown()
    ok = sum(1 for _, o, _ in checks if o)
    print(f"\n{ok}/{len(checks)} 통과 — 스크린샷 {SHOTS}")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
