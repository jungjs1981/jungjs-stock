#!/usr/bin/env python3
"""⭐ 종수 관심종목 — 토스 보유 자동 편입 UI 스모크 테스트 (개발용)

오라클 서버·토스 API·구글 로그인은 실제로 부르지 않는다. Playwright 의 page.route 로
`/api/watchlist` 응답을 '서버가 토스 보유를 합친 모양 그대로' 가짜로 돌려주고,
로그인 상태만 흉내 내어 화면을 본다. (보유 값은 2026-12-10 실제 토스 계좌 기준)

  · 💼 보유 종목 — 토스에서 산 국내 3종목(가온전선·RFHIC·에이비엘바이오) + 토스에도 들고 있는 두산에너빌리티
  · 카드마다 '보유' + '토스' 배지, 내 평단·수량·평가손익(수수료·세금 차감 후) 줄
  · 보유 카드에는 빼기(×) 버튼이 없다 — 전량 매도하면 자동으로 빠지는 카드
  · 상단 💼 토스 보유 합산 바(종목 수·평가손익·기준 시각)
  · 시장 필터·요약 칩·보유/지켜보는 섹션 개수가 토스 보유를 포함해 다시 계산되는지
  · 카드를 누르면 #stock=SYMBOL 상세로 이동하는지(가온전선 data/s/000500.KS.json 사용)
  · 390px 폰에서 가로 오버플로 없음

실행:
    python tests/watchlist_toss_smoke_test.py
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


def is_expected_noise(text: str) -> bool:
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "query1.finance.yahoo.com",
             "script.google.com", "allorigins", "codetabs", "cdn.jsdelivr.net",
             "securetoken.googleapis.com", "identitytoolkit", "firebase")
    return any(n in text for n in noise)


def toss_item(symbol, name, price, qty, avg, profit, rate, day, day_rate, market="KR"):
    cur = "KRW" if market == "KR" else "USD"
    return {
        "symbol": symbol, "ticker": symbol.split(".")[0], "name": name, "nameKo": name,
        "nameEn": name, "market": market, "group": "kr" if market == "KR" else "us",
        "currency": cur, "holding": True, "tossHolding": True, "note": None,
        "price": price, "prevClose": price, "change": 0, "changePercent": day_rate,
        "ma5": price * 0.99, "ma20": price * 0.94, "ma60": price * 1.1,
        "rsi14": 48.4, "prevRsi14": 45.0,
        "low20": price * 0.9, "low6m": price * 0.8, "high6m": price * 1.3,
        "distMa20": -6.0, "distLow20": -10.0, "distLow6m": -20.0,
        "support1": {"label": "MA20", "caption": "1차 예상 저점 (단기)",
                     "value": round(price * 0.94), "distPct": -6.0},
        "support2": {"label": "6개월 최저", "caption": "2차 바닥 (6개월 최저)",
                     "value": round(price * 0.8), "distPct": -20.0},
        "status": {"code": "hold_above", "label": "20일선 위 숨고르기", "tone": "wait",
                   "hint": "추세 유지 — 조정 시 분할"},
        "backtest": {"range": "2y", "bars": 486, "signals": 21,
                     "h10": {"days": 10, "trades": 21, "winRate": 61.9, "avgReturn": 1.8},
                     "h21": {"days": 21, "trades": 21, "winRate": 57.1, "avgReturn": 4.2},
                     "lastSignal": "2026-10-02"},
        "spark": [price * (0.9 + 0.001 * i) for i in range(126)],
        "sparkPoints": 126, "sparkDays": 126, "bars": 486,
        "updatedAt": "2026-12-10T14:20:00+09:00",
        "toss": {"currency": cur, "qty": qty, "avgPrice": avg, "lastPrice": price,
                 "purchaseAmount": avg * qty, "marketValue": price * qty,
                 "profit": profit, "profitRate": rate, "profitBeforeCost": profit + 1000,
                 "profitRateBeforeCost": rate + 0.1,
                 "dayProfit": day, "dayRate": day_rate},
    }


TOSS_ITEMS = [
    toss_item("000500.KS", "가온전선", 260000, 3, 259000, 1207, 0.15, 7500, 0.96),
    toss_item("218410.KQ", "RFHIC", 67400, 21, 67300, -1139, -0.08, -2100, -0.14),
    toss_item("298380.KQ", "에이비엘바이오", 46700, 20, 46700, -2148, -0.22, -25000, -2.67),
]


def payload(base_data: dict) -> dict:
    """서버(watchlist_store.snapshot)가 만드는 모양 — 토스 보유를 합친 목록."""
    base = [dict(i) for i in base_data.get("items") or []]
    # 토스에서도 들고 있는 기본 종목(두산에너빌리티)은 새 카드를 만들지 않고 보유로 표시만 바꾼다
    dou = next((i for i in base if i["symbol"] == "034020.KS"), None)
    if dou is not None:
        dou.update({"holding": True, "tossHolding": True,
                    "toss": {"currency": "KRW", "qty": 1, "avgPrice": 49800, "lastPrice": 49800,
                             "profit": 0, "profitRate": 0.0, "profitBeforeCost": 0,
                             "profitRateBeforeCost": 0.0, "dayProfit": -100, "dayRate": -0.2}})
    items = [i for i in base if i.get("holding")] + [i for i in base if not i.get("holding")]
    items = [dict(i) for i in items] + [dict(i) for i in TOSS_ITEMS]
    return {
        "ok": True, "email": "jungjs1981@gmail.com",
        "generatedAt": "2026-12-10T14:25:00+09:00", "guide": "양자주 탭과 같은 기준",
        "source": "Yahoo Finance (일봉 2년) · 서버 저장 관심종목 · 토스 보유 종목",
        "count": len(items), "items": items,
        "summary": {"holdingCount": 4, "extraCount": len(items) - 4, "buyCount": 1,
                    "nearCount": 5, "oversoldCount": 0, "overheatCount": 0, "downtrendCount": 1},
        "toss": {"available": True, "count": 4, "at": "2026-12-10T14:24:00+09:00",
                 "stale": False, "error": None, "excluded": ["ARQQ", "IONQ", "LAES", "QTEX", "QUBT", "RGTI"],
                 "totals": {"profit_loss_krw": "5100", "profit_loss_usd": "445.53",
                            "profit_loss_after_cost_krw": "-2080", "profit_loss_after_cost_usd": "439.22",
                            "total_krw": "3122220", "total_usd": "3437.18",
                            "daily_profit_loss_krw": "-19600", "daily_profit_loss_usd": "-74.04",
                            "profit_loss_rate": "7.47", "profit_loss_rate_after_cost": "7.25"},
                 "pending": []},
        "custom": {"added": [], "removed": []},
    }


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    if not os.path.exists(DATA):
        print("public/data/watchlist.json 이 없습니다 — python scripts/watchlist.py 를 먼저 실행하세요.")
        return 1
    base_data = json.load(open(DATA, encoding="utf-8"))
    body = payload(base_data)
    total = body["count"]

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                  device_scale_factor=2)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and not is_expected_noise(m.text) else None)
        page.route("**/api/watchlist**", lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(body, ensure_ascii=False)))
        page.goto(base, wait_until="networkidle")
        page.click("#tabWatchlist")
        page.wait_for_selector("#wWatchGrid .qcard")
        page.wait_for_timeout(500)

        # 로그인 흉내 → 서버 목록(토스 보유 포함)
        page.evaluate("""() => window.WatchlistAdmin.__test.setUser(
            { email: 'jungjs1981@gmail.com', getIdToken: () => Promise.resolve('test-token') })""")
        page.evaluate("() => window.WatchlistAdmin.fetchRemote(true)")
        page.wait_for_timeout(800)

        check("로그인 후 서버 목록(토스 보유 포함) 표시",
              page.locator("#watchlistLayout .qcard").count() == total,
              f"{page.locator('#watchlistLayout .qcard').count()} / {total}")

        hold_syms = page.evaluate("Array.from(document.querySelectorAll('#wHoldGrid .qcard')).map(c=>c.dataset.symbol)")
        watch_syms = page.evaluate("Array.from(document.querySelectorAll('#wWatchGrid .qcard')).map(c=>c.dataset.symbol)")
        check("보유 4종목 — 두산(토스 보유)·가온전선·RFHIC·에이비엘바이오",
              sorted(hold_syms) == sorted(["034020.KS", "000500.KS", "218410.KQ", "298380.KQ"]),
              json.dumps(hold_syms, ensure_ascii=False))
        check("지켜보는 11종목", len(watch_syms) == total - 4, json.dumps(watch_syms, ensure_ascii=False))
        check("두산에너빌리티 카드가 중복 없이 1장",
              page.locator('#watchlistLayout .qcard[data-symbol="034020.KS"]').count() == 1)
        check("'토스' 배지 4개(보유 카드)", page.locator("#wHoldGrid .qtag-toss").count() == 4,
              str(page.locator("#wHoldGrid .qtag-toss").count()))
        check("'보유' 배지 4개", page.locator("#wHoldGrid .qtag-hold").count() == 4,
              str(page.locator("#wHoldGrid .qtag-hold").count()))
        check("보유 카드에는 빼기(×) 없음", page.locator("#wHoldGrid .w-del").count() == 0,
              str(page.locator("#wHoldGrid .w-del").count()))
        check("지켜보는 카드에는 빼기(×) 11개", page.locator("#wWatchGrid .w-del").count() == total - 4,
              str(page.locator("#wWatchGrid .w-del").count()))

        # 내 평단·수량·평가손익 줄
        own = page.locator('#wHoldGrid .qcard[data-symbol="000500.KS"] .qown')
        check("가온전선 카드 — 내 평단·수량·평가손익 줄", own.count() == 1)
        own_txt = " ".join(own.inner_text().split()) if own.count() else ""
        check("가온전선 — 평단 259,000원 · 3주", "259,000원" in own_txt and "3주" in own_txt, own_txt)
        check("가온전선 — 평가손익 +1,207원 (+0.15%)",
              "+1,207원" in own_txt and "+0.15%" in own_txt, own_txt)
        rfhic = " ".join(page.locator('#wHoldGrid .qcard[data-symbol="218410.KQ"] .qown').inner_text().split())
        check("RFHIC — 평가손익 −1,139원 (-0.08%)", "−1,139원" in rfhic and "-0.08%" in rfhic, rfhic)
        check("평가손익 손실은 down 색 클래스",
              page.locator('#wHoldGrid .qcard[data-symbol="218410.KQ"] .qown-pnl.down').count() == 1)

        # 상단 토스 합산 바
        bar = page.locator("#wTossBar")
        bar_txt = " ".join(bar.inner_text().split())
        check("토스 보유 합산 바 표시", bar.is_visible() and "토스 보유 4종목" in bar_txt, bar_txt)
        check("합산 평가손익 −2,080원 · +$439.22", "−2,080원" in bar_txt and "+$439.22" in bar_txt, bar_txt)
        check("기준 시각 표시", "기준" in bar_txt, bar_txt)

        summary_txt = " ".join(page.locator("#wSummary").inner_text().split())
        check("요약 칩 — 보유 4·총 15종목", "총 15" in summary_txt, summary_txt)

        # 시장 필터 — 국내는 보유 4 + 지켜보는 1(펩트론)
        page.click('#wMarketSeg button[data-market="kr"]')
        page.wait_for_timeout(400)
        h_kr = page.evaluate("Array.from(document.querySelectorAll('#wHoldGrid .qcard')).map(c=>c.dataset.symbol)")
        w_kr = page.evaluate("Array.from(document.querySelectorAll('#wWatchGrid .qcard')).map(c=>c.dataset.symbol)")
        check("국내 필터 — 보유 4(토스) · 지켜보는 펩트론", len(h_kr) == 4 and w_kr == ["087010.KQ"],
              json.dumps({"hold": h_kr, "watch": w_kr}, ensure_ascii=False))
        check("국내 필터 — 토스 바 그대로", bar.is_visible() and "토스 보유 4종목" in bar_txt)
        page.screenshot(path=os.path.join(SHOTS, "180-watchlist-toss-390-kr.png"), full_page=True)

        page.click('#wMarketSeg button[data-market="all"]')
        page.wait_for_timeout(400)

        # 카드 클릭 → 상세(가온전선)
        page.click('#wHoldGrid .qcard[data-symbol="000500.KS"]')
        page.wait_for_timeout(2500)
        check("가온전선 상세로 이동", page.evaluate("location.hash") == "#stock=000500.KS",
              page.evaluate("location.hash"))
        check("상세 화면 — 이름 표시", "가온전선" in page.locator("#stockName").inner_text(),
              page.locator("#stockName").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "181-watchlist-toss-detail-390.png"), full_page=True)
        page.go_back()
        page.wait_for_timeout(1200)
        if not page.locator("#watchlistLayout").is_visible():
            page.click("#tabWatchlist")
            page.wait_for_timeout(600)

        # ── 경합: 정적 목록 응답이 로그인 목록보다 늦게 도착해도 토스 보유가 덮이지 않는지 ──
        page.evaluate("""async (payload) => {
          window.Watchlist.setRemoteMode(false);      // 정적 목록 모드로 되돌리면 load 가 시작된다
          const pending = window.Watchlist.load(true);  // 정적 watchlist.json 요청(늦게 도착)
          window.Watchlist.applyRemote(payload);        // 그 사이 서버 목록이 먼저 도착
          await pending;
        }""", body)
        page.wait_for_timeout(600)
        check("정적 목록이 늦게 도착해도 토스 보유 유지(경합 방지)",
              page.locator("#wHoldGrid .qcard").count() == 4
              and page.locator("#wTossBar").is_visible(),
              f"hold={page.locator('#wHoldGrid .qcard').count()}")

        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("390px 가로 오버플로 없음", overflow <= 1, f"overflow={overflow}")
        wide = page.evaluate("""() => Array.from(document.querySelectorAll('#watchlistLayout .qcard, #wTossBar'))
          .filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1).length""")
        check("390px 카드·토스 바가 화면 밖으로 안 넘침", wide == 0, f"넘침 {wide}개")
        page.screenshot(path=os.path.join(SHOTS, "180-watchlist-toss-390-all.png"), full_page=True)

        check("콘솔·페이지 오류 없음", not errors, "; ".join(errors[:4]))
        browser.close()

    httpd.shutdown()
    ok = sum(1 for _, o, _ in checks if o)
    print(f"\n{ok}/{len(checks)} 통과 — 스크린샷 {SHOTS}")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
