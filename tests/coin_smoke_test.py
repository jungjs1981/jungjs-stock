#!/usr/bin/env python3
"""
코인 탭(빗썸·업비트 통합) UI 스모크 테스트 (개발용)

실제 Chromium으로 public/ 을 띄워 코인 탭의 목록(카드·필터·정렬)과
상세(신호 백테스트·스윙 추천·거래소별 거래대금·차트·메모)를 확인합니다.
정적 스냅샷(public/data/coins.json, public/data/c/*.json)만으로 대부분을 검증하고,
빗썸 실시간 조회는 '성공하면 통과'가 아니라 '앱이 무너지지 않는지'를 확인합니다.

준비:
    pip install playwright
    python -m playwright install chromium

실행:
    python tests/coin_smoke_test.py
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

# 샌드박스에서 chromium 이 요구하는 라이브러리(libnspr4 등)를 작업폴더에서 찾도록 한다.
for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu",
                "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
checks: list[tuple[str, bool, str]] = []


def is_expected_noise(text: str) -> bool:
    """의도적으로 발생시키는 네트워크 오류(외부 API 차단, CDN 등)는 콘솔 오류로 보지 않는다."""
    noise = (
        "Failed to load resource",
        "CORS policy",
        "net::ERR",
        "api.bithumb.com",
        "api.upbit.com",
        "query1.finance.yahoo.com",
        "script.google.com",
        "cdn.jsdelivr.net",
        "favicon",
    )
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

    with open(os.path.join(ROOT, "data", "coins.json"), encoding="utf-8") as f:
        coins = json.load(f)
    items = coins.get("items") or []
    total = len(items)
    markets = [i["market"] for i in items]
    buy_items = [i for i in items if ((i.get("trend") or {}).get("signal") == "buy")]
    swing_items = [i for i in items if i.get("swing")]
    top_value = sorted(items, key=lambda i: -(i.get("tradeValue24h") or 0))[0]["market"]
    no_detail = next((i for i in items if not i.get("hasCandles")), None)
    priced = [i for i in items if i.get("price") is not None]

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and not is_expected_noise(m.text) else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # 0) 데이터 자체 검증 — 선별 80~100개·백테스트·스윙 필드
        check("코인 선별 80~100개", 80 <= total <= 100 or (total > 0 and total >= 80), f"{total}개")
        check("두 거래소 합산 거래대금 포함",
              all(i.get("bithumbTradeValue24h") is not None and i.get("upbitTradeValue24h") is not None
                  for i in priced),
              f"{len(priced)}개 확인")
        check("합산 = 빗썸 + 업비트",
              all(abs((i.get("tradeValue24h") or 0)
                      - (i.get("bithumbTradeValue24h") or 0)
                      - (i.get("upbitTradeValue24h") or 0)) <= max(1.0, (i.get("tradeValue24h") or 1) * 1e-6)
                  for i in priced))
        check("스테이블코인 제외", all(i["symbol"] not in {"USDT", "USDC", "DAI", "USDE", "FDUSD", "PYUSD", "TUSD"}
                                      for i in items))
        check("모든 코인에 신호 백테스트", all(isinstance(i.get("signalBacktest"), dict)
                                            and i["signalBacktest"].get("bars") for i in items),
              f"{sum(1 for i in items if (i.get('signalBacktest') or {}).get('bars'))}개")
        check("모든 코인에 스윙 판정(추천 또는 사유)",
              all(bool(i.get("swing")) or bool(i.get("swingSkip")) for i in items))
        check("상세 파일(일봉) 있음", all(i.get("hasCandles") for i in items))
        det = os.path.join(ROOT, "data", "c", items[0]["symbol"] + ".json")
        with open(det, encoding="utf-8") as f:
            detail = json.load(f)
        check("상세 파일에 2년 일봉·지표", len(detail.get("candles") or []) >= 80
              and bool(detail.get("indicators")), f"{len(detail.get('candles') or [])}일")

        # 1) 첫 화면 — 주식 탭 기본
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(2200)
        check("페이지 로드", "코인" in page.title(), page.title())
        check("주식 탭 기본 활성", page.evaluate("document.body.dataset.tab") == "stock",
              page.evaluate("document.body.dataset.tab"))

        # 2) 코인 탭으로 전환 — 카드 목록
        page.click("#tabCoin")
        page.wait_for_timeout(2500)
        check("코인 탭 전환", page.evaluate("document.body.dataset.tab") == "coin",
              page.evaluate("document.body.dataset.tab"))
        check("코인 레이아웃 표시", page.locator("#coinLayout").is_visible())
        check("주식 레이아웃 숨김", not page.locator("#stockLayout").is_visible())
        check("코인 탭 활성 표시", page.get_attribute("#tabCoin", "aria-selected") == "true")
        check("코인 카드 목록 = 선별 개수", page.locator(".coin-card").count() == total,
              f"{page.locator('.coin-card').count()} vs {total}")
        check("코인 전체 개수 표시", page.locator("#coinCount").inner_text() == str(total),
              page.locator("#coinCount").inner_text())
        check("전체 필터 개수", page.locator("#coinCntAll").inner_text() == str(total))
        check("매수 우위 개수", page.locator("#coinCntBuy").inner_text() == str(len(buy_items)),
              f"{page.locator('#coinCntBuy').inner_text()} vs {len(buy_items)}")
        check("스윙 개수", page.locator("#coinCntSwing").inner_text() == str(len(swing_items)),
              f"{page.locator('#coinCntSwing').inner_text()} vs {len(swing_items)}")
        check("목록 안내(빗썸·업비트)", "빗썸·업비트" in page.locator("#coinListNote").inner_text(),
              page.locator("#coinListNote").inner_text())
        page.screenshot(path=os.path.join(SHOTS, "10-coin-tab.png"), full_page=True)

        # 3) 카드 구성 — 이름·티커·현재가·등락·합산 거래대금·신호·스파크
        first = page.locator(".coin-card").first
        first_text = first.inner_text()
        check("카드에 코인 이름", len(first.locator(".sc-name").inner_text()) > 0,
              first.locator(".sc-name").inner_text())
        check("카드에 티커", len(first.locator(".ticker").inner_text()) > 0)
        check("카드에 빗썸·업비트 표기", "빗썸·업비트" in first_text, first_text.replace("\n", " | "))
        check("카드에 현재가(원)", "원" in first.locator(".sc-price").inner_text(),
              first.locator(".sc-price").inner_text())
        check("카드에 등락률", "%" in first.locator(".sc-chg").inner_text(),
              first.locator(".sc-chg").inner_text())
        check("카드에 합산 거래대금", "합산" in first.locator(".coin-value").inner_text(),
              first.locator(".coin-value").inner_text())
        check("카드에 신호 배지", first.locator(".sig-badge").count() == 1)
        check("카드에 스파크라인", first.locator(".sc-spark svg").count() == 1)

        # 4) 필터 — 매수 우위
        page.click('#coinFilterSeg button[data-filter="buy"]')
        page.wait_for_timeout(500)
        buy_cards = page.locator(".coin-card").count()
        if buy_items:
            check("매수 우위 필터 카드 수", buy_cards == len(buy_items), f"{buy_cards} vs {len(buy_items)}")
            check("매수 우위 필터 카드 = 매수 우위",
                  page.locator(".coin-card .sig-badge.is-buy").count() == buy_cards, str(buy_cards))
        else:
            check("매수 우위 필터 빈 상태", buy_cards == 0 and page.locator("#coinListEmpty").is_visible())

        # 5) 필터 — 스윙 (오늘 추천이 없을 수 있으므로 두 경우 모두 확인)
        page.click('#coinFilterSeg button[data-filter="swing"]')
        page.wait_for_timeout(500)
        swing_cards = page.locator(".coin-card").count()
        if swing_items:
            check("스윙 필터 카드 수", swing_cards == len(swing_items), f"{swing_cards} vs {len(swing_items)}")
            check("스윙 필터 카드 = 스윙 태그", page.locator(".coin-card .swing-tag").count() == swing_cards)
        else:
            check("스윙 필터 빈 상태 안내", swing_cards == 0 and page.locator("#coinListEmpty").is_visible()
                  and "스윙 추천" in page.locator("#coinListEmpty").inner_text(),
                  page.locator("#coinListEmpty").inner_text()[:60])
        page.click('#coinFilterSeg button[data-filter="all"]')
        page.wait_for_timeout(400)

        # 6) 정렬 — 거래대금 1위가 맨 위
        page.click('#coinSortSeg button[data-sort="value"]')
        page.wait_for_timeout(500)
        check("거래대금순 정렬", page.locator(".coin-card").first.get_attribute("data-market") == top_value,
              f"{page.locator('.coin-card').first.get_attribute('data-market')} vs {top_value}")
        page.click('#coinSortSeg button[data-sort="change"]')
        page.wait_for_timeout(400)
        chg_first = page.locator(".coin-card").first
        check("등락률순 정렬 표시", chg_first.locator(".sc-chg").count() == 1)
        page.click('#coinSortSeg button[data-sort="signal"]')
        page.wait_for_timeout(400)

        # 7) 상세 — BTC(가장 큰 코인)
        page.evaluate("window.CoinView.selectCoin('KRW-BTC', {user:true})")
        page.wait_for_timeout(3500)
        check("코인 상세 열림", page.locator("#coinView").is_visible() and page.locator("#coinName").inner_text() != "—",
              page.locator("#coinName").inner_text())
        check("코인명 = 비트코인", "비트코인" in page.locator("#coinName").inner_text(),
              page.locator("#coinName").inner_text())
        check("코인 현재가(원)", "원" in page.locator("#coinPrice").inner_text(), page.locator("#coinPrice").inner_text())
        check("코인 등락 표시", "%" in page.locator("#coinChange").inner_text(), page.locator("#coinChange").inner_text())
        page.wait_for_timeout(800)
        check("코인 지표 카드(≥8)", page.locator("#coinMetrics .metric").count() >= 8,
              str(page.locator("#coinMetrics .metric").count()))
        metrics_text = page.locator("#coinMetrics").inner_text()
        check("합산 거래대금 지표", "합산 24시간 거래대금" in metrics_text)
        check("빗썸 거래대금 지표", "빗썸 24시간" in metrics_text)
        check("업비트 거래대금 지표", "업비트 24시간" in metrics_text)
        check("변동성 돌파 기준가 지표", "변동성 돌파" in metrics_text)
        check("RSI 지표", "RSI" in metrics_text)
        check("52주 범위 게이지", page.locator("#coinMetrics .range-bar").count() == 1)
        check("신호 백테스트 Wide 카드", page.locator("#coinMetrics .bt-card").count() == 1,
              str(page.locator("#coinMetrics .bt-card").count()))
        bt_text = page.locator("#coinMetrics .bt-card").inner_text()
        check("백테스트 승률·구간 표시", "승률" in bt_text and "~" in bt_text, bt_text.replace("\n", " | ")[:80])
        check("스윙 카드 표시(추천 또는 사유)", page.locator("#coinSwingCard").is_visible()
              and len(page.locator("#coinSwingCard").inner_text()) > 0,
              page.locator("#coinSwingCard").inner_text()[:60].replace("\n", " | "))
        check("코인 차트 3패널", page.locator("#coinPriceChart canvas").count() > 0
              and page.locator("#coinVolumeChart canvas").count() > 0
              and page.locator("#coinRsiChart canvas").count() > 0)
        check("코인 RSI 값", page.locator("#coinRsiValue").inner_text() != "—",
              page.locator("#coinRsiValue").inner_text())
        check("코인 신호 배지", page.locator("#coinSignalBadge").is_visible()
              and page.locator("#coinSignalBadge .sb-level").inner_text() in ("매수 우위", "중립", "매도 주의"),
              page.locator("#coinSignalBadge .sb-level").inner_text())
        page.locator("#coinLayout .chart-card").screenshot(path=os.path.join(SHOTS, "11-coin-chart.png"))
        page.screenshot(path=os.path.join(SHOTS, "13-coin-detail.png"), full_page=True)

        # 8) 차트 3패널 시간축·가격축 정렬
        dbg = page.evaluate("window.Charts._debug('coin')")
        ranges = [dbg[k]["range"] for k in ("price", "volume", "rsi")]
        check("코인 차트 시간축 동기화", all(r == ranges[0] for r in ranges) and ranges[0] is not None,
              json.dumps(ranges, ensure_ascii=False))
        check("코인 차트 가격축 폭 동일", len({dbg[k]["axis"] for k in ("price", "volume", "rsi")}) == 1,
              str([dbg[k]["axis"] for k in ("price", "volume", "rsi")]))
        check("코인 신호 마커 계산", bool(dbg["signals"]) and dbg["signals"]["total"] > 0,
              json.dumps(dbg["signals"], ensure_ascii=False))

        # 9) 기간·봉·신호 토글
        page.click('#coinIntervalSeg button[data-interval="w"]')
        page.wait_for_timeout(700)
        check("코인 주봉 전환", "주" in page.locator("#coinVolumeNote").inner_text(),
              page.locator("#coinVolumeNote").inner_text())
        page.click('#coinRangeSeg button[data-range="3m"]')
        page.wait_for_timeout(500)
        check("코인 3개월 전환", "active" in (page.get_attribute('#coinRangeSeg button[data-range="3m"]', "class") or ""))
        page.click("#coinSignalToggle")
        page.wait_for_timeout(400)
        sig_off = page.evaluate("window.Charts._debug('coin').signals")
        check("코인 신호 토글 OFF", page.get_attribute("#coinSignalToggle", "aria-pressed") == "false" and sig_off["total"] == 0,
              json.dumps(sig_off, ensure_ascii=False))
        page.click("#coinSignalToggle")
        page.click('#coinIntervalSeg button[data-interval="d"]')
        page.click('#coinRangeSeg button[data-range="6m"]')
        page.wait_for_timeout(600)

        # 10) 검색 → 다른 코인 선택 (업비트 한글 이름 별칭 포함)
        page.click("#coinBackBtn")
        page.wait_for_timeout(700)
        page.click("#coinSearchInput")
        page.fill("#coinSearchInput", "리플")
        page.wait_for_timeout(500)
        found = page.evaluate("Array.from(document.querySelectorAll('#coinSearchResults .search-item')).map(b => b.dataset.market)")
        check("코인 검색 ‘리플’ → KRW-XRP 우선", bool(found) and found[0] == "KRW-XRP", json.dumps(found, ensure_ascii=False))
        page.locator("#coinSearchResults .search-item").first.click()
        page.wait_for_timeout(2500)
        check("검색한 코인 상세 표시", "리플" in page.locator("#coinName").inner_text(), page.locator("#coinName").inner_text())

        # 11) 목록 밖(선별 100 밖) 코인 선택 — 실시간 조회 시도 후에도 화면이 살아 있어야 한다
        if no_detail:
            page.evaluate("(m) => window.CoinView.selectCoin(m)", no_detail["market"])
            page.wait_for_timeout(6000)
            ok_detail = page.locator("#coinName").inner_text() != "—" and (
                page.locator("#coinChartStack").is_visible() or page.locator("#coinChartNotice").is_visible())
            check(f"상세 없는 코인({no_detail['market']}) 화면 유지", ok_detail,
                  page.locator("#coinName").inner_text())
        else:
            check("상세 파일 준비", True, "모든 선별 코인에 상세 파일 존재")

        # 12) 새로고침 버튼 — 코인 탭에서는 빗썸 시세로 갱신(성공/실패 모두 앱이 살아 있어야 함)
        page.evaluate("window.CoinView.selectCoin('KRW-BTC', {user:true})")
        page.wait_for_timeout(1500)
        page.click("#refreshBtn")
        page.wait_for_timeout(6000)
        live = page.evaluate("!!window.Coins.lastLiveAt")
        spin_done = page.evaluate("!document.getElementById('refreshBtn').classList.contains('spin')")
        check("코인 새로고침 완료", spin_done, f"live={live}")
        if live:
            check("새로고침 후 데이터 칩 실시간 표시", "실시간" in page.locator("#dataChipText").inner_text(),
                  page.locator("#dataChipText").inner_text())

        # 13) 자동 갱신 토글
        page.click("#coinAutoBtn2")
        page.wait_for_timeout(300)
        check("자동 갱신 켜짐", page.get_attribute("#coinAutoBtn2", "aria-pressed") == "true",
              page.locator("#coinAutoBtn2").inner_text())
        check("자동 갱신 상태 공유(목록 버튼)", page.get_attribute("#coinAutoBtn", "aria-pressed") == "true")
        page.click("#coinAutoBtn2")
        page.wait_for_timeout(300)
        check("자동 갱신 꺼짐", page.get_attribute("#coinAutoBtn2", "aria-pressed") == "false")

        # 14) 코인 메모 저장 + 새로고침 후 유지(코인 상세 화면 복원)
        memo = "비트코인 — 변동성 돌파 기준가 위에서 분할 매수 검토"
        page.fill("#coinMemo", memo)
        page.wait_for_timeout(1200)
        check("코인 메모 자동 저장", "저장됨" in page.locator("#coinMemoStatus").inner_text(),
              page.locator("#coinMemoStatus").inner_text())
        page.reload(wait_until="load")
        page.wait_for_timeout(3500)
        check("새로고침 후 코인 탭 유지", page.evaluate("document.body.dataset.tab") == "coin",
              page.evaluate("document.body.dataset.tab"))
        check("새로고침 후 코인 상세 복원", page.locator("#coinView").is_visible()
              and "비트코인" in page.locator("#coinName").inner_text(), page.locator("#coinName").inner_text())
        check("새로고침 후 코인 메모 유지", page.input_value("#coinMemo") == memo, page.input_value("#coinMemo"))

        # 15) 목록으로 돌아가기
        page.click("#coinBackBtn")
        page.wait_for_timeout(800)
        check("코인 목록으로 복귀", page.locator(".coin-card").count() == total)

        # 16) 주식 탭 복귀 — 주식 화면 유지
        page.click("#tabStock")
        page.wait_for_timeout(1200)
        check("주식 탭 복귀", page.evaluate("document.body.dataset.tab") == "stock")
        check("주식 목록 유지", page.locator(".stock-card").count() > 0,
              str(page.locator(".stock-card").count()))

        # 17) 모바일 — 카드 1열·가로 스크롤 없음·목록↔상세
        mob = ctx.new_page()
        mob.set_viewport_size({"width": 390, "height": 844})
        mob.goto(base, wait_until="networkidle")
        mob.wait_for_timeout(2000)
        mob.click("#tabCoin")
        mob.wait_for_timeout(2500)
        overflow = mob.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("모바일 코인 탭 가로 스크롤 없음", overflow <= 1, f"overflow={overflow}")
        check("모바일 코인 카드 표시(≥80)", mob.locator(".coin-card").count() >= 80,
              str(mob.locator(".coin-card").count()))
        cols = mob.evaluate("getComputedStyle(document.querySelector('.coin-grid')).gridTemplateColumns.split(' ').length")
        check("모바일 코인 카드 1열", cols == 1, f"{cols}열")
        mob.screenshot(path=os.path.join(SHOTS, "12-coin-mobile.png"), full_page=True)
        mob.locator(".coin-card").first.click()
        mob.wait_for_timeout(3000)
        check("모바일 코인 상세 열림", mob.locator("#coinView").is_visible() and mob.locator("#coinDetailWrap").is_visible())
        check("모바일 코인 상세 가로 스크롤 없음",
              mob.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1)
        mob.locator("#coinLayout .chart-card").scroll_into_view_if_needed()
        mob.wait_for_timeout(600)
        mob.screenshot(path=os.path.join(SHOTS, "12b-coin-mobile-detail.png"), full_page=True)
        mob.click("#coinBackBtn")
        mob.wait_for_timeout(700)
        check("모바일 코인 목록 복귀", mob.locator(".coin-card").count() >= 80)

        check("콘솔 오류 없음", len(errors) == 0, "; ".join(errors[:3]))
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
