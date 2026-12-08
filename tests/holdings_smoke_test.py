#!/usr/bin/env python3
"""
한투 보유 종목(💼) 스모크 테스트 — 메인 주식 탭 최상단 고정·보유 배지·보유 필터

실제 Chromium으로 public/ 을 띄우고, 서버 응답 대역(테스트 주입)으로
한투 국내(011200 HMM·032830 삼성생명)와 미국(WMB) 보유 종목을 넣어 확인한다.
(실제 계좌·제어 API·구글 로그인은 쓰지 않는다)

준비:
    pip install playwright
    python -m playwright install chromium

실행:
    python tests/holdings_smoke_test.py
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
checks: list[tuple[str, bool, str]] = []

# 서버(/api/kis-holdings)가 실제로 돌려주는 모양 그대로
HOLDINGS = [
    {"symbol": "011200", "code": "011200", "name": "HMM", "market": "KR", "currency": "KRW",
     "exchange": "KOSPI", "qty": "1", "entry_price": "24500", "last_price": "24050",
     "return_pct": "-1.84", "entry_time": "2026-12-07T13:03:16+09:00",
     "bot": "kis-signal-trader", "bot_label": "한투 국내 스윙"},
    {"symbol": "032830", "code": "032830", "name": "삼성생명", "market": "KR", "currency": "KRW",
     "exchange": "KOSPI", "qty": "1", "entry_price": "274000", "last_price": "276000",
     "return_pct": "0.73", "entry_time": "2026-12-08T13:39:00+09:00",
     "bot": "kis-signal-trader", "bot_label": "한투 국내 스윙"},
    {"symbol": "WMB", "code": "WMB", "name": "윌리엄스 컴퍼니스", "market": "US", "currency": "USD",
     "exchange": "NYSE", "qty": "3", "entry_price": "74.35", "last_price": "73.50",
     "return_pct": "-1.14", "entry_time": "2026-12-03T10:14:04-05:00",
     "bot": "kis-us-signal-trader", "bot_label": "한투 미국 스윙"},
]
HELD = ["011200.KS", "032830.KS", "WMB"]


def is_expected_noise(text: str) -> bool:
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "data/s/",
             "query1.finance.yahoo.com", "gstatic.com", "firebase")
    return any(n in text for n in noise)


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def cards(page) -> list[dict]:
    return page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card')).map((c) => ({
        sym: c.dataset.symbol,
        held: c.dataset.holding === 'true',
        badge: (c.querySelector('.sc-hold-tag') || {}).textContent || '',
        hold: (c.querySelector('.sc-hold') || {}).textContent || '',
        price: (c.querySelector('.sc-price') || {}).textContent || '',
        name: (c.querySelector('.sc-name') || {}).textContent || '',
        market: ((c.querySelector('.sc-meta .tag') || {}).textContent || '').trim(),
    }))""")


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

        # ── 1) 모듈 탑재 · 로그아웃 상태 ───────────────────────────
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(2500)
        check("보유 모듈 로드", page.evaluate("!!(window.Holdings && window.Holdings.init)"))
        check("연동 설정 있음(config)", page.evaluate("window.Holdings.enabled()"))
        status = page.evaluate("window.Holdings.state.status")
        check("비로그인 상태에서는 조용함", status in ("signed_out", "loading", "error", "disabled"), status)
        check("보유 필터 버튼 존재",
              page.locator('#filterSeg button[data-filter="hold"]').count() == 1)
        check("로그아웃 시 보유 개수 숨김", page.locator("#cntHold").is_hidden())
        index_n = page.evaluate("window.Data.indexList.length")
        check("보유 없을 때 카드 수 = index.json", page.locator(".stock-card").count() == index_n,
              f"{page.locator('.stock-card').count()}/{index_n}")

        # ── 2) 서버 응답 대역 주입 ─────────────────────────────────
        page.evaluate("""(items) => window.Holdings.__test.injectForTest(items)""", HOLDINGS)
        page.wait_for_timeout(400)
        check("주입 후 상태 ready", page.evaluate("window.Holdings.state.status") == "ready")
        check("보유 개수 배지 = 3", page.locator("#cntHold").inner_text() == "3",
              page.locator("#cntHold").inner_text())
        rows = cards(page)
        check("보유 카드 3장에 data-holding", sum(1 for c in rows if c["held"]) == 3,
              json.dumps([c["sym"] for c in rows if c["held"]], ensure_ascii=False))
        check("보유 배지 = '보유' 3개",
              sum(1 for c in rows if c["badge"].strip() == "보유") == 3)
        check("맨 위 3장이 보유 종목", set(c["sym"] for c in rows[:3]) == set(HELD),
              json.dumps([c["sym"] for c in rows[:3]], ensure_ascii=False))
        check("맨 위 3장 모두 보유", all(c["held"] for c in rows[:3]))
        check("4번째부터는 비보유", all(not c["held"] for c in rows[3:]))
        by_sym = {c["sym"]: c for c in rows}
        check("HMM 카드에 수량·평단", "1주" in by_sym["011200.KS"]["hold"] and "24,500" in by_sym["011200.KS"]["hold"],
              by_sym["011200.KS"]["hold"])
        check("WMB(목록 밖 보유)도 카드로 보임", "WMB" in by_sym,
              json.dumps(sorted(by_sym)[:5], ensure_ascii=False))
        check("WMB 가격 = $73.50", by_sym.get("WMB", {}).get("price", "").strip() == "$73.50",
              by_sym.get("WMB", {}).get("price", ""))
        check("전체 개수에 목록 밖 보유 포함",
              page.locator("#cntAll").inner_text() == str(index_n + 1),
              f"{page.locator('#cntAll').inner_text()}/{index_n + 1}")
        check("안내 문구에 보유 고정 표시", "한투 보유 3종목" in page.locator("#listNote").inner_text(),
              page.locator("#listNote").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "80-holdings-top-desktop.png"), full_page=False)

        # ── 3) 어떤 정렬에서도 최상단 ──────────────────────────────
        for sort in ("change", "default", "signal"):
            page.click(f'#sortSeg button[data-sort="{sort}"]')
            page.wait_for_timeout(350)
            r = cards(page)
            top_held = all(c["held"] for c in r[:3]) and not any(c["held"] for c in r[3:])
            check(f"{sort} 정렬에서도 보유 최상단", top_held,
                  json.dumps([c["sym"] for c in r[:4]], ensure_ascii=False))

        # ── 4) 필터 ────────────────────────────────────────────────
        page.click('#filterSeg button[data-filter="hold"]')
        page.wait_for_timeout(400)
        r = cards(page)
        check("보유 필터 = 보유만 3장", len(r) == 3 and all(c["held"] for c in r),
              json.dumps([c["sym"] for c in r], ensure_ascii=False))
        check("보유 필터에도 보유 배지", all(c["badge"].strip() == "보유" for c in r))
        page.screenshot(path=os.path.join(SHOTS, "81-holdings-filter-desktop.png"), full_page=False)

        page.click('#filterSeg button[data-filter="kr"]')
        page.wait_for_timeout(400)
        r = cards(page)
        check("국내 필터에서도 보유 최상단(2장)",
              set(c["sym"] for c in r[:2]) == {"011200.KS", "032830.KS"} and all(c["held"] for c in r[:2]),
              json.dumps([c["sym"] for c in r[:3]], ensure_ascii=False))
        check("국내 필터 카드 수 = 국내+0", len(r) == int(page.locator("#cntKr").inner_text()),
              f"{len(r)}/{page.locator('#cntKr').inner_text()}")

        page.click('#filterSeg button[data-filter="us"]')
        page.wait_for_timeout(400)
        r = cards(page)
        check("미국 필터에서 WMB 최상단", r and r[0]["sym"] == "WMB" and r[0]["held"],
              json.dumps([c["sym"] for c in r[:3]], ensure_ascii=False))
        check("미국 필터 카드 수 = 미국+1(WMB)", len(r) == int(page.locator("#cntUs").inner_text()),
              f"{len(r)}/{page.locator('#cntUs').inner_text()}")

        page.click('#filterSeg button[data-filter="watch"]')
        page.wait_for_timeout(400)
        r = cards(page)
        held_in_watch = [c["sym"] for c in r if c["held"]]
        check("관심종목 필터에서도 보유 종목은 맨 위",
              not r or all(c["held"] for c in r[:len(held_in_watch)]),
              json.dumps([c["sym"] for c in r[:3]], ensure_ascii=False))

        page.click('#filterSeg button[data-filter="all"]')
        page.wait_for_timeout(400)

        # ── 5) 로그아웃으로 되돌리면 원상복구 ─────────────────────
        page.evaluate("window.Holdings.__test.setStatusForTest('signed_out')")
        page.wait_for_timeout(400)
        check("로그아웃 시 보유 배지 사라짐", page.locator(".sc-hold-tag").count() == 0)
        check("로그아웃 시 카드 수 = index.json", page.locator(".stock-card").count() == index_n,
              f"{page.locator('.stock-card').count()}/{index_n}")
        check("로그아웃 시 보유 개수 숨김", page.locator("#cntHold").is_hidden())

        page.click('#filterSeg button[data-filter="hold"]')
        page.wait_for_timeout(500)
        check("로그아웃 + 보유 필터에서 필터가 바뀌지 않음",
              "active" in (page.get_attribute('#filterSeg button[data-filter="all"]', "class") or ""))

        # ── 5-1) 불러오기 실패(error) 상태 안내 ────────────────
        page.evaluate("(items) => window.Holdings.__test.injectForTest(items)", HOLDINGS)
        page.wait_for_timeout(300)
        page.click('#filterSeg button[data-filter="hold"]')
        page.wait_for_timeout(400)
        page.evaluate("window.Holdings.__test.setStatusForTest('error', '서버 응답이 늦습니다.')")
        page.wait_for_timeout(400)
        empty = page.locator("#listEmpty").inner_text()
        check("실패 상태에서는 원인과 재시도 안내", "불러오지 못했습니다" in empty and "서버 응답이 늦습니다" in empty, empty)
        page.click('#filterSeg button[data-filter="hold"]')
        page.wait_for_timeout(400)
        check("실패 상태에서는 로그인 팝업 대신 재시도",
              page.locator("#toast").inner_text().startswith("한투 보유 종목을 다시"),
              page.locator("#toast").inner_text())

        # ── 6) 로그인 실패 토스트 경로 ────────────────────────────
        page.evaluate("window.Holdings.__test.setStatusForTest('signed_out')")
        page.wait_for_timeout(300)
        page.evaluate("""() => { window.Holdings.signIn = async () => ({ ok: false, message: '테스트 로그인 실패' }); }""")
        page.click('#filterSeg button[data-filter="hold"]')
        page.wait_for_timeout(500)
        toast = page.locator("#toast").inner_text()
        check("로그인 실패 시 안내 토스트", "테스트 로그인 실패" in toast, toast)

        # ── 7) 보유가 0종목일 때의 보유 필터 ────────────────────
        page.evaluate("window.Holdings.__test.injectForTest([])")
        page.wait_for_timeout(300)
        page.click('#filterSeg button[data-filter="hold"]')
        page.wait_for_timeout(400)
        empty = page.locator("#listEmpty").inner_text()
        check("보유 0종목이면 보유 필터에 안내", "들고 있는 종목이 없습니다" in empty, empty)

        # ── 8) 보유 카드 → 상세 이동 ──────────────────────────────
        page.evaluate("""(items) => window.Holdings.__test.injectForTest(items)""", HOLDINGS)
        page.wait_for_timeout(300)
        page.click('#filterSeg button[data-filter="all"]')
        page.wait_for_timeout(300)
        page.click('.stock-card[data-symbol="011200.KS"]')
        page.wait_for_timeout(1200)
        check("보유 카드를 누르면 상세로", page.locator("#detailWrap").is_visible()
              and "stock=011200.KS" in page.url, page.url)
        page.click("#backToListBtn")
        page.wait_for_timeout(600)

        # ── 8) 모바일 390px ───────────────────────────────────────
        mob = ctx.new_page()
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.goto(base, wait_until="networkidle")
        mob.wait_for_timeout(2200)
        mob.evaluate("""(items) => window.Holdings.__test.injectForTest(items)""", HOLDINGS)
        mob.wait_for_timeout(500)
        check("모바일 보유 개수 배지", mob.locator("#cntHold").inner_text() == "3")
        r = cards(mob)
        check("모바일에서도 보유 최상단", all(c["held"] for c in r[:3]),
              json.dumps([c["sym"] for c in r[:4]], ensure_ascii=False))
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        mob.screenshot(path=os.path.join(SHOTS, "82-holdings-mobile-390-top.png"), full_page=False)
        mob.locator("#stockListView").screenshot(path=os.path.join(SHOTS, "83-holdings-mobile-390-list.png"))
        mob.click('#filterSeg button[data-filter="hold"]')
        mob.wait_for_timeout(500)
        mob.screenshot(path=os.path.join(SHOTS, "84-holdings-mobile-390-filter.png"), full_page=False)
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 보유 필터 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        mob.close()

        # ── 9) 저장된 필터가 '보유'인 채로 로그아웃 ∧ 다시 열면 로그인 안내 ──
        gate = ctx.new_page()
        gate.goto(base, wait_until="networkidle")
        gate.wait_for_timeout(1500)
        gate.evaluate("""() => {
          const raw = JSON.parse(localStorage.getItem('sajong.v1') || '{}');
          raw.settings = Object.assign({}, raw.settings, { listFilter: 'hold' });
          localStorage.setItem('sajong.v1', JSON.stringify(raw));
        }""")
        gate.reload(wait_until="networkidle")
        gate.wait_for_timeout(2600)
        if gate.evaluate("window.Holdings.state.status") in ("signed_out", "error", "disabled"):
            empty = gate.locator("#listEmpty").inner_text()
            check("로그아웃 + 보유 필터 = 로그인 안내", "로그인" in empty and "자동매매" in empty, empty)
            check("보유 필터 버튼이 선택 상태",
                  "active" in (gate.get_attribute('#filterSeg button[data-filter="hold"]', "class") or ""))
        else:
            check("로그아웃 + 보유 필터 = 로그인 안내", False,
                  "상태=" + gate.evaluate("window.Holdings.state.status"))
        gate.evaluate("""() => {
          const raw = JSON.parse(localStorage.getItem('sajong.v1') || '{}');
          raw.settings = Object.assign({}, raw.settings, { listFilter: 'all' });
          localStorage.setItem('sajong.v1', JSON.stringify(raw));
        }""")
        gate.close()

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
