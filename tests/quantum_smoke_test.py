#!/usr/bin/env python3
"""⚛️ 양자주 탭 스모크 테스트 (개발용)

public/ 을 로컬로 띄워 Playwright(Chromium)로 양자주 탭을 실제로 렌더링해 확인한다.

  · 탭 바에 '⚛️ 양자주'가 있고, 누르면 quantum.json 으로 현황판이 그려지는지
  · 보유 6종목(보유 배지 + 강조) / 추가 관련주 4종목(QTUM 디파이언스 양자 ETF 포함, QMCO 제외) /
    국내 양자보안 4종목이 세 섹션으로 섞이지 않고 나뉘는지, 국내 종목이 '원' 표기로 나오는지
  · 카드마다 현재가·등락률·상태 배지·1차 예상 저점/2차 바닥·MA5/MA20/RSI14 가 있는지
  · 카드를 누르면 #stock=SYMBOL 상세 차트로 이동하는지 (index.json 에 없는 QTEX 포함)
  · 360x800 · 390x844 모바일에서 가로 오버플로 0건인지

실행:
    python tests/quantum_smoke_test.py
스크린샷: screenshots/ (저장소 루트 — 보고용)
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
DATA = os.path.join(ROOT, "data", "quantum.json")

# 샌드박스 환경에서 chromium 이 요구하는 라이브러리(libnspr4 등)가 시스템이 아닌
# 작업폴더에 받아져 있으면 그것을 찾도록 한다. (보통 CI·일반 PC에서는 no-op)
for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu", "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


# 매수 타이밍 정렬 규칙 — utils.js 의 U.sortByTiming 과 같다
# 상태(buy→watch→wait→hot→avoid) → 저점 거리(0.5% 묶음) → 2년 1달 승률 → 거리 → 데이터 순서
TONE_RANK = {"buy": 0, "watch": 1, "wait": 2, "hot": 3, "avoid": 4}
DIST_BUCKET = 0.5


def tone_rank(item: dict | None) -> int:
    tone = ((item or {}).get("status") or {}).get("tone")
    return TONE_RANK.get(tone, TONE_RANK["wait"])


def near_of(item: dict | None) -> float:
    d = ((item or {}).get("support1") or {}).get("distPct")
    if isinstance(d, bool) or not isinstance(d, (int, float)):
        return float("inf")
    return abs(float(d))


def win_of(item: dict | None) -> float:
    h = (((item or {}).get("backtest") or {}).get("h21")) or {}
    w = h.get("winRate")
    return -1.0 if w is None else float(w)


def timing_order(rows: list[tuple[int, dict]]) -> list[str]:
    def key(r):
        idx, it = r
        near = near_of(it)
        return (tone_rank(it), (float("inf") if near == float("inf") else near / DIST_BUCKET),
                -win_of(it), near, idx)
    return [it["symbol"] for _, it in sorted(rows, key=key)]


def is_kr_item(it: dict) -> bool:
    return (it.get("group") == "kr" or it.get("currency") == "KRW"
            or str(it.get("symbol", "")).endswith((".KQ", ".KS")))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def is_expected_noise(text: str) -> bool:
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "query1.finance.yahoo.com",
             "script.google.com", "allorigins", "codetabs", "cdn.jsdelivr.net")
    return any(n in text for n in noise)


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    if not os.path.exists(DATA):
        print("public/data/quantum.json 이 없습니다 — python scripts/quantum.py 를 먼저 실행하세요.")
        return 1
    expected = json.load(open(DATA, encoding="utf-8"))
    exp_items = expected.get("items") or []
    by_sym = {i.get("symbol"): i for i in exp_items}
    unique_items = [i for i in exp_items if i.get("symbol")]
    exp_hold = timing_order([(n, i) for n, i in enumerate(unique_items) if i.get("holding")])
    exp_kr = timing_order([(n, i) for n, i in enumerate(unique_items)
                           if not i.get("holding") and is_kr_item(i)])
    exp_extra = timing_order([(n, i) for n, i in enumerate(unique_items)
                              if not i.get("holding") and not is_kr_item(i)])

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

        # ── 1) 탭 진입 ────────────────────────────────────────────
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(1500)
        check("탭 바에 양자주 탭", page.locator('#tabNav .tab[data-tab="quantum"]').count() == 1,
              page.locator("#tabNav").inner_text().replace("\n", " "))
        check("탭 라벨에 ⚛️", "⚛️" in page.locator('#tabQuantum').inner_text(),
              page.locator("#tabQuantum").inner_text())

        page.click("#tabQuantum")
        page.wait_for_selector("#qHoldGrid .qcard", timeout=8000)
        page.wait_for_timeout(600)
        check("양자주 탭 활성", page.locator("#tabQuantum").get_attribute("aria-selected") == "true")
        check("양자주 화면 보임", page.locator("#quantumLayout").is_visible() and page.locator("#stockLayout").is_hidden())
        check("body data-tab", page.evaluate("document.body.dataset.tab") == "quantum")

        # ── 2) 데이터 · 카드 구성 ─────────────────────────────────
        hold_syms = page.evaluate("Array.from(document.querySelectorAll('#qHoldGrid .qcard')).map(c=>c.dataset.symbol)")
        extra_syms = page.evaluate("Array.from(document.querySelectorAll('#qWatchGrid .qcard')).map(c=>c.dataset.symbol)")
        kr_syms = page.evaluate("Array.from(document.querySelectorAll('#qKrGrid .qcard')).map(c=>c.dataset.symbol)")
        check("보유 6종목 카드", hold_syms == exp_hold, json.dumps(hold_syms))
        check("추가 관련주 4종목 카드", extra_syms == exp_extra, json.dumps(extra_syms))
        check("QTUM(디파이언스 양자 ETF) 카드 포함", "QTUM" in (hold_syms + extra_syms), json.dumps(extra_syms))
        check("QMCO 카드 없음", "QMCO" not in (hold_syms + extra_syms + kr_syms), json.dumps(hold_syms + extra_syms))
        check("국내 양자보안 4종목 카드", kr_syms == exp_kr, json.dumps(kr_syms))
        for label, syms in (("보유", hold_syms), ("추가 관련주", extra_syms), ("국내", kr_syms)):
            ranks = [tone_rank(by_sym.get(s)) for s in syms]
            check(f"{label} 카드 — 매수 타이밍 순(buy→watch→wait→hot→avoid)", ranks == sorted(ranks),
                  json.dumps(list(zip(syms, ranks))))
        bt_lines = page.evaluate("Array.from(document.querySelectorAll('#quantumLayout .bt-line')).map(e=>e.textContent.replace(/\\s+/g,' ').trim())")
        check("카드마다 2년 저점 승률 한 줄(14장)", len(bt_lines) == len(unique_items)
              and all("2년 저점 승률" in t and "1달" in t and "2주" in t for t in bt_lines),
              json.dumps(bt_lines[:3], ensure_ascii=False))
        shown = page.evaluate("Array.from(document.querySelectorAll('#quantumLayout .qcard')).map(c=>c.dataset.symbol)")
        bt_ok = True
        for sym, t in zip(shown, bt_lines):
            h21 = (((by_sym.get(sym, {}).get("backtest") or {}).get("h21")) or {}).get("winRate")
            if h21 is not None and f"1달 {int(h21 + 0.5)}%" not in t:
                bt_ok = False
        check("2년 저점 승률 숫자 = 데이터(h21 승률)", bt_ok, json.dumps(bt_lines[:3], ensure_ascii=False))
        kr_prices = page.evaluate("Array.from(document.querySelectorAll('#qKrGrid .qcard .qprice')).map(e=>e.textContent.trim())")
        check("국내 종목 원화 표기(‘원’)", bool(kr_prices) and all(t.endswith("원") and "," in t for t in kr_prices),
              json.dumps(kr_prices, ensure_ascii=False))
        us_prices = page.evaluate("Array.from(document.querySelectorAll('#qWatchGrid .qcard .qprice')).map(e=>e.textContent.trim())")
        check("해외 종목 달러 표기($)", bool(us_prices) and all(t.startswith("$") for t in us_prices),
              json.dumps(us_prices, ensure_ascii=False))
        check("보유 배지 = 보유 종목 수",
              page.locator('#qHoldGrid .qtag-hold').count() == len(exp_hold),
              str(page.locator('#qHoldGrid .qtag-hold').count()))
        check("비보유 카드에 보유 배지 없음", page.locator('#qWatchGrid .qtag-hold').count() == 0)
        check("보유 카드 강조 표시",
              page.locator('#qHoldGrid .qcard[data-holding="true"]').count() == len(exp_hold))

        parts = page.evaluate("""() => {
          const cards = Array.from(document.querySelectorAll('#quantumLayout .qcard'));
          const ok = cards.every((c) => {
            const name = c.querySelector('.qname');
            const price = c.querySelector('.qprice');
            const chg = c.querySelector('.qchg');
            const status = c.querySelector('.qstatus');
            const levels = c.querySelectorAll('.qlevel');
            const inds = c.querySelector('.qinds');
            const spark = c.querySelector('.qspark svg');
            const q = price ? price.textContent.trim() : '';
            return !!(name && name.textContent.trim() && price && (q.includes('$') || q.endsWith('원'))
              && chg && /%/.test(chg.textContent) && status && status.textContent.trim()
              && levels.length >= 2 && inds && /MA5/.test(inds.textContent) && /MA20/.test(inds.textContent)
              && /RSI/.test(inds.textContent) && spark);
          });
          const first = cards[0];
          return {
            ok,
            count: cards.length,
            levelSample: Array.from(first.querySelectorAll('.qlevel')).map((l) => l.textContent.replace(/\\s+/g, ' ').trim()),
            statusSample: first.querySelector('.qstatus').textContent.trim(),
          };
        }""")
        check("카드 구성(이름·현재가·등락·배지·저점 2개·MA/RSI·스파크)", parts["ok"], json.dumps(parts, ensure_ascii=False)[:400])
        check("1차 예상 저점·2차 바닥 모두 표시", all("1차 예상 저점" in t or "2차 바닥" in t for t in parts["levelSample"]),
              json.dumps(parts["levelSample"], ensure_ascii=False))

        guide = page.locator("#qGuide").inner_text()
        check("가이드 문구(20일선 지지·5일선 회복 / RSI 30 탈출)", "20일선 지지" in guide and "RSI 30 탈출" in guide, guide)
        updated = page.locator("#qUpdated").inner_text()
        check("갱신 시각 표시", "갱신" in updated and "—" not in updated, updated)
        check("요약 칩 표시", page.locator("#qSummary .qchip").count() >= 2,
              str(page.locator("#qSummary .qchip").count()))
        summary_txt = " ".join(page.locator("#qSummary").inner_text().split())
        check(f"요약 칩 총 {len(exp_items)}종목", f"총 {len(exp_items)} 종목" in summary_txt or f"총 {len(exp_items)}종목" in summary_txt,
              summary_txt)
        check("섹션 제목 3개(보유·추가·국내)",
              all(page.locator(f"#{i}").count() == 1 for i in ("qHoldTitle", "qWatchTitle", "qKrTitle")))
        page.screenshot(path=os.path.join(SHOTS, "40-quantum-desktop.png"), full_page=True)

        # ── 2b) 새로고침해도 양자주 탭 유지 ──────────────────────────
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(1200)
        check("새로고침 후 양자주 탭 유지",
              page.locator("#tabQuantum").get_attribute("aria-selected") == "true"
              and page.locator("#quantumLayout").is_visible())
        check("새로고침 후 카드 유지",
              page.locator("#qHoldGrid .qcard").count() == len(exp_hold),
              str(page.locator("#qHoldGrid .qcard").count()))

        # ── 3) 카드 클릭 → 상세 차트 (index.json 에 없는 QTEX) ──────
        page.click('#qHoldGrid .qcard[data-symbol="QTEX"]')
        page.wait_for_timeout(2500)
        check("QTEX 상세로 이동", page.evaluate("location.hash") == "#stock=QTEX", page.evaluate("location.hash"))
        check("상세 화면 표시", page.locator("#stockView").is_visible() and page.locator("#quantumLayout").is_hidden())
        check("QTEX 이름 표시", "큐트렉스" in page.locator("#stockName").inner_text(),
              page.locator("#stockName").inner_text())
        check("QTEX 차트 캔버스 렌더", page.locator("#priceChart canvas").count() > 0,
              str(page.locator("#priceChart canvas").count()))
        page.screenshot(path=os.path.join(SHOTS, "42-quantum-holding-detail.png"), full_page=True)

        # ── 3b) 국내 종목 카드 → 상세 (index.json 에 없는 SK텔레콤) ──
        page.go_back()
        page.wait_for_timeout(900)
        if not page.locator("#quantumLayout").is_visible():
            page.click("#tabQuantum")
            page.wait_for_timeout(600)
        page.click('#qKrGrid .qcard[data-symbol="017670.KS"]')
        page.wait_for_timeout(2500)
        check("국내 종목 상세로 이동", page.evaluate("location.hash") == "#stock=017670.KS", page.evaluate("location.hash"))
        check("SK텔레콤 이름 표시", "SK텔레콤" in page.locator("#stockName").inner_text(),
              page.locator("#stockName").inner_text())
        check("국내 종목 차트 렌더", page.locator("#priceChart canvas").count() > 0,
              str(page.locator("#priceChart canvas").count()))

        # 목록으로 돌아와 양자주 탭 복귀
        page.go_back()
        page.wait_for_timeout(800)
        page.click("#tabQuantum")
        page.wait_for_timeout(600)

        # ── 4) 모바일 360 · 390 ───────────────────────────────────
        for w, h, tag in [(360, 800, "360"), (390, 844, "390")]:
            mob = browser.new_context(viewport={"width": w, "height": h}, is_mobile=True,
                                      has_touch=True, device_scale_factor=2)
            mp = mob.new_page()
            mp.on("pageerror", lambda e: errors.append(f"pageerror({tag}): {e}"))
            mp.goto(base, wait_until="networkidle")
            mp.wait_for_timeout(1200)
            mp.click("#tabQuantum")
            mp.wait_for_selector("#qHoldGrid .qcard", timeout=8000)
            mp.wait_for_timeout(500)
            overflow = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            check(f"모바일 {w}px 가로 오버플로 없음", overflow <= 1, f"overflow={overflow}")
            # 카드 하나하나가 화면 폭을 넘지 않는지
            wide = mp.evaluate("""() => Array.from(document.querySelectorAll('#quantumLayout .qcard'))
              .filter((c) => c.getBoundingClientRect().right > window.innerWidth + 1).length""")
            check(f"모바일 {w}px 카드가 화면 밖으로 넘치지 않음", wide == 0, f"넘친 카드 {wide}개")
            tabbar = mp.evaluate("""() => {
              const nav = document.getElementById('tabNav');
              const r = nav.getBoundingClientRect();
              const btns = Array.from(nav.querySelectorAll('.tab')).map((b) => {
                const br = b.getBoundingClientRect();
                return { label: b.textContent.trim(), left: Math.round(br.left), right: Math.round(br.right), top: Math.round(br.top) };
              });
              return { right: Math.round(r.right), vw: window.innerWidth, btns };
            }""")
            check(f"모바일 {w}px 탭 바가 화면 안에", tabbar["right"] <= tabbar["vw"] + 1, json.dumps(tabbar, ensure_ascii=False))
            same_row = len({b["top"] for b in tabbar["btns"]}) == 1
            check(f"모바일 {w}px 탭 {len(tabbar['btns'])}개가 한 줄", same_row and len(tabbar["btns"]) == 4, json.dumps(tabbar["btns"], ensure_ascii=False))
            names = mp.evaluate("Array.from(document.querySelectorAll('#qHoldGrid .qname')).map(n=>n.textContent)")
            check(f"모바일 {w}px 보유 종목 이름(한글)", "아이온큐" in names, json.dumps(names, ensure_ascii=False))
            mp.screenshot(path=os.path.join(SHOTS, f"41-quantum-mobile-{tag}.png"), full_page=True)
            mp.locator("#qHoldGrid").screenshot(path=os.path.join(SHOTS, f"41b-quantum-mobile-{tag}-holdings.png"))
            mob.close()

        check("콘솔·페이지 오류 없음", not errors, "; ".join(errors[:4]))
        browser.close()

    ok = sum(1 for _, o, _ in checks if o)
    print(f"\n{ok}/{len(checks)} 통과 — 스크린샷 {SHOTS}")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
