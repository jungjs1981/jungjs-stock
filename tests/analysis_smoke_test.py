#!/usr/bin/env python3
"""📋 종목 분석 카드 스모크 테스트 (개발용)

public/ 을 로컬로 띄워 Playwright(Chromium)로 확인한다.

  · data/analysis.json 스키마 — 스윙 추천·보유·관심종목이 모두 들어 있고,
    무슨 회사 / 최근 재료 / 실적·재무 / 리스크 / updatedAt 이 채워져 있는지
  · 스윙 추천 종목 상세에서 📋 종목 분석 카드가 4항목과 뉴스 링크로 그려지는지
  · ⭐ 종수 관심종목(두산에너빌리티·미국 바이오 4종목) 상세에서도 같은 카드가 그려지는지
  · ⚛️ 양자주(IONQ 등 14종목) 상세에서도 같은 카드가 그려지는지
  · 분석 대상이 아닌 목록 종목에서는 카드가 숨겨지는지
  · 폰 390px 에서 본문 17px 이상(숫자 크기)·가로 넘침 0·콘솔 오류 없음
  · 스크린샷: screenshots/120-analysis-swing-390.png / 121-analysis-watch-390.png

실행:
    python3 scripts/analyze_stocks.py     # 데이터 먼저 (네트워크)
    python3 tests/analysis_smoke_test.py  # 화면 확인
"""
from __future__ import annotations

import http.server
import json
import os
import re
import socketserver
import sys
import threading
from datetime import datetime

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
SHOTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "screenshots")
ANALYSIS = os.path.join(ROOT, "data", "analysis.json")
INDEX = os.path.join(ROOT, "data", "index.json")
WATCHLIST = os.path.join(ROOT, "data", "watchlist.json")
QUANTUM = os.path.join(ROOT, "data", "quantum.json")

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
             "script.google.com", "allorigins", "codetabs", "cdn.jsdelivr.net", "data/s/")
    return any(n in text for n in noise)


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    if not os.path.exists(ANALYSIS):
        print("public/data/analysis.json 이 없습니다 — python3 scripts/analyze_stocks.py 를 먼저 실행하세요.")
        return 1

    # ── 0) 데이터 스키마 (브라우저 없이) ──────────────────────────
    data = json.load(open(ANALYSIS, encoding="utf-8"))
    items = data.get("items") or {}
    check("analysis.json count = items 수", data.get("count") == len(items) and len(items) > 0,
          f"{data.get('count')}/{len(items)}")
    check("analysis.json updatedAt 있음", bool(data.get("updatedAt")) and bool(data.get("generatedAt")))
    try:
        datetime.fromisoformat(str(data.get("updatedAt")))
        parsed = True
    except ValueError:
        parsed = False
    check("analysis.json updatedAt ISO 형식", parsed, str(data.get("updatedAt")))

    required = ("symbol", "name", "company", "news", "financialLines", "risks", "updatedAt")
    missing = [s for s, it in items.items() if any(k not in it or it[k] in (None, "") for k in required)]
    check("모든 항목에 필수 키", not missing, ", ".join(missing[:5]))
    no_company = [s for s, it in items.items() if not (it.get("company") or {}).get("text")]
    check("모든 항목에 '무슨 회사' 문장", not no_company, ", ".join(no_company[:5]))
    # ETF(QTUM)는 PER 외 재무 지표가 없어 1줄이 정상 — 나머지는 2줄 이상
    ETF_SYMBOLS = {"QTUM"}
    no_fin = [s for s, it in items.items()
              if len(it.get("financialLines") or []) < (1 if s in ETF_SYMBOLS else 2)]
    check("모든 항목에 실적·재무 2줄 이상(ETF 제외)", not no_fin, ", ".join(no_fin[:5]))
    no_risk = [s for s, it in items.items() if not it.get("risks")]
    check("모든 항목에 리스크 1개 이상", not no_risk, ", ".join(no_risk[:5]))
    with_news = [s for s, it in items.items() if it.get("news")]
    check("뉴스가 있는 항목 80% 이상", len(with_news) >= int(len(items) * 0.8),
          f"{len(with_news)}/{len(items)}")
    bad_text = [s for s, it in items.items()
                if re.search(r"\b(None|NaN|undefined)\b", json.dumps(it, ensure_ascii=False))]
    check("추측·오류 문자열(None/NaN) 없음", not bad_text, ", ".join(bad_text[:5]))

    index_data = json.load(open(INDEX, encoding="utf-8"))
    swing_syms = {i["symbol"] for i in index_data.get("items") or [] if (i.get("swing") or {}).get("type")}
    check("스윙 추천 전부 분석에 포함", swing_syms.issubset(set(items)),
          ", ".join(sorted(swing_syms - set(items))[:5]))
    watch_data = json.load(open(WATCHLIST, encoding="utf-8"))
    watch_syms = {i["symbol"] for i in watch_data.get("items") or []}
    check("⭐ 관심종목 전부 분석에 포함", watch_syms.issubset(set(items)),
          ", ".join(sorted(watch_syms - set(items))[:5]))
    quantum_data = json.load(open(QUANTUM, encoding="utf-8"))
    quantum_syms = {i["symbol"] for i in quantum_data.get("items") or []}
    check("⚛️ 양자주 전부 분석에 포함", quantum_syms.issubset(set(items)),
          ", ".join(sorted(quantum_syms - set(items))[:5]))
    tags = {t for it in items.values() for t in (it.get("tags") or [])}
    check("스윙·보유·관심·양자 태그가 모두 있음", {"swing-short", "watch", "holding", "quantum"}.issubset(tags),
          json.dumps(sorted(tags), ensure_ascii=False))

    # 화면에서 열 종목 고르기
    swing_target = next((it for it in items.values()
                         if "swing-short" in (it.get("tags") or []) and it["symbol"] in swing_syms), None)
    watch_target = next((it for it in items.values() if "watch" in (it.get("tags") or [])), None)
    quantum_target = next((it for it in items.values()
                           if "quantum" in (it.get("tags") or []) and it["symbol"] in quantum_syms), None)
    other_target = next((s for s in (i["symbol"] for i in index_data.get("items") or [])
                         if s not in items), None)
    check("스윙 상세 테스트 대상", bool(swing_target), str(swing_target and swing_target["symbol"]))
    check("관심종목 상세 테스트 대상", bool(watch_target), str(watch_target and watch_target["symbol"]))
    check("양자주 상세 테스트 대상", bool(quantum_target), str(quantum_target and quantum_target["symbol"]))

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  device_scale_factor=2, has_touch=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and not is_expected_noise(m.text) else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        def analysis_state():
            return page.evaluate("""() => {
              const card = document.getElementById('analysisCard');
              const heads = Array.from(card.querySelectorAll('.an-sec h4')).map((h) => h.textContent.trim());
              const links = Array.from(card.querySelectorAll('.an-news a')).map((a) => ({
                text: a.textContent.trim(), href: a.getAttribute('href') || '',
                size: parseFloat(getComputedStyle(a).fontSize) }));
              const body = card.querySelector('.an-p');
              const fin = Array.from(card.querySelectorAll('.an-sec .an-list li')).map((li) => li.textContent.trim());
              return {
                visible: !card.hidden && card.offsetHeight > 0,
                heads, links,
                bodySize: body ? parseFloat(getComputedStyle(body).fontSize) : 0,
                bodyText: body ? body.textContent.trim() : '',
                finCount: fin.length,
                cardFont: parseFloat(getComputedStyle(card).fontSize),
                overflow: document.documentElement.scrollWidth - window.innerWidth,
                updated: (card.querySelector('.an-updated') || {}).textContent || '',
                tags: Array.from(card.querySelectorAll('.an-tag')).map((t) => t.textContent.trim()),
              };
            }""")

        # ── 1) 스윙 추천 종목 상세 ──────────────────────────────
        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(2500)
        sym = swing_target["symbol"]
        page.locator(f'.stock-card[data-symbol="{sym}"]').click()
        page.wait_for_timeout(2200)
        page.wait_for_function("() => { const c = document.getElementById('analysisCard'); return c && !c.hidden; }",
                               timeout=8000)
        st = analysis_state()
        check("스윙 상세 — 📋 분석 카드 표시", st["visible"], json.dumps(st, ensure_ascii=False))
        check("스윙 상세 — 4항목 제목", len(st["heads"]) == 4
              and "무슨 회사" in st["heads"][0] and "최근 재료" in st["heads"][1]
              and "실적" in st["heads"][2] and "리스크" in st["heads"][3],
              json.dumps(st["heads"], ensure_ascii=False))
        check("스윙 상세 — 회사 소개 문장", len(st["bodyText"]) >= 20, st["bodyText"][:60])
        check("스윙 상세 — 실적·재무 줄", st["finCount"] >= 2, str(st["finCount"]))
        check("스윙 상세 — 뉴스 링크", len(st["links"]) >= 1 and all(l["href"].startswith("http") for l in st["links"]),
              json.dumps(st["links"][:2], ensure_ascii=False))
        check("스윙 상세 — 갱신 시각 표시", "갱신" in st["updated"], st["updated"])
        check("스윙 상세 — 본문 17px 이상(숫자 크기)", st["bodySize"] >= 17, f"{st['bodySize']}px")
        check("스윙 상세 — 뉴스 글자 16px 이상", all(l["size"] >= 16 for l in st["links"]),
              json.dumps([l["size"] for l in st["links"]]))
        check("스윙 상세 — 가로 넘침 없음", st["overflow"] <= 1, f"{st['overflow']}px")
        # 고정 상단바에 카드 제목이 가리지 않도록 카드 위쪽을 상단바 아래로 맞춘다
        page.evaluate("""() => {
          const c = document.getElementById('analysisCard');
          window.scrollTo(0, window.scrollY + c.getBoundingClientRect().top - 215);
        }""")
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(SHOTS, "120-analysis-swing-390.png"), full_page=False)
        page.locator("#analysisCard").screenshot(path=os.path.join(SHOTS, "120b-analysis-swing-card.png"))

        # ── 2) ⭐ 종수 관심종목 상세 ─────────────────────────────
        page.goto(base + "#watchlist", wait_until="networkidle")
        page.wait_for_timeout(1800)
        page.click("#tabWatchlist")
        page.wait_for_timeout(1200)
        wsym = watch_target["symbol"] if watch_target else "034020.KS"
        page.locator(f'.qcard[data-symbol="{wsym}"]').click()
        page.wait_for_timeout(2600)
        page.wait_for_function("() => { const c = document.getElementById('analysisCard'); return c && !c.hidden; }",
                               timeout=8000)
        st2 = analysis_state()
        check("관심종목 상세 — 📋 분석 카드 표시", st2["visible"], json.dumps(st2, ensure_ascii=False))
        check("관심종목 상세 — 4항목 제목", len(st2["heads"]) == 4, json.dumps(st2["heads"], ensure_ascii=False))
        check("관심종목 상세 — ⭐ 관심종목 태그", any("관심종목" in t for t in st2["tags"]),
              json.dumps(st2["tags"], ensure_ascii=False))
        check("관심종목 상세 — 가로 넘침 없음", st2["overflow"] <= 1, f"{st2['overflow']}px")
        check("관심종목 상세 — 본문 17px 이상(숫자 크기)", st2["bodySize"] >= 17, f"{st2['bodySize']}px")
        page.evaluate("""() => {
          const c = document.getElementById('analysisCard');
          window.scrollTo(0, window.scrollY + c.getBoundingClientRect().top - 215);
        }""")
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(SHOTS, "121-analysis-watch-390.png"), full_page=False)
        page.locator("#analysisCard").screenshot(path=os.path.join(SHOTS, "121b-analysis-watch-card.png"))

        # ── 2b) ⚛️ 양자주 상세 ────────────────────────────────
        if quantum_target:
            page.goto(base + "#quantum", wait_until="networkidle")
            page.wait_for_timeout(1800)
            page.click("#tabQuantum")
            page.wait_for_selector("#qHoldGrid .qcard", timeout=8000)
            page.wait_for_timeout(800)
            qsym = quantum_target["symbol"]
            page.locator(f'.qcard[data-symbol="{qsym}"]').first.click()
            page.wait_for_timeout(2600)
            page.wait_for_function("() => { const c = document.getElementById('analysisCard'); return c && !c.hidden; }",
                                   timeout=8000)
            st3 = analysis_state()
            check("양자주 상세 — 📋 분석 카드 표시", st3["visible"], json.dumps(st3, ensure_ascii=False))
            check("양자주 상세 — 4항목 제목", len(st3["heads"]) == 4, json.dumps(st3["heads"], ensure_ascii=False))
            check("양자주 상세 — ⚛️ 양자주 태그", any("양자" in t for t in st3["tags"]),
                  json.dumps(st3["tags"], ensure_ascii=False))
            check("양자주 상세 — 본문 17px 이상(숫자 크기)", st3["bodySize"] >= 17, f"{st3['bodySize']}px")
            check("양자주 상세 — 가로 넘침 없음", st3["overflow"] <= 1, f"{st3['overflow']}px")
            page.evaluate("""() => {
              const c = document.getElementById('analysisCard');
              window.scrollTo(0, window.scrollY + c.getBoundingClientRect().top - 215);
            }""")
            page.wait_for_timeout(400)
            page.screenshot(path=os.path.join(SHOTS, "122-analysis-quantum-390.png"), full_page=False)
            page.locator("#analysisCard").screenshot(path=os.path.join(SHOTS, "122b-analysis-quantum-card.png"))

        # ── 3) 분석 대상이 아닌 종목은 카드 숨김 ────────────────
        if other_target:
            page.goto(base + "#stock=" + other_target, wait_until="networkidle")
            page.wait_for_timeout(2200)
            hidden = page.evaluate("document.getElementById('analysisCard').hidden")
            check("분석 없는 종목 — 카드 숨김", bool(hidden), other_target)

        browser.close()

    httpd.shutdown()
    check("콘솔 오류 없음", not errors, " | ".join(errors[:3]))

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
