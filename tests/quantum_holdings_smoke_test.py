#!/usr/bin/env python3
"""
⚛️ 양자주 탭 — 내 보유(토스) 평단·수량·평가손익 스모크 테스트

실제 Chromium 으로 public/ 을 띄우고, 토스 보유 응답(`GET /api/toss-holdings`)을
테스트 주입으로 넣어 확인한다(실제 계정·제어 API·구글 로그인은 쓰지 않는다).

  · 비로그인: 카드에 보유 줄(.qown)이 없고 상단 요약 바(#qTossBar)가 숨겨진다 (기존 화면 그대로)
  · 주입: 보유 6종목 카드에 내 평단·수량·평가손익(금액·수익률)이 붙고, 합산 바에 달러·원화 환산이 보인다
  · 수익은 빨강(--up) · 손실은 파랑(--down) 색
  · 카드를 눌러 상세로 가면 💼 토스 보유 카드(평단·수량·평가금액·평가손익·수익률·오늘)가 보인다
  · 390x844 폰에서 가로 넘침 0, 보유 줄이 잘리지 않음
  · 다시 로그아웃하면 보유 표시가 모두 사라진다

실행:
    python tests/quantum_holdings_smoke_test.py
결과 스크린샷: tests/screenshots/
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
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")

for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu", "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

checks: list[tuple[str, bool, str]] = []

# 서버(/api/toss-holdings)가 실제로 돌려주는 모양 — 2026-12-09 토스 Open API 응답에서 가져왔다
TOSS = [
    {"symbol": "034020", "name": "두산에너빌리티", "marketCountry": "KR", "currency": "KRW",
     "quantity": "1", "averagePurchasePrice": "47700", "lastPrice": "50100",
     "purchaseAmount": "47700",
     "marketValue": {"amount": "50100", "amountAfterCost": "49987"},
     "profitLoss": {"amount": "2400", "amountAfterCost": "2287", "rate": "5.03", "rateAfterCost": "4.79"},
     "dailyProfitLoss": {"amount": "400", "rate": "0.79"},
     "cost": {"commission": "13", "tax": "100"}},
    {"symbol": "ARQQ", "name": "아킷 퀀텀", "marketCountry": "US", "currency": "USD",
     "quantity": "0.186634", "averagePurchasePrice": "23.69", "lastPrice": "17.73",
     "purchaseAmount": "4.42",
     "marketValue": {"amount": "3.31", "amountAfterCost": "3.31"},
     "profitLoss": {"amount": "-1.11", "amountAfterCost": "-1.11", "rate": "-25.16", "rateAfterCost": "-25.16"},
     "dailyProfitLoss": {"amount": "-0.13", "rate": "-2.82"},
     "cost": {"commission": "0", "tax": None}},
    {"symbol": "IONQ", "name": "아이온큐", "marketCountry": "US", "currency": "USD",
     "quantity": "68.289492", "averagePurchasePrice": "26.71", "lastPrice": "30.26",
     "purchaseAmount": "1823.76",
     "marketValue": {"amount": "2066.44", "amountAfterCost": "2062.59"},
     "profitLoss": {"amount": "242.68", "amountAfterCost": "238.83", "rate": "13.31", "rateAfterCost": "13.09"},
     "dailyProfitLoss": {"amount": "-64.55", "rate": "-3.03"},
     "cost": {"commission": "3.85", "tax": None}},
    {"symbol": "LAES", "name": "실SQ", "marketCountry": "US", "currency": "USD",
     "quantity": "0.858019", "averagePurchasePrice": "2.1837", "lastPrice": "2.81",
     "purchaseAmount": "1.87",
     "marketValue": {"amount": "2.41", "amountAfterCost": "2.41"},
     "profitLoss": {"amount": "0.55", "amountAfterCost": "0.55", "rate": "28.67", "rateAfterCost": "28.67"},
     "dailyProfitLoss": {"amount": "-0.04", "rate": "-2.93"},
     "cost": {"commission": "0", "tax": None}},
    {"symbol": "QTEX", "name": "큐트렉스", "marketCountry": "US", "currency": "USD",
     "quantity": "116", "averagePurchasePrice": "0.9723", "lastPrice": "0.799",
     "purchaseAmount": "112.79",
     "marketValue": {"amount": "92.68", "amountAfterCost": "92.68"},
     "profitLoss": {"amount": "-20.11", "amountAfterCost": "-20.11", "rate": "-17.83", "rateAfterCost": "-17.98"},
     "dailyProfitLoss": {"amount": "0", "rate": "0"},
     "cost": {"commission": "0", "tax": None}},
    {"symbol": "QUBT", "name": "퀀텀 컴퓨팅", "marketCountry": "US", "currency": "USD",
     "quantity": "0.657333", "averagePurchasePrice": "5.7812", "lastPrice": "5.4",
     "purchaseAmount": "3.80",
     "marketValue": {"amount": "3.55", "amountAfterCost": "3.55"},
     "profitLoss": {"amount": "-0.25", "amountAfterCost": "-0.25", "rate": "-6.59", "rateAfterCost": "-6.59"},
     "dailyProfitLoss": {"amount": "-0.06", "rate": "-1.55"},
     "cost": {"commission": "0", "tax": None}},
    {"symbol": "RGTI", "name": "리게티 컴퓨팅", "marketCountry": "US", "currency": "USD",
     "quantity": "107.165069", "averagePurchasePrice": "9.8102", "lastPrice": "10.67",
     "purchaseAmount": "1051.31",
     "marketValue": {"amount": "1143.45", "amountAfterCost": "1141.30"},
     "profitLoss": {"amount": "92.14", "amountAfterCost": "89.99", "rate": "8.76", "rateAfterCost": "8.55"},
     "dailyProfitLoss": {"amount": "-28.93", "rate": "-2.75"},
     "cost": {"commission": "2.15", "tax": None}},
]
META = {
    "now": "2026-12-09T12:49:23+09:00",
    "fx": {"usdkrw": 1317.66, "at": "2026-12-09T12:49:23+09:00", "source": "Yahoo USDKRW=X"},
    "totals": {"total_usd": "3305.66", "total_krw": "49987"},
    "source": "toss-openapi /api/v1/holdings",
}
EXPECT_PROFIT = "+$307.90"          # 238.83 + 89.99 + 0.55 - 1.11 - 20.11 - 0.25 (수수료·세금 차감 후)
EXPECT_RATE = "10.27%"              # 307.90 / 2997.95


def is_expected_noise(text: str) -> bool:
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "gstatic.com", "firebase",
             "data/s/", "query1.finance.yahoo.com", "script.google.com", "allorigins", "codetabs")
    return any(n in text for n in noise)


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def own_rows(page) -> list[dict]:
    return page.evaluate("""() => Array.from(document.querySelectorAll('.qcard')).map((c) => {
        const own = c.querySelector('.qown');
        const pnl = c.querySelector('.qown-pnl');
        return {
          sym: c.dataset.symbol,
          has: !!own,
          text: own ? own.innerText.replace(/\\s+/g, ' ').trim() : '',
          pnlClass: pnl ? pnl.className : '',
          avg: own ? (own.querySelector('.qown-top b') || {}).textContent || '' : '',
          qty: own ? (own.querySelector('.qown-qty') || {}).textContent || '' : '',
          amount: pnl ? (pnl.querySelector('b') || {}).textContent || '' : '',
          rate: pnl ? (pnl.querySelector('em') || {}).textContent || '' : '',
        };
    })""")


def bar(page) -> dict:
    return page.evaluate("""() => {
        const b = document.getElementById('qTossBar');
        if (!b) return {exists: false};
        return {exists: true, hidden: b.hidden, text: b.innerText.replace(/\\s+/g, ' ').trim()};
    }""")


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and not is_expected_noise(m.text) else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # ── 1) 모듈 · 비로그인 ────────────────────────────────────────
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(2200)
        page.click('#tabNav button[data-tab="quantum"]')
        page.wait_for_timeout(900)

        check("토스 보유 모듈 로드", page.evaluate("!!(window.TossHoldings && window.TossHoldings.init)"))
        check("연동 설정 있음(config)", page.evaluate("window.TossHoldings.enabled()"))
        status = page.evaluate("window.TossHoldings.state.status")
        check("비로그인 상태에서는 조용함", status in ("signed_out", "loading", "error", "disabled"), status)
        cards0 = page.locator(".qcard").count()
        check("양자주 카드 14장(보유 6 + 관련주 8)", cards0 >= 14, str(cards0))
        check("비로그인: 보유 줄 없음", page.locator(".qown").count() == 0,
              str(page.locator(".qown").count()))
        b0 = bar(page)
        check("비로그인: 합산 바 숨김", b0.get("exists") and b0["hidden"], json.dumps(b0, ensure_ascii=False))
        check("비로그인: 카드 테두리 강조는 기존대로", page.locator('.qcard[data-holding="true"]').count() == 6,
              str(page.locator('.qcard[data-holding="true"]').count()))
        page.screenshot(path=os.path.join(SHOTS, "95-quantum-holdings-signed-out.png"), full_page=False)

        # ── 2) 토스 보유 응답 주입 ────────────────────────────────────
        page.evaluate("""([items, meta]) => window.TossHoldings.__test.injectForTest(items, meta)""", [TOSS, META])
        page.wait_for_timeout(600)
        check("주입 후 상태 ready", page.evaluate("window.TossHoldings.state.status") == "ready")

        rows = own_rows(page)
        with_own = {r["sym"]: r for r in rows if r["has"]}
        check("보유 6종목 카드에 보유 줄", len(with_own) == 6, json.dumps(sorted(with_own), ensure_ascii=False))
        check("보유 줄은 양자주 6종목에만", set(with_own) == {"IONQ", "RGTI", "QUBT", "ARQQ", "LAES", "QTEX"},
              json.dumps(sorted(with_own), ensure_ascii=False))
        check("토스에만 있는 034020 카드는 양자주 탭에 없음",
              "034020" not in [r["sym"] for r in rows])

        rgti = with_own.get("RGTI", {})
        check("RGTI 내 평단 $9.81", rgti.get("avg", "").strip() == "$9.81", rgti.get("avg", ""))
        check("RGTI 보유 107.17주", rgti.get("qty", "").strip() == "107.17주", rgti.get("qty", ""))
        check("RGTI 평가손익 +$89.99", rgti.get("amount", "").strip() == "+$89.99", rgti.get("amount", ""))
        check("RGTI 수익률 +8.55%", rgti.get("rate", "").strip() == "+8.55%", rgti.get("rate", ""))
        check("수익 카드는 상승색(up)", "up" in rgti.get("pnlClass", ""), rgti.get("pnlClass", ""))

        arqq = with_own.get("ARQQ", {})
        check("ARQQ 평가손익 −$1.11", arqq.get("amount", "").strip() == "−$1.11", arqq.get("amount", ""))
        check("ARQQ 수익률 -25.16%", arqq.get("rate", "").strip() == "-25.16%", arqq.get("rate", ""))
        check("손실 카드는 하락색(down)", "down" in arqq.get("pnlClass", ""), arqq.get("pnlClass", ""))

        qtex = with_own.get("QTEX", {})
        check("QTEX 평단 $0.9723(1달러 미만 4자리)", qtex.get("avg", "").strip() == "$0.9723", qtex.get("avg", ""))
        check("QTEX 보유 116주(소수 없음)", qtex.get("qty", "").strip() == "116주", qtex.get("qty", ""))

        laes = with_own.get("LAES", {})
        check("LAES 소수 0.8580주", laes.get("qty", "").strip() == "0.858주", laes.get("qty", ""))

        b1 = bar(page)
        check("합산 바 표시", b1.get("exists") and not b1["hidden"], json.dumps(b1, ensure_ascii=False))
        text = b1.get("text", "")
        check("합산 바에 보유 6종목", "6종목" in text, text)
        check(f"합산 평가손익 {EXPECT_PROFIT}", EXPECT_PROFIT in text, text)
        check(f"합산 수익률 ({EXPECT_RATE})", EXPECT_RATE in text, text)
        check("합산 바에 원화 환산(≈ ₩)", "≈ ₩" in text, text)
        check("합산 바에 기준 시각(12:49)", "12:49" in text, text)
        page.screenshot(path=os.path.join(SHOTS, "96-quantum-holdings-desktop.png"), full_page=False)
        page.locator("#quantumPanel").screenshot(path=os.path.join(SHOTS, "96b-quantum-holdings-panel.png"))

        # ── 3) 상세 화면의 💼 토스 보유 카드 ───────────────────────────
        page.click('.qcard[data-symbol="IONQ"]')
        page.wait_for_timeout(1400)
        check("카드를 누르면 주식 상세로", "stock=IONQ" in page.url, page.url)
        card = page.locator("#tossHoldCard")
        check("상세에 토스 보유 카드", card.is_visible())
        ctext = card.inner_text().replace("\n", " ")
        for label, want in (("💼 토스 보유", "💼 토스 보유"), ("수량 68.29주", "68.29주"),
                            ("평단 $26.71", "$26.71"), ("평가금액 $2,062.59", "$2,062.59"),
                            ("평가손익 +$238.83", "+$238.83"), ("수익률 +13.09%", "+13.09%")):
            check(f"상세 카드 — {label}", want in ctext, ctext)
        check("상세 카드에 오늘 손익", "오늘" in ctext and "-3.03%" in ctext.replace("−", "-"), ctext)
        page.screenshot(path=os.path.join(SHOTS, "97-quantum-detail-toss-holding.png"), full_page=False)

        page.click("#backToListBtn")
        page.wait_for_timeout(700)
        page.click('#tabNav button[data-tab="quantum"]')   # 상세를 열면 주식 탭으로 옮겨 가므로 돌아온다
        page.wait_for_timeout(700)

        # ── 4) 로그아웃하면 원상복구 ───────────────────────────────────
        page.evaluate("window.TossHoldings.__test.setStatusForTest('signed_out')")
        page.wait_for_timeout(500)
        check("로그아웃: 보유 줄 사라짐", page.locator(".qown").count() == 0,
              str(page.locator(".qown").count()))
        b2 = bar(page)
        check("로그아웃: 합산 바 숨김", b2["hidden"], json.dumps(b2, ensure_ascii=False))
        check("로그아웃: 카드 수 그대로", page.locator(".qcard").count() == cards0,
              f"{page.locator('.qcard').count()}/{cards0}")

        page.click('.qcard[data-symbol="IONQ"]')
        page.wait_for_timeout(1200)
        check("로그아웃: 상세 보유 카드 숨김", page.locator("#tossHoldCard").is_hidden())
        page.click("#backToListBtn")
        page.wait_for_timeout(600)
        page.click('#tabNav button[data-tab="quantum"]')
        page.wait_for_timeout(600)

        # ── 5) 폰 390px ────────────────────────────────────────────────
        mob = ctx.new_page()
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.goto(base, wait_until="networkidle")
        mob.wait_for_timeout(2000)
        mob.click('#tabNav button[data-tab="quantum"]')
        mob.wait_for_timeout(900)
        mob.evaluate("""([items, meta]) => window.TossHoldings.__test.injectForTest(items, meta)""", [TOSS, META])
        mob.wait_for_timeout(600)
        check("모바일: 보유 줄 6개", mob.locator(".qown").count() == 6, str(mob.locator(".qown").count()))
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 390 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        clipped = mob.evaluate("""() => Array.from(document.querySelectorAll('.qown, #qTossBar'))
            .filter((e) => e.scrollWidth - e.clientWidth > 1)
            .map((e) => (e.className || '') + ' ' + (e.scrollWidth - e.clientWidth))""")
        check("모바일에서 보유 줄·합산 바 잘리지 않음", not clipped, json.dumps(clipped, ensure_ascii=False))
        sizes = mob.evaluate("""() => {
            const b = document.querySelector('#qTossBar .qtoss-pnl b');
            const a = document.querySelector('.qown-pnl b');
            return {bar: b ? parseFloat(getComputedStyle(b).fontSize) : 0,
                    own: a ? parseFloat(getComputedStyle(a).fontSize) : 0};
        }""")
        check("모바일 금액 글자 16px 이상", sizes["bar"] >= 16 and sizes["own"] >= 16,
              json.dumps(sizes, ensure_ascii=False))
        mob.screenshot(path=os.path.join(SHOTS, "98-quantum-holdings-mobile390.png"), full_page=False)
        mob.locator("#qHoldGrid").screenshot(path=os.path.join(SHOTS, "98b-quantum-holdings-mobile390-cards.png"))
        mob.evaluate("document.getElementById('qTossBar').scrollIntoView({block: 'center'})")
        mob.wait_for_timeout(300)
        mob.screenshot(path=os.path.join(SHOTS, "99-quantum-holdings-mobile390-bar.png"), full_page=False)

        mob.click('.qcard[data-symbol="IONQ"]')   # 상세를 열면 주식 탭으로 옮겨 간다
        mob.wait_for_timeout(1600)
        check("모바일 상세: 토스 보유 카드", mob.locator("#tossHoldCard").is_visible())
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 상세 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        mob.locator("#tossHoldCard").screenshot(path=os.path.join(SHOTS, "99b-quantum-detail-mobile390-holding.png"))
        mob.close()

        check("콘솔 오류 없음", not errors, json.dumps(errors[:5], ensure_ascii=False))
        browser.close()

    passed = sum(1 for _n, ok, _d in checks if ok)
    total = len(checks)
    print(f"\n{passed}/{total} 통과")
    if passed != total:
        for name, ok, detail in checks:
            if not ok:
                print(f"  ✗ {name} {detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
