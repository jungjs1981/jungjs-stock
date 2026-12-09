#!/usr/bin/env python3
"""
코인 보유 종목(💼) 스모크 테스트 — 코인 탭 최상단 고정·보유 배지·💼 보유 필터·상세 보유 카드

실제 Chromium으로 public/ 을 띄우고, 서버(/api/coin-holdings) 응답 대역(테스트 주입)으로
빗썸·업비트 보유 코인을 넣어 확인한다. (실제 계좌·제어 API·구글 로그인은 쓰지 않는다)

준비:
    pip install playwright
    python -m playwright install chromium

실행:
    python tests/coin_holdings_smoke_test.py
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

# 서버(/api/coin-holdings)가 실제로 돌려주는 모양 그대로
COIN_HOLDINGS = [
    {"symbol": "ESP", "market": "KRW-ESP", "ticker": "ESP", "name": "에스프레소", "asset": "coin",
     "currency": "KRW", "exchange": "bithumb", "exchange_label": "빗썸", "qty": "75.18796992",
     "entry_price": "133", "last_price": "133", "return_pct": "0.00", "strategy": "단기",
     "swing_type": "short", "strategy_label": "단기 스윙",
     "entry_time": "2026-12-09T11:48:27+09:00", "bot": "bithumb-trader", "bot_label": "빗썸 스윙"},
    {"symbol": "ESP", "market": "KRW-ESP", "ticker": "ESP", "name": "에스프레소", "asset": "coin",
     "currency": "KRW", "exchange": "upbit", "exchange_label": "업비트", "qty": "75.18796992",
     "entry_price": "133", "last_price": "132", "return_pct": "-0.75", "strategy": "단기",
     "swing_type": "short", "strategy_label": "단기 스윙",
     "entry_time": "2026-12-09T11:48:26+09:00", "bot": "upbit-trader", "bot_label": "업비트 스윙"},
    {"symbol": "BTC", "market": "KRW-BTC", "ticker": "BTC", "name": "비트코인", "asset": "coin",
     "currency": "KRW", "exchange": "bithumb", "exchange_label": "빗썸", "qty": "0.0041",
     "entry_price": "145000000", "last_price": "146800000", "return_pct": "1.24", "strategy": "중기",
     "swing_type": "mid", "strategy_label": "중기 스윙",
     "entry_time": "2026-12-07T09:12:00+09:00", "bot": "bithumb-trader", "bot_label": "빗썸 스윙"},
    # coins.json 선별 목록에 없는 보유 코인 — 카드가 목록 밖으로도 보여야 한다
    # (실제 코인 이름을 쓰면 다음 갱신에 목록에 편입되어 테스트가 흔들리므로 가상 티커를 쓴다)
    {"symbol": "TSTZ", "market": "KRW-TSTZ", "ticker": "TSTZ", "name": "테스트코인", "asset": "coin",
     "currency": "KRW", "exchange": "bithumb", "exchange_label": "빗썸", "qty": "41.04477611",
     "entry_price": "134", "last_price": "135", "return_pct": "0.75", "strategy": "단기",
     "swing_type": "short", "strategy_label": "단기 스윙",
     "entry_time": "2026-12-09T09:40:00+09:00", "bot": "bithumb-trader", "bot_label": "빗썸 스윙"},
]
HELD = ["KRW-BTC", "KRW-ESP", "KRW-TSTZ"]        # 보유 마켓 3곳


def is_expected_noise(text: str) -> bool:
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "data/c/", "data/s/",
             "query1.finance.yahoo.com", "gstatic.com", "firebase", "api.bithumb.com")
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
    return page.evaluate("""() => Array.from(document.querySelectorAll('.coin-card')).map((c) => ({
        market: c.dataset.market,
        held: c.dataset.holding === 'true',
        badge: (c.querySelector('.sc-hold-tag') || {}).textContent || '',
        hold: Array.from(c.querySelectorAll('.sc-hold .hold-line')).map((n) => n.textContent).join(' | '),
        price: (c.querySelector('.sc-price') || {}).textContent || '',
        name: (c.querySelector('.sc-name') || {}).textContent || '',
        outside: !!c.querySelector('.outside-tag'),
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
        check("코인 보유 모듈 로드", page.evaluate("!!(window.CoinHoldings && window.CoinHoldings.init)"))
        check("연동 설정 있음(config)", page.evaluate("window.CoinHoldings.enabled()"))
        status = page.evaluate("window.CoinHoldings.state.status")
        check("비로그인 상태에서는 조용함", status in ("signed_out", "loading", "error", "disabled"), status)
        check("보유 필터 버튼 존재", page.locator('#coinFilterSeg button[data-filter="hold"]').count() == 1)
        check("로그아웃 시 보유 개수 숨김", page.locator("#coinCntHold").is_hidden())
        page.click("#tabCoin")
        page.wait_for_timeout(1500)
        total = page.evaluate("window.Coins.items.length")
        check("보유 없을 때 카드 수 = coins.json", page.locator(".coin-card").count() == total,
              f"{page.locator('.coin-card').count()}/{total}")

        # ── 2) 서버 응답 대역 주입 ─────────────────────────────────
        page.evaluate("(items) => window.CoinHoldings.__test.injectForTest(items)", COIN_HOLDINGS)
        page.wait_for_timeout(500)
        check("주입 후 상태 ready", page.evaluate("window.CoinHoldings.state.status") == "ready")
        check("보유 개수 배지 = 3", page.locator("#coinCntHold").inner_text() == "3",
              page.locator("#coinCntHold").inner_text())
        rows = cards(page)
        held_rows = [c for c in rows if c["held"]]
        check("보유 카드 3장에 data-holding", len(held_rows) == 3,
              json.dumps([c["market"] for c in held_rows], ensure_ascii=False))
        check("보유 배지 '보유' 3개", sum(1 for c in rows if c["badge"].strip() == "보유") == 3)
        check("맨 위 3장이 보유 코인", set(c["market"] for c in rows[:3]) == set(HELD),
              json.dumps([c["market"] for c in rows[:3]], ensure_ascii=False))
        check("4번째부터는 비보유", all(not c["held"] for c in rows[3:]))
        by_market = {c["market"]: c for c in rows}
        esp = by_market.get("KRW-ESP", {})
        check("에스프레소 두 거래소 보유가 한 줄씩", "빗썸" in esp.get("hold", "") and "업비트" in esp.get("hold", ""),
              esp.get("hold", ""))
        check("에스프레소 평단·전략 표시", "평단 133원" in esp.get("hold", "") and "단기" in esp.get("hold", ""),
              esp.get("hold", ""))
        check("목록 밖 보유 코인도 카드로 보임", "KRW-TSTZ" in by_market and by_market["KRW-TSTZ"]["outside"],
              json.dumps(sorted(by_market)[:3], ensure_ascii=False))
        check("목록 밖 보유 코인 가격 = 보유 스냅샷 135원", "135" in by_market.get("KRW-TSTZ", {}).get("price", ""),
              by_market.get("KRW-TSTZ", {}).get("price", ""))
        check("전체 개수에 목록 밖 보유 포함",
              page.locator("#coinCntAll").inner_text() == str(total + 1),
              f"{page.locator('#coinCntAll').inner_text()}/{total + 1}")
        check("안내 문구에 보유 고정 표시", "보유 3종목" in page.locator("#coinListNote").inner_text(),
              page.locator("#coinListNote").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "90-coin-holdings-top-desktop.png"), full_page=False)

        # ── 3) 어떤 정렬에서도 최상단 ──────────────────────────────
        for sort in ("value", "change", "signal"):
            page.click(f'#coinSortSeg button[data-sort="{sort}"]')
            page.wait_for_timeout(350)
            r = cards(page)
            ok = set(c["market"] for c in r[:3]) == set(HELD) and not any(c["held"] for c in r[3:])
            check(f"{sort} 정렬에서도 보유 최상단", ok,
                  json.dumps([c["market"] for c in r[:4]], ensure_ascii=False))

        # ── 4) 💼 보유 필터 ────────────────────────────────────────
        page.click('#coinFilterSeg button[data-filter="hold"]')
        page.wait_for_timeout(400)
        r = cards(page)
        check("보유 필터 = 보유만 3장", len(r) == 3 and all(c["held"] for c in r),
              json.dumps([c["market"] for c in r], ensure_ascii=False))
        check("보유 필터에도 보유 배지", all(c["badge"].strip() == "보유" for c in r))
        page.screenshot(path=os.path.join(SHOTS, "91-coin-holdings-filter-desktop.png"), full_page=False)

        # ── 5) 상세 — 상단 보유 정보 ───────────────────────────────
        page.click('#coinFilterSeg button[data-filter="all"]')
        page.wait_for_timeout(300)
        page.click('.coin-card[data-market="KRW-ESP"]')
        page.wait_for_timeout(900)
        check("보유 코인을 누르면 상세로", page.locator("#coinDetailWrap").is_visible())
        check("상세 상단 보유 카드 보임", page.locator("#coinHoldCard").is_visible())
        hold_txt = page.locator("#coinHoldCard").inner_text()
        check("상세에 빗썸·업비트·평단·단기", all(k in hold_txt for k in ("빗썸", "업비트", "평단", "단기")), hold_txt)
        page.screenshot(path=os.path.join(SHOTS, "92-coin-holdings-detail-desktop.png"), full_page=False)
        page.click("#coinBackBtn")
        page.wait_for_timeout(700)
        check("목록으로 돌아오면 보유 카드 숨김", page.locator("#coinHoldCard").is_hidden())

        # 비보유 코인 상세에는 보유 카드가 없다
        page.click('.coin-card:not([data-holding="true"])')
        page.wait_for_timeout(900)
        check("비보유 코인 상세에는 보유 카드 없음", page.locator("#coinHoldCard").is_hidden())
        page.click("#coinBackBtn")
        page.wait_for_timeout(600)

        # ── 6) 로그아웃으로 되돌리면 원상복구 ─────────────────────
        page.evaluate("window.CoinHoldings.__test.setStatusForTest('signed_out')")
        page.wait_for_timeout(400)
        check("로그아웃 시 보유 배지 사라짐", page.locator(".coin-card .sc-hold-tag").count() == 0)
        check("로그아웃 시 카드 수 = coins.json", page.locator(".coin-card").count() == total,
              f"{page.locator('.coin-card').count()}/{total}")
        check("로그아웃 시 보유 개수 숨김", page.locator("#coinCntHold").is_hidden())
        page.click('#coinFilterSeg button[data-filter="hold"]')
        page.wait_for_timeout(500)
        check("로그아웃 + 보유 필터에서 필터가 바뀌지 않음",
              "active" in (page.get_attribute('#coinFilterSeg button[data-filter="all"]', "class") or ""))

        # ── 6-1) 불러오기 실패(error) 상태 안내 ────────────────
        page.evaluate("(items) => window.CoinHoldings.__test.injectForTest(items)", COIN_HOLDINGS)
        page.wait_for_timeout(300)
        page.click('#coinFilterSeg button[data-filter="hold"]')
        page.wait_for_timeout(400)
        page.evaluate("window.CoinHoldings.__test.setStatusForTest('error', '서버 응답이 늦습니다.')")
        page.wait_for_timeout(400)
        empty = page.locator("#coinListEmpty").inner_text()
        check("실패 상태에서는 원인과 재시도 안내",
              "불러오지 못했습니다" in empty and "서버 응답이 늦습니다" in empty, empty)
        page.click('#coinFilterSeg button[data-filter="hold"]')
        page.wait_for_timeout(400)
        check("실패 상태에서는 로그인 팝업 대신 재시도",
              page.locator("#toast").inner_text().startswith("코인 보유 종목을 다시"),
              page.locator("#toast").inner_text())

        # ── 7) 로그인 실패 토스트 경로 ────────────────────────────
        page.evaluate("window.CoinHoldings.__test.setStatusForTest('signed_out')")
        page.wait_for_timeout(300)
        page.evaluate("""() => { window.CoinHoldings.signIn = async () => ({ ok: false, message: '테스트 로그인 실패' }); }""")
        page.click('#coinFilterSeg button[data-filter="hold"]')
        page.wait_for_timeout(500)
        toast = page.locator("#toast").inner_text()
        check("로그인 실패 시 안내 토스트", "테스트 로그인 실패" in toast, toast)

        # ── 8) 보유가 0종목일 때의 보유 필터 ─────────────────────
        page.evaluate("window.CoinHoldings.__test.injectForTest([])")
        page.wait_for_timeout(300)
        page.click('#coinFilterSeg button[data-filter="hold"]')
        page.wait_for_timeout(400)
        empty = page.locator("#coinListEmpty").inner_text()
        check("보유 0종목이면 보유 필터에 안내", "들고 있는 코인이 없습니다" in empty, empty)

        # ── 9) 모바일 390px ───────────────────────────────────────
        mob = ctx.new_page()
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.goto(base, wait_until="networkidle")
        mob.wait_for_timeout(2200)
        mob.click("#tabCoin")
        mob.wait_for_timeout(1500)
        mob.evaluate("(items) => window.CoinHoldings.__test.injectForTest(items)", COIN_HOLDINGS)
        mob.wait_for_timeout(600)
        check("모바일 보유 개수 배지", mob.locator("#coinCntHold").inner_text() == "3")
        r = cards(mob)
        check("모바일에서도 보유 최상단", set(c["market"] for c in r[:3]) == set(HELD),
              json.dumps([c["market"] for c in r[:4]], ensure_ascii=False))
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        mob.screenshot(path=os.path.join(SHOTS, "93-coin-holdings-mobile-390-top.png"), full_page=False)
        mob.locator("#coinListView").screenshot(path=os.path.join(SHOTS, "94-coin-holdings-mobile-390-list.png"))
        mob.click('#coinFilterSeg button[data-filter="hold"]')
        mob.wait_for_timeout(500)
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 보유 필터 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        mob.screenshot(path=os.path.join(SHOTS, "95-coin-holdings-mobile-390-filter.png"), full_page=False)
        mob.click('#coinFilterSeg button[data-filter="all"]')
        mob.wait_for_timeout(300)
        mob.click('.coin-card[data-market="KRW-ESP"]')
        mob.wait_for_timeout(900)
        check("모바일 상세 상단 보유 카드", mob.locator("#coinHoldCard").is_visible())
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 상세 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        mob.screenshot(path=os.path.join(SHOTS, "96-coin-holdings-mobile-390-detail.png"), full_page=False)
        mob.close()

        # ── 10) 저장된 필터가 '보유'인 채로 로그아웃 ∧ 다시 열면 로그인 안내 ──
        gate = ctx.new_page()
        gate.goto(base, wait_until="networkidle")
        gate.wait_for_timeout(1500)
        gate.evaluate("""() => {
          const raw = JSON.parse(localStorage.getItem('sajong.v1') || '{}');
          raw.settings = Object.assign({}, raw.settings, { tab: 'coin', coinFilter: 'hold', coinView: 'list' });
          localStorage.setItem('sajong.v1', JSON.stringify(raw));
        }""")
        gate.reload(wait_until="networkidle")
        gate.wait_for_timeout(2600)
        for _ in range(3):
            if gate.evaluate("window.CoinHoldings.state.status") not in ("loading", "idle"):
                break
            gate.wait_for_timeout(1500)
        gstatus = gate.evaluate("window.CoinHoldings.state.status")
        gate.wait_for_timeout(700)
        empty = gate.locator("#coinListEmpty").inner_text()
        if gstatus in ("signed_out", "error", "disabled"):
            check("로그아웃 + 보유 필터 = 로그인 안내", "로그인" in empty and "자동매매" in empty, empty)
        elif gstatus in ("loading", "idle"):
            # 인증 확인이 아직 끝나지 않은 상태 — 조용히 기다린다는 안내가 맞다
            check("로그아웃 + 보유 필터 = 불러오는 중 안내", "불러오는 중" in empty, empty)
        else:
            check("로그아웃 + 보유 필터 = 로그인 안내", False, "상태=" + gstatus)
        check("보유 필터 버튼이 선택 상태",
              "active" in (gate.get_attribute('#coinFilterSeg button[data-filter="hold"]', "class") or ""))
        gate.evaluate("""() => {
          const raw = JSON.parse(localStorage.getItem('sajong.v1') || '{}');
          raw.settings = Object.assign({}, raw.settings, { tab: 'stock', coinFilter: 'all' });
          localStorage.setItem('sajong.v1', JSON.stringify(raw));
        }""")
        gate.close()

        check("콘솔 오류 없음", not errors, json.dumps(errors[:5], ensure_ascii=False))
        browser.close()

    passed = sum(1 for _n, ok, _d in checks if ok)
    total_checks = len(checks)
    print(f"\n{passed}/{total_checks} 통과")
    if passed != total_checks:
        for name, ok, detail in checks:
            if not ok:
                print(f"  ✗ {name} {detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
