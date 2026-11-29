#!/usr/bin/env python3
"""
UI 스모크 테스트 (개발용, 선택 사항)

실제 Chromium으로 public/ 을 띄워 주요 기능을 확인하고 스크린샷을 남깁니다.

준비:
    pip install playwright
    python -m playwright install chromium

실행:
    python tests/ui_smoke_test.py
결과 스크린샷: tests/screenshots/
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import sys
import threading
import time

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
PORT = 8151

QUANTUM_SYMBOLS = [
    "IONQ", "RGTI", "QBTS", "QUBT", "ARQQ", "QTUM", "IBM",
    "046970.KQ", "115500.KQ", "356680.KQ", "056360.KQ", "203650.KQ", "158430.KQ", "123010.KQ", "062970.KQ",
]
DEFAULT_WATCHLIST = ["005930.KS", "000660.KS", "AAPL", "NVDA", "TSLA"] + QUANTUM_SYMBOLS
checks: list[tuple[str, bool, str]] = []


def is_expected_noise(text: str) -> bool:
    """테스트 중 의도적으로 발생시키는 네트워크 오류(없는 종목 404, CORS 차단)는 제외."""
    noise = ("Failed to load resource", "CORS policy", "net::ERR", "data/s/", "query1.finance.yahoo.com")
    return any(n in text for n in noise)


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and not is_expected_noise(m.text) else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # 1) 첫 화면
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(2500)
        check("페이지 로드", "주식" in page.title() and "코인" in page.title(), page.title())
        check("관심종목 20종목 기본 표시", page.locator(".watch-item").count() == 20, str(page.locator(".watch-item").count()))
        symbols_now = page.evaluate("window.Store.watchlist.map((w) => w.symbol)")
        missing_defaults = [s for s in DEFAULT_WATCHLIST if s not in symbols_now]
        check("기본 5 + 양자 15종목 모두 포함", not missing_defaults, ",".join(missing_defaults))
        check("관심종목 개수 배지 20", page.locator("#watchCount").inner_text() == "20", page.locator("#watchCount").inner_text())
        check("종목명 표시", page.locator("#stockName").inner_text() == "삼성전자", page.locator("#stockName").inner_text())
        check("현재가 표시", "원" in page.locator("#stockPrice").inner_text(), page.locator("#stockPrice").inner_text())
        check("지표 카드 8개", page.locator(".metric").count() == 8, str(page.locator(".metric").count()))
        check("차트 3패널 렌더", page.locator("#priceChart canvas").count() > 0 and page.locator("#volumeChart canvas").count() > 0 and page.locator("#rsiChart canvas").count() > 0)
        check("RSI 값 표시", page.locator("#rsiValue").inner_text() != "—", page.locator("#rsiValue").inner_text())
        check("데이터 칩 표시", "데이터" in page.locator("#dataChipText").inner_text(), page.locator("#dataChipText").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "01-desktop-dark.png"), full_page=True)

        # 2) 차트 패널 정렬 (세 차트의 보이는 시간 범위가 같아야 함)
        dbg = page.evaluate("window.Charts._debug()")
        ranges = [dbg[k]["range"] for k in ("price", "volume", "rsi")]
        same = all(r == ranges[0] for r in ranges) and ranges[0] is not None
        check("차트 3패널 시간축 동기화", same, json.dumps(ranges, ensure_ascii=False))
        check("가격축 폭 동일", len({dbg[k]["axis"] for k in ("price", "volume", "rsi")}) == 1,
              str([dbg[k]["axis"] for k in ("price", "volume", "rsi")]))

        # 3) 기간/봉/이동평균 토글
        page.click('#intervalSeg button[data-interval="w"]')
        page.click('#rangeSeg button[data-range="2y"]')
        page.wait_for_timeout(900)
        check("주봉 전환", "주" in page.locator("#volumeNote").inner_text(), page.locator("#volumeNote").inner_text())
        page.locator("#stockLayout .chart-card").screenshot(path=os.path.join(SHOTS, "02-weekly-2y.png"))
        page.click('#maSeg button[data-ma="5"]')
        page.wait_for_timeout(400)
        check("MA5 토글 해제", page.get_attribute('#maSeg button[data-ma="5"]', "aria-pressed") == "false")
        page.click('#maSeg button[data-ma="5"]')
        page.click('#intervalSeg button[data-interval="d"]')
        page.click('#rangeSeg button[data-range="1y"]')
        page.wait_for_timeout(700)

        # 3-1) 매수·매도 신호: 배지 · 미니 점 · 차트 마커 · 토글 · 계산 로직
        badge_level = page.locator("#signalBadge .sb-level").inner_text()
        badge_reason = page.locator("#signalBadge .sb-reason").inner_text()
        check("신호 배지 표시", page.locator("#signalBadge").is_visible() and badge_level in ("매수 우위", "중립", "매도 주의"), badge_level)
        check("신호 배지 근거 한 줄", "RSI" in badge_reason and "·" in badge_reason, badge_reason)
        check("관심종목 신호 점", page.locator(".watch-item .w-sig").count() == page.locator(".watch-item").count(),
              f"{page.locator('.watch-item .w-sig').count()}/{page.locator('.watch-item').count()}")
        dots_ok = page.evaluate("""() => {
          return Array.from(document.querySelectorAll('.watch-item')).every((li) => {
            const st = window.Data.get(li.dataset.symbol);
            const dot = li.querySelector('.w-sig');
            if (!st || !st.candles || !st.candles.length) return !dot;
            return !!dot && dot.classList.contains(window.U.signalState(st.candles).level);
          });
        }""")
        check("관심종목 신호 점이 상태와 일치", dots_ok)
        colors = page.evaluate("""() => {
          const box = document.querySelector('#signalBadge');
          const lvl = box.classList.contains('is-buy') ? 'buy' : box.classList.contains('is-sell') ? 'sell' : 'neutral';
          const want = { buy: 'rgb(240, 68, 82)', sell: 'rgb(49, 130, 246)' }[lvl];
          return { level: lvl, color: getComputedStyle(box.querySelector('.sb-level')).color, want: want || null };
        }""")
        check("신호 배지 색상(매수=빨강/매도=파랑)", colors["want"] is None or colors["color"] == colors["want"], json.dumps(colors, ensure_ascii=False))
        sig_on = page.evaluate("window.Charts._debug().signals")
        check("차트 신호 마커 표시", bool(sig_on) and sig_on["total"] > 0, json.dumps(sig_on, ensure_ascii=False))
        check("신호 토글 기본 ON", page.get_attribute("#signalToggle", "aria-pressed") == "true")
        page.locator("#stockLayout .chart-card").screenshot(path=os.path.join(SHOTS, "05-signals.png"))
        page.locator("#stockLayout .stock-head").screenshot(path=os.path.join(SHOTS, "06-signal-badge.png"))

        page.click("#signalToggle")
        page.wait_for_timeout(500)
        sig_off = page.evaluate("window.Charts._debug().signals")
        check("신호 토글 OFF 시 마커 숨김", bool(sig_off) and sig_off["total"] == 0 and sig_off["computed"] > 0, json.dumps(sig_off, ensure_ascii=False))
        check("신호 토글 OFF 상태 표시", page.get_attribute("#signalToggle", "aria-pressed") == "false")
        page.click("#signalToggle")
        page.wait_for_timeout(500)
        sig_back = page.evaluate("window.Charts._debug().signals")
        check("신호 토글 ON 복원", bool(sig_back) and sig_back["total"] == sig_on["total"], json.dumps(sig_back, ensure_ascii=False))

        logic = page.evaluate("""() => {
          const U = window.U;
          const mk = (closes) => closes.map((c, i) => {
            const d = new Date(Date.UTC(2024, 0, 1 + i));
            return { t: d.toISOString().slice(0, 10), o: c, h: c + 1, l: c - 1, c: c, v: 1000 };
          });
          const downThenUp = [];
          for (let i = 0; i < 40; i++) downThenUp.push(100 - i);
          for (let i = 1; i <= 40; i++) downThenUp.push(60 + i * 1.5);
          const upThenDown = [];
          for (let i = 0; i < 40; i++) upThenDown.push(100 + i);
          for (let i = 1; i <= 40; i++) upThenDown.push(140 - i * 1.5);
          const up = U.computeSignals(mk(downThenUp));
          const down = U.computeSignals(mk(upThenDown));
          const spyBars = window.Data.get('005930.KS').candles;
          const spy = U.computeSignals(spyBars);
          const gapOk = ['buy', 'sell'].every((type) => {
            const idx = spy.events.filter((e) => e.type === type).map((e) => e.index);
            return idx.every((v, i) => i === 0 || v - idx[i - 1] >= 5);
          });
          const reasonsOk = spy.events.every((e) => e.reasons.length > 0 && e.reasons.every((r) => /골든크로스|데드크로스|RSI/.test(r)));
          const colorsOk = spy.markers.every((m) => m.color === (m.shape === 'arrowUp' ? '#f04452' : '#3182f6') && (m.shape === 'arrowUp' ? m.position === 'belowBar' : m.position === 'aboveBar'));
          const st = U.signalState(spyBars);
          const scoreOk = st.level === (st.score >= 2 ? 'buy' : st.score <= -2 ? 'sell' : 'neutral');
          return {
            buyDetected: up.counts.buy > 0,
            sellDetected: down.counts.sell > 0,
            upReasons: up.events.map((e) => e.reasons.join('/')),
            downReasons: down.events.map((e) => e.reasons.join('/')),
            gapOk, reasonsOk, colorsOk, scoreOk,
            state: { level: st.level, reason: st.reason, score: st.score },
            markerText: Array.from(new Set(spy.markers.map((m) => m.text))).sort(),
            counts: spy.counts,
          };
        }""")
        check("신호 로직: 매수(골든크로스·RSI 반등) 감지", logic["buyDetected"], json.dumps(logic["upReasons"], ensure_ascii=False))
        check("신호 로직: 매도(데드크로스·RSI 이탈) 감지", logic["sellDetected"], json.dumps(logic["downReasons"], ensure_ascii=False))
        check("신호 중복 억제(5봉)", logic["gapOk"])
        check("신호 근거·색상(매수 빨강/매도 파랑)", logic["reasonsOk"] and logic["colorsOk"], json.dumps(logic, ensure_ascii=False))
        check("신호 점수와 배지 일치", logic["scoreOk"], json.dumps(logic["state"], ensure_ascii=False))
        check("신호 마커 텍스트", logic["markerText"] == ["매도", "매수"], str(logic["markerText"]))
        check("신호 안내 문구(투자 권유 아님)", "투자 권유가 아닙니다" in page.locator("body").inner_text())

        # 주봉에서도 신호가 주 단위로 계산되는지
        page.click('#intervalSeg button[data-interval="w"]')
        page.wait_for_timeout(700)
        sig_w = page.evaluate("window.Charts._debug().signals")
        check("주봉 신호 계산", bool(sig_w) and sig_w["unit"] == "w" and sig_w["total"] > 0, json.dumps(sig_w, ensure_ascii=False))
        badge_w = page.locator("#signalBadge .sb-reason").inner_text()
        check("주봉에서 배지도 주 단위", "주" in badge_w, badge_w)
        page.click('#intervalSeg button[data-interval="d"]')
        page.wait_for_timeout(600)

        # 4) 테마
        page.click("#themeBtn")
        page.wait_for_timeout(600)
        check("라이트 테마 전환", page.evaluate("document.documentElement.dataset.theme") == "light")
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=os.path.join(SHOTS, "03-desktop-light.png"), full_page=True)
        page.click("#themeBtn")
        page.wait_for_timeout(400)

        # 4-1) 한글 키워드·별칭 검색
        page.click("#searchInput")
        page.fill("#searchInput", "양자")
        page.wait_for_timeout(600)
        kw_symbols = page.evaluate("Array.from(document.querySelectorAll('.search-item')).map((b) => b.dataset.symbol)")
        check("‘양자’ 키워드 검색: 양자 15종목 노출",
              all(s in kw_symbols for s in QUANTUM_SYMBOLS),
              json.dumps(kw_symbols, ensure_ascii=False))
        check("‘양자’ 검색 결과 15건 이상", len(kw_symbols) >= 15, str(len(kw_symbols)))
        check("‘양자’ 검색 그룹 안내", "관련 종목" in page.locator("#searchResults .group-title").inner_text(),
              page.locator("#searchResults .group-title").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "07-search-quantum.png"))

        alias_cases = [("아이온큐", "IONQ"), ("리게티", "RGTI"), ("디웨이브", "QBTS"),
                       ("퀀텀컴퓨팅", "QUBT"), ("아르킷", "ARQQ"), ("디파이언스", "QTUM"),
                       ("양자ETF", "QTUM"), ("아이비엠", "IBM")]
        for word, want in alias_cases:
            page.fill("#searchInput", word)
            page.wait_for_timeout(350)
            got = page.evaluate("Array.from(document.querySelectorAll('.search-item')).map((b) => b.dataset.symbol)")
            check(f"한글 별칭 검색 ‘{word}’ → {want}", got[:1] == [want], json.dumps(got, ensure_ascii=False))
        page.screenshot(path=os.path.join(SHOTS, "08-search-alias.png"))
        page.fill("#searchInput", "")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)

        # 5) 검색으로 종목 추가 (사전 번들에 없는 종목)
        page.click("#searchInput")
        page.fill("#searchInput", "카카오")
        page.wait_for_timeout(500)
        results = page.locator(".search-item").count()
        check("검색 결과 표시", results > 0, str(results))
        page.locator(".search-item").first.click()
        page.wait_for_timeout(2000)
        check("추가한 종목 표시", page.locator("#stockName").inner_text() == "카카오", page.locator("#stockName").inner_text())
        check("추가한 종목 차트 렌더", page.locator("#priceChart canvas").count() > 0)
        check("관심종목 21개", page.locator(".watch-item").count() == 21, str(page.locator(".watch-item").count()))

        # 6) 없는 종목 → 안내 상태
        page.click("#searchInput")
        page.fill("#searchInput", "ZZZZ")
        page.wait_for_timeout(300)
        page.keyboard.press("Enter")
        page.wait_for_timeout(8000)
        missing_txt = page.locator("#emptyState h2").inner_text() if page.locator("#emptyState").is_visible() else ""
        check("미지원 종목 안내", "데이터가 없습니다" in missing_txt or "ZZZZ" in missing_txt, missing_txt)

        # 정리: ZZZZ 삭제 후 카카오 선택
        page.locator('.watch-item[data-symbol="ZZZZ"] .w-del').click(force=True)
        page.wait_for_timeout(600)
        page.locator('.watch-item[data-symbol="035720.KS"]').click()
        page.wait_for_timeout(1200)

        # 7) 메모 저장 + 새로고침 후 유지
        memo_text = "스모크 테스트 메모 — 3분기 실적 확인 후 분할 매수 검토"
        page.fill("#memo", memo_text)
        page.wait_for_timeout(1200)
        check("메모 자동 저장 표시", "저장됨" in page.locator("#memoStatus").inner_text(), page.locator("#memoStatus").inner_text())
        page.reload(wait_until="load")
        page.wait_for_timeout(2500)
        check("새로고침 후 종목 유지", page.locator("#stockName").inner_text() == "카카오", page.locator("#stockName").inner_text())
        check("새로고침 후 메모 유지", page.input_value("#memo") == memo_text)

        # 8) 삭제 + 실행 취소
        before = page.locator(".watch-item").count()
        page.locator('.watch-item[data-symbol="TSLA"] .w-del').click(force=True)
        page.wait_for_timeout(500)
        after = page.locator(".watch-item").count()
        check("관심종목 삭제", after == before - 1, f"{before}→{after}")
        page.locator("#toast .undo").click()
        page.wait_for_timeout(500)
        check("삭제 실행 취소", page.locator(".watch-item").count() == before)

        # 9) 백업 내보내기
        with page.expect_download() as dl:
            page.click("#exportBtn")
        download = dl.value
        path = os.path.join(SHOTS, "backup.json")
        download.save_as(path)
        data = json.load(open(path, encoding="utf-8"))
        check("백업 파일 생성", data.get("app") == "stock-dashboard" and len(data.get("watchlist", [])) >= 20,
              str(len(data.get("watchlist", []))))

        # 10) 모바일 레이아웃
        mob = ctx.new_page()
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.goto(base, wait_until="networkidle")
        mob.wait_for_timeout(2200)
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        check("모바일 관심종목 가로 배치", mob.evaluate("getComputedStyle(document.querySelector('.watchlist')).flexDirection") == "row")
        mob.screenshot(path=os.path.join(SHOTS, "04-mobile.png"), full_page=True)

        check("콘솔 오류 없음", len(errors) == 0, "; ".join(errors[:3]))

        # 11) 기존 localStorage(5종목) → 양자 15종목 1회 병합
        legacy = browser.new_context(viewport={"width": 1280, "height": 900})
        lp = legacy.new_page()
        lp.add_init_script("""() => {
          if (!localStorage.getItem('test.legacySeeded')) {
            localStorage.setItem('test.legacySeeded', '1');
            localStorage.setItem('sajong.v1', JSON.stringify({
              version: 1,
              watchlist: ['005930.KS', '000660.KS', 'AAPL', 'NVDA', 'TSLA'].map((s) => ({ symbol: s, addedAt: null })),
              memos: {}, settings: { selected: '005930.KS' },
            }));
          }
        }""")
        lp.goto(base, wait_until="networkidle")
        lp.wait_for_timeout(2500)
        merged_syms = lp.evaluate("window.Store.watchlist.map((w) => w.symbol)")
        check("기존 5종목 + 양자 15종목 병합(20종목)", len(merged_syms) == 20, json.dumps(merged_syms, ensure_ascii=False))
        check("병합 시 기존 순서 유지", merged_syms[:5] == ["005930.KS", "000660.KS", "AAPL", "NVDA", "TSLA"],
              json.dumps(merged_syms[:6], ensure_ascii=False))
        check("병합 플래그 저장", lp.evaluate("localStorage.getItem('jungjs_quantum_v1_merged')") == "1")

        lp.locator('.watch-item[data-symbol="QBTS"] .w-del').click(force=True)
        lp.wait_for_timeout(800)
        lp.reload(wait_until="networkidle")
        lp.wait_for_timeout(2500)
        after_reload = lp.evaluate("window.Store.watchlist.map((w) => w.symbol)")
        check("삭제한 양자 종목이 다시 붙지 않음", "QBTS" not in after_reload and len(after_reload) == 19,
              json.dumps(after_reload, ensure_ascii=False))
        legacy.close()

        browser.close()

    httpd.shutdown()

    passed = sum(1 for _, ok, _ in checks if ok)
    print(f"\n결과: {passed}/{len(checks)} 통과")
    failed = [c for c in checks if not c[1]]
    if failed:
        print("실패 항목:")
        for name, _, detail in failed:
            print(f"  - {name} ({detail})")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
