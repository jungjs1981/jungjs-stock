#!/usr/bin/env python3
"""⭐ 종수 관심종목 탭 스모크 테스트 (개발용)

public/ 을 로컬로 띄워 Playwright(Chromium)로 종수 관심종목 탭을 실제로 렌더링해 확인한다.

  · 탭 바에 '⭐ 종수 관심종목'이 있고, 누르면 watchlist.json 으로 현황판이 그려지는지
  · 카드가 '매수 타이밍 좋은 순'(상태 buy→watch→wait→hot→avoid, 같으면 1차 예상 저점 가까운 순)으로 놓이는지
  · 보유 1종목(두산에너빌리티 — 보유 배지·강조) / 지켜보는 11종목(펩트론 + 미국 바이오 4 + 미국 3테마 6)이 섞이지 않고 나뉘는지
  · 미국 바이오 4종목(VRTX·GILD·LLY·CORT)과 미국 3테마 6종목 카드에 추천 사유 한 줄·테마 배지가 보이는지
  · 카드마다 현재가·등락률·상태 배지·1차 예상 저점/2차 바닥·MA5/MA20/RSI14·
    6개월 스파크라인이 있는지 (국내는 원, 미국은 달러 표기)
  · 카드를 누르면 #stock=SYMBOL 상세 차트로 이동하는지 (data/s/*.json 은 탭 데이터가 함께 만든다)
  · 새로고침해도 탭이 유지되는지, 360x800 · 390x844 모바일에서 가로 오버플로 0건인지

실행:
    python scripts/watchlist.py     # 데이터 먼저 (tests/quantum_smoke_test.py 처럼)
    python tests/watchlist_smoke_test.py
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
DATA = os.path.join(ROOT, "data", "watchlist.json")
SYMBOL_DIR = os.path.join(ROOT, "data", "s")

# 샌드박스 환경에서 chromium 이 요구하는 라이브러리(libnspr4 등)가 시스템이 아닌
# 작업폴더에 받아져 있으면 그것을 찾도록 한다. (보통 CI·일반 PC에서는 no-op)
for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu", "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

checks: list[tuple[str, bool, str]] = []

# 2026-12-10 관심종목 탭에 추가한 미국 바이오 4종목 (추천 사유 한 줄 포함)
BIO = ["VRTX", "GILD", "LLY", "CORT"]
# 같은 날 추가한 미국 3테마 6종목 — 테마 이름은 카드의 note 배지로 그대로 보인다
THEMES = {
    "방산·우주": ["KTOS", "RKLB"],
    "AI 전력": ["VST", "ETN"],
    "사이버보안": ["PANW", "CRWD"],
}
THEME_SYMS = [s for syms in THEMES.values() for s in syms]
PICK_SYMS = BIO + THEME_SYMS


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


# 매수 타이밍 정렬 규칙 — utils.js 의 U.sortByTiming 과 같다
# 상태 순위(buy → watch → wait → hot → avoid) → 1차 예상 저점 절대 거리(0.5% 묶음)
#   → 2년 저점 1달 승률 높은 순 → 정확한 거리 → 데이터 순서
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
    """2년 저점 백테스트 1달 승률 — 없으면 -1"""
    h = (((item or {}).get("backtest") or {}).get("h21")) or {}
    w = h.get("winRate")
    return -1.0 if w is None else float(w)


def bucket_of(near: float) -> float:
    return float("inf") if near == float("inf") else near / DIST_BUCKET


def timing_order(rows: list[tuple[int, dict]]) -> list[str]:
    """(원래 인덱스, 종목) 목록을 매수 타이밍 순으로 — JS 와 같은 키"""
    def key(r):
        idx, it = r
        near = near_of(it)
        return (tone_rank(it), bucket_of(near), -win_of(it), near, idx)
    return [it["symbol"] for _, it in sorted(rows, key=key)]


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
        print("public/data/watchlist.json 이 없습니다 — python scripts/watchlist.py 를 먼저 실행하세요.")
        return 1

    # ── 0) 데이터 파일 검사 (브라우저 없이) ────────────────────────
    data = json.load(open(DATA, encoding="utf-8"))
    items = data.get("items") or []
    by_sym = {i.get("symbol"): i for i in items}
    check("watchlist.json 에 12종목", data.get("count") == 12 and len(items) == 12, str(len(items)))
    check("두산에너빌리티 034020.KS = 보유", bool(by_sym.get("034020.KS", {}).get("holding")))
    check("펩트론 087010.KQ = 미보유", by_sym.get("087010.KQ", {}).get("holding") is False)
    check("미국 바이오 4종목(VRTX·GILD·LLY·CORT) = 미보유", all(
        by_sym.get(s, {}).get("holding") is False for s in BIO), json.dumps(
        [(s, by_sym.get(s, {}).get("holding")) for s in BIO], ensure_ascii=False))
    check("추천 사유 한 줄 4개(VRTX·GILD·LLY·CORT)", all(by_sym.get(s, {}).get("pick") for s in BIO),
          json.dumps([(s, by_sym.get(s, {}).get("pick")) for s in BIO], ensure_ascii=False))
    check("추천 사유 문구(VRTX 1순위·CORT FDA)",
          "1순위" in str(by_sym.get("VRTX", {}).get("pick")) and "FDA" in str(by_sym.get("CORT", {}).get("pick")),
          json.dumps([by_sym.get("VRTX", {}).get("pick"), by_sym.get("CORT", {}).get("pick")], ensure_ascii=False))
    check("미국 3테마 6종목(KTOS·RKLB·VST·ETN·PANW·CRWD) = 미보유", all(
        by_sym.get(s, {}).get("holding") is False for s in THEME_SYMS), json.dumps(
        [(s, by_sym.get(s, {}).get("holding")) for s in THEME_SYMS], ensure_ascii=False))
    check("테마 배지 — 방산·우주 / AI 전력 / 사이버보안", all(
        by_sym.get(s, {}).get("note") == theme for theme, syms in THEMES.items() for s in syms),
        json.dumps([(s, by_sym.get(s, {}).get("note")) for s in THEME_SYMS], ensure_ascii=False))
    check("3테마 6종목 추천 사유 한 줄", all(by_sym.get(s, {}).get("pick") for s in THEME_SYMS),
          json.dumps([(s, by_sym.get(s, {}).get("pick")) for s in THEME_SYMS], ensure_ascii=False))
    check("테마 추천 사유 문구(무인기·발사체·원전·전력망·사이버 대장·엔드포인트)", all(
        any(k in str(by_sym.get(s, {}).get("pick")) for s in syms)
        for k, syms in (("무인기", ["KTOS"]), ("발사체", ["RKLB"]), ("원전", ["VST"]),
                        ("전력망", ["ETN"]), ("사이버보안 대장", ["PANW"]), ("엔드포인트", ["CRWD"]))),
        json.dumps([(s, by_sym.get(s, {}).get("pick")) for s in THEME_SYMS], ensure_ascii=False))
    check("국내 2종목은 원화, 미국 10종목은 달러",
          all(by_sym.get(s, {}).get("currency") == "KRW" for s in ("034020.KS", "087010.KQ"))
          and all(by_sym.get(s, {}).get("currency") == "USD" for s in PICK_SYMS),
          json.dumps([(i.get("symbol"), i.get("currency")) for i in items], ensure_ascii=False))
    check("열두 종목 스파크라인 6개월(126개) 종가", all(len(i.get("spark") or []) >= 100 for i in items),
          json.dumps([len(i.get("spark") or []) for i in items]))
    check("지지선(1차 MA20·2차 6개월 최저) 계산", all(
        i.get("support1", {}).get("value") and i.get("support2", {}).get("value")
        and i.get("ma5") and i.get("ma20") and i.get("rsi14") is not None for i in items))
    check("2년 저점 백테스트 — 12종목 전부 신호·2주·1달 승률", all(
        (i.get("backtest") or {}).get("signals") is not None
        and ((i["backtest"].get("h10") or {}).get("winRate") is not None)
        and ((i["backtest"].get("h21") or {}).get("winRate") is not None) for i in items),
        json.dumps([(i.get("symbol"), (i.get("backtest") or {}).get("signals")) for i in items], ensure_ascii=False))
    check("2년 저점 백테스트 — 2년 일봉(봉 400개 이상)", all(
        (i.get("backtest") or {}).get("bars", 0) >= 400 for i in items),
        json.dumps([(i.get("symbol"), (i.get("backtest") or {}).get("bars")) for i in items]))
    check("상세 차트 파일 data/s/034020.KS.json", os.path.exists(os.path.join(SYMBOL_DIR, "034020.KS.json")))
    check("상세 차트 파일 data/s/087010.KQ.json", os.path.exists(os.path.join(SYMBOL_DIR, "087010.KQ.json")))
    check("상세 차트 파일 data/s/VRTX.json", os.path.exists(os.path.join(SYMBOL_DIR, "VRTX.json")))
    missing_detail = [s for s in PICK_SYMS if not os.path.exists(os.path.join(SYMBOL_DIR, s + ".json"))]
    check("상세 차트 파일 data/s/{SYM}.json — 미국 10종목 전부", not missing_detail,
          ", ".join(missing_detail))
    check("데이터 순서 — 보유 먼저, 지켜보는 종목은 바이오 → 방산·우주 → AI 전력 → 사이버보안(화면은 매수 타이밍 순)",
          [i["symbol"] for i in items] == ["034020.KS", "087010.KQ"] + BIO + THEME_SYMS,
          json.dumps([i["symbol"] for i in items]))

    exp_hold = timing_order([(n, i) for n, i in enumerate(items) if i.get("holding")])
    exp_watch = timing_order([(n, i) for n, i in enumerate(items) if not i.get("holding")])
    check("정렬 기대값 — 지켜보는 종목 상태 순위 오름차순",
          [tone_rank(by_sym[s]) for s in exp_watch] == sorted(tone_rank(by_sym[s]) for s in exp_watch),
          json.dumps([(s, tone_rank(by_sym[s])) for s in exp_watch]))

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
        check("탭 바에 종수 관심종목 탭", page.locator('#tabNav .tab[data-tab="watchlist"]').count() == 1,
              page.locator("#tabNav").inner_text().replace("\n", " "))
        tab_label = page.locator("#tabWatchlist").inner_text().replace("\n", " ").strip()
        check("탭 라벨 '⭐ 종수 관심종목'", "종수 관심종목" in tab_label and "⭐" in tab_label, tab_label)
        check("탭 순서(주식·코인·양자주·관심종목)", page.evaluate(
            "Array.from(document.querySelectorAll('#tabNav .tab')).map(b=>b.dataset.tab).join(',')")
            == "stock,coin,quantum,watchlist")

        page.click("#tabWatchlist")
        page.wait_for_selector("#wHoldGrid .qcard", timeout=8000)
        page.wait_for_timeout(600)
        check("관심종목 탭 활성", page.locator("#tabWatchlist").get_attribute("aria-selected") == "true")
        check("관심종목 화면 보임", page.locator("#watchlistLayout").is_visible()
              and page.locator("#stockLayout").is_hidden() and page.locator("#quantumLayout").is_hidden())
        check("body data-tab", page.evaluate("document.body.dataset.tab") == "watchlist")

        # ── 2) 카드 구성 ──────────────────────────────────────────
        hold_syms = page.evaluate("Array.from(document.querySelectorAll('#wHoldGrid .qcard')).map(c=>c.dataset.symbol)")
        watch_syms = page.evaluate("Array.from(document.querySelectorAll('#wWatchGrid .qcard')).map(c=>c.dataset.symbol)")
        check("보유 카드 = 두산에너빌리티", hold_syms == exp_hold, json.dumps(hold_syms))
        check("지켜보는 카드 11종목(펩트론 + 미국 바이오 4 + 미국 3테마 6) 매수 타이밍 순",
              watch_syms == exp_watch, json.dumps(watch_syms))
        ranks = [tone_rank(by_sym.get(s)) for s in watch_syms]
        check("지켜보는 카드 — 상태 순서 buy → watch → wait → hot → avoid",
              ranks == sorted(ranks), json.dumps(list(zip(watch_syms, ranks))))
        near_pairs = [(a, b) for a, b in zip(watch_syms, watch_syms[1:])
                      if tone_rank(by_sym.get(a)) == tone_rank(by_sym.get(b))]
        check("지켜보는 카드 — 같은 상태 안에서는 1차 예상 저점 가까운 순(0.5% 묶음)",
              all(bucket_of(near_of(by_sym.get(a))) <= bucket_of(near_of(by_sym.get(b))) for a, b in near_pairs),
              json.dumps([(a, near_of(by_sym.get(a)), b, near_of(by_sym.get(b))) for a, b in near_pairs]))
        tie_pairs = [(a, b) for a, b in near_pairs
                     if bucket_of(near_of(by_sym.get(a))) == bucket_of(near_of(by_sym.get(b)))]
        check("지켜보는 카드 — 거리가 비슷하면 2년 1달 승률 높은 순",
              all(win_of(by_sym.get(a)) >= win_of(by_sym.get(b)) for a, b in tie_pairs),
              json.dumps([(a, win_of(by_sym.get(a)), b, win_of(by_sym.get(b))) for a, b in tie_pairs]))
        if any(r == 0 for r in ranks):
            check("buy 종목이 있으면 지켜보는 맨 위가 buy", ranks[0] == 0,
                  f"{watch_syms[0]} rank={ranks[0]}")
        hold_ranks = [tone_rank(by_sym.get(s)) for s in hold_syms]
        check("보유 카드 — 매수 타이밍 순",
              hold_syms == exp_hold and hold_ranks == sorted(hold_ranks), json.dumps(hold_syms))
        names = page.evaluate("Array.from(document.querySelectorAll('#watchlistLayout .qname')).map(n=>n.textContent.trim())")
        check("한글 이름 표시", all(n in names for n in (
            "두산에너빌리티", "펩트론", "버텍스 파마슈티컬스", "코셉트 테라퓨틱스",
            "크라토스 디펜스", "로켓랩", "비스트라 에너지", "이튼", "팔로알토 네트웍스", "크라우드스트라이크")),
              json.dumps(names, ensure_ascii=False))
        prices = page.evaluate("Array.from(document.querySelectorAll('#watchlistLayout .qprice')).map(e=>e.textContent.trim())")
        check("국내는 ‘원’·미국은 ‘$’ 표기", any(t.endswith("원") for t in prices)
              and sum(1 for t in prices if t.startswith("$")) == len(PICK_SYMS)
              and sum(1 for t in prices if t.endswith("원")) == 2,
              json.dumps(prices, ensure_ascii=False))
        pick_lines = page.evaluate("Array.from(document.querySelectorAll('#wWatchGrid .w-pick')).map(e=>e.textContent.replace(/\\s+/g,' ').trim())")
        check("미국 10종목 카드에 추천 사유 한 줄", len(pick_lines) == len(PICK_SYMS)
              and all("추천 사유" in t for t in pick_lines),
              json.dumps(pick_lines, ensure_ascii=False))
        bt_lines = page.evaluate("Array.from(document.querySelectorAll('#watchlistLayout .bt-line')).map(e=>e.textContent.replace(/\\s+/g,' ').trim())")
        check("카드마다 2년 저점 승률 한 줄(12장)", len(bt_lines) == len(items)
              and all("2년 저점 승률" in t for t in bt_lines),
              json.dumps(bt_lines[:3], ensure_ascii=False))
        check("2년 저점 승률 줄 — 1달·2주 승률과 신호 횟수",
              all(("1달" in t and "2주" in t and "회" in t) for t in bt_lines),
              json.dumps(bt_lines[:3], ensure_ascii=False))
        shown_syms = page.evaluate("Array.from(document.querySelectorAll('#watchlistLayout .qcard')).map(c=>c.dataset.symbol)")
        bt_numbers_ok = True
        for sym, t in zip(shown_syms, bt_lines):
            h21 = (((by_sym.get(sym, {}).get("backtest") or {}).get("h21")) or {}).get("winRate")
            if h21 is not None and f"1달 {int(h21 + 0.5)}%" not in t:
                bt_numbers_ok = False
        check("2년 저점 승률 숫자 = 데이터(h21 승률)", bt_numbers_ok, json.dumps(bt_lines[:3], ensure_ascii=False))
        check("추천 사유 내용(VRTX 1순위·GILD FDA·LLY 비만약·CORT 고위험)",
              any("1순위" in t for t in pick_lines) and any("FDA" in t for t in pick_lines)
              and any("비만약" in t for t in pick_lines) and any("고위험" in t for t in pick_lines),
              json.dumps(pick_lines, ensure_ascii=False))
        check("추천 사유 내용(3테마 — 무인기·발사체·원전·전력망·사이버보안 대장·엔드포인트)",
              all(any(k in t for t in pick_lines) for k in ("무인기", "발사체", "원전", "전력망",
                                                           "사이버보안 대장", "엔드포인트")),
              json.dumps(pick_lines, ensure_ascii=False))
        theme_tags = page.evaluate("Array.from(document.querySelectorAll('#wWatchGrid .qtag-note')).map(e=>e.textContent.trim())")
        check("테마 배지 10개(미국 바이오 4 + 방산·우주 2 + AI 전력 2 + 사이버보안 2)",
              theme_tags.count("미국 바이오") == 4 and theme_tags.count("방산·우주") == 2
              and theme_tags.count("AI 전력") == 2 and theme_tags.count("사이버보안") == 2,
              json.dumps(theme_tags, ensure_ascii=False))
        check("보유 배지 = 보유 카드", page.locator("#wHoldGrid .qtag-hold").count() == len(exp_hold)
              and page.locator("#wWatchGrid .qtag-hold").count() == 0)
        check("보유 카드 강조 표시", page.locator('#wHoldGrid .qcard[data-holding="true"]').count() == len(exp_hold))

        parts = page.evaluate("""() => {
          const cards = Array.from(document.querySelectorAll('#watchlistLayout .qcard'));
          const ok = cards.every((c) => {
            const name = c.querySelector('.qname');
            const price = c.querySelector('.qprice');
            const chg = c.querySelector('.qchg');
            const status = c.querySelector('.qstatus');
            const levels = c.querySelectorAll('.qlevel');
            const inds = c.querySelector('.qinds');
            const spark = c.querySelector('.qspark svg polyline');
            const q = price ? price.textContent.trim() : '';
            return !!(name && name.textContent.trim() && price && (q.endsWith('원') || q.startsWith('$'))
              && chg && /%/.test(chg.textContent) && status && status.textContent.trim()
              && levels.length >= 2 && inds && /MA5/.test(inds.textContent) && /MA20/.test(inds.textContent)
              && /RSI/.test(inds.textContent) && spark && spark.getAttribute('points').split(' ').length > 60);
          });
          const first = cards[0];
          return {
            ok,
            count: cards.length,
            levelSample: Array.from(first.querySelectorAll('.qlevel')).map((l) => l.textContent.replace(/\\s+/g, ' ').trim()),
            statusSample: first.querySelector('.qstatus').textContent.trim(),
            sparkPoints: first.querySelector('.qspark svg polyline').getAttribute('points').split(' ').length,
          };
        }""")
        check("카드 구성(이름·현재가·등락·배지·저점 2개·MA/RSI·스파크)",
              parts["ok"], json.dumps(parts, ensure_ascii=False)[:400])
        check("1차 예상 저점·2차 바닥 모두 표시",
              any("1차 예상 저점" in t for t in parts["levelSample"]) and any("2차 바닥" in t for t in parts["levelSample"]),
              json.dumps(parts["levelSample"], ensure_ascii=False))
        check("스파크라인 6개월(점 100개 이상)", parts["sparkPoints"] > 100, str(parts["sparkPoints"]))

        guide = page.locator("#wGuide").inner_text()
        check("가이드 문구(20일선 지지·5일선 회복 / RSI 30 탈출)", "20일선 지지" in guide and "RSI 30 탈출" in guide, guide)
        updated = page.locator("#wUpdated").inner_text()
        check("갱신 시각 표시", "갱신" in updated and "—" not in updated, updated)
        summary_txt = " ".join(page.locator("#wSummary").inner_text().split())
        check("요약 칩 총 12종목", "총 12 종목" in summary_txt or "총 12종목" in summary_txt, summary_txt)
        check("섹션 제목 2개(보유·지켜보는)", page.locator("#wHoldTitle").count() == 1 and page.locator("#wWatchTitle").count() == 1)
        page.screenshot(path=os.path.join(SHOTS, "50-watchlist-desktop.png"), full_page=True)

        # ── 2b) 새로고침해도 관심종목 탭 유지 ────────────────────────
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(1500)
        check("새로고침 후 관심종목 탭 유지",
              page.locator("#tabWatchlist").get_attribute("aria-selected") == "true"
              and page.locator("#watchlistLayout").is_visible())
        check("새로고침 후 카드 유지", page.locator("#wHoldGrid .qcard").count() == len(exp_hold),
              str(page.locator("#wHoldGrid .qcard").count()))

        # ── 3) 카드 클릭 → 상세 차트 ──────────────────────────────
        page.click('#wWatchGrid .qcard[data-symbol="087010.KQ"]')
        page.wait_for_timeout(2500)
        check("펩트론 상세로 이동", page.evaluate("location.hash") == "#stock=087010.KQ",
              page.evaluate("location.hash"))
        check("상세 화면 표시", page.locator("#stockView").is_visible() and page.locator("#watchlistLayout").is_hidden())
        check("펩트론 이름 표시", "펩트론" in page.locator("#stockName").inner_text(),
              page.locator("#stockName").inner_text())
        check("펩트론 차트 캔버스 렌더", page.locator("#priceChart canvas").count() > 0,
              str(page.locator("#priceChart canvas").count()))
        page.screenshot(path=os.path.join(SHOTS, "52-watchlist-detail.png"), full_page=True)

        page.go_back()
        page.wait_for_timeout(1200)
        if not page.locator("#watchlistLayout").is_visible():
            page.click("#tabWatchlist")
            page.wait_for_timeout(600)
        check("뒤로가기 후 관심종목 탭 복귀", page.locator("#watchlistLayout").is_visible())

        # ── 4) 모바일 360 · 390 ───────────────────────────────────
        for w, h, tag in [(360, 800, "360"), (390, 844, "390")]:
            mob = browser.new_context(viewport={"width": w, "height": h}, is_mobile=True,
                                      has_touch=True, device_scale_factor=2)
            mp = mob.new_page()
            mp.on("pageerror", lambda e: errors.append(f"pageerror({tag}): {e}"))
            mp.goto(base, wait_until="networkidle")
            mp.wait_for_timeout(1500)
            mp.click("#tabWatchlist")
            mp.wait_for_selector("#wHoldGrid .qcard", timeout=8000)
            mp.wait_for_timeout(500)
            overflow = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            check(f"모바일 {w}px 가로 오버플로 없음", overflow <= 1, f"overflow={overflow}")
            wide = mp.evaluate("""() => Array.from(document.querySelectorAll('#watchlistLayout .qcard'))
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
            check(f"모바일 {w}px 탭 4개가 한 줄", same_row and len(tabbar["btns"]) == 4,
                  json.dumps(tabbar["btns"], ensure_ascii=False))
            check(f"모바일 {w}px 탭 라벨 유지", any("종수 관심종목" in b["label"] for b in tabbar["btns"]),
                  json.dumps(tabbar["btns"], ensure_ascii=False))
            check(f"모바일 {w}px 보유·지켜보는 카드", mp.locator("#wHoldGrid .qcard").count() == len(exp_hold)
                  and mp.locator("#wWatchGrid .qcard").count() == len(exp_watch))
            mp.screenshot(path=os.path.join(SHOTS, f"51-watchlist-mobile-{tag}.png"), full_page=True)
            mob.close()

        check("콘솔·페이지 오류 없음", not errors, "; ".join(errors[:4]))
        browser.close()

    ok = sum(1 for _, o, _ in checks if o)
    print(f"\n{ok}/{len(checks)} 통과 — 스크린샷 {SHOTS}")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
