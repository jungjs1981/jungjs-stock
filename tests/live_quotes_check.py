#!/usr/bin/env python3
"""실시간 시세(live-quotes) 라이브 확인 — 390px 실제 화면 검증.

public/ 을 localhost:8080 에 띄우고(config.js 의 CORS 허용 origin 중 하나) Playwright 로
⭐ 종수 관심종목 · ⚛️ 양자주 · 주식 목록 · 종목 상세의 현재가가
오라클 실시간 API(/api/live-quotes) 값으로 바뀌는지 확인한다.

  · 목록: 카드 현재가가 API 값과 1.5% 안이고, 스냅샷 값과 다르며, '● 실시간 HH:MM' 배지가 뜨는지
  · 상세: #stockSource 가 '실시간 시세'이고 현재가가 API 값과 1.5% 안인지
  · 콘솔 오류·가로 넘침 0건인지
  · 스크린샷: screenshots/live-*.png

실행:
    python3 tests/live_quotes_check.py [SYMBOL ...]
"""
from __future__ import annotations

import http.server
import json
import os
import re
import socketserver
import sys
import threading
import urllib.parse
import urllib.request

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
SHOTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "screenshots")
CFG = os.path.join(ROOT, "assets", "js", "config.js")
PORT = 8080

for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu", "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✅ " if ok else "  ❌ ") + name + (("  — " + detail) if detail and not ok else ""))


def api_base() -> str:
    text = open(CFG, encoding="utf-8").read()
    m = re.search(r"controlApiBase:\s*'([^']+)'", text)
    return m.group(1).rstrip("/") if m else ""


def live(symbols: list[str]) -> dict:
    """오라클 실시간 API 직접 호출 (서버는 CORS 와 무관하게 응답한다)"""
    base = api_base()
    query = urllib.parse.quote(",".join(symbols), safe=",.")
    with urllib.request.urlopen(f"{base}/api/live-quotes?symbols={query}", timeout=25) as resp:
        data = json.loads(resp.read().decode())
    if not data.get("ok"):
        raise SystemExit(f"API 실패: {data}")
    return data["quotes"]


def fmt_price(value: float, currency: str) -> str:
    if currency == "KRW":
        return f"{round(value):,}원"
    digits = 2 if abs(value) >= 10 else 3
    return "$" + f"{value:,.{digits}f}"


def price_number(text: str) -> float | None:
    digits = re.sub(r"[^0-9.\-]", "", text or "")
    try:
        return float(digits)
    except ValueError:
        return None


def close_enough(shown: str, expected: float, currency: str) -> bool:
    value = price_number(shown)
    if value is None or not expected:
        return False
    return abs(value - expected) / expected <= 0.015


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, *a):  # 조용히
        pass


def cards_items(path: str) -> dict:
    data = json.load(open(path, encoding="utf-8"))
    return {i["symbol"]: i for i in data.get("items", []) if i.get("symbol")}


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    watch_snap = cards_items(os.path.join(ROOT, "data", "watchlist.json"))
    quantum_snap = cards_items(os.path.join(ROOT, "data", "quantum.json"))
    index_syms = [i["symbol"] for i in json.load(open(os.path.join(ROOT, "data", "index.json"), encoding="utf-8"))["items"]]
    detail_syms = sys.argv[1:] or ["058610.KQ", "034020.KS", "218410.KQ", "010170.KQ", "IONQ", "RKLB", "GILD"]
    wanted = list(dict.fromkeys(list(watch_snap) + list(quantum_snap) + index_syms[:30] + detail_syms))
    quotes: dict = {}
    for i in range(0, len(wanted), 40):
        quotes.update(live(wanted[i:i + 40]))
    print("API 시세:", json.dumps({k: (v["price"], v["changePercent"], v["marketState"]) for k, v in quotes.items()},
                              ensure_ascii=False))
    check(f"API 응답 ({len(quotes)}/{len(wanted)}종목)", len(quotes) >= len(wanted) - 2,
          json.dumps([s for s in wanted if s not in quotes]))

    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://localhost:{PORT}/"
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and "Failed to load resource" not in m.text
                and "CORS policy" not in m.text and "net::ERR" not in m.text else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # ── ⭐ 종수 관심종목 ─────────────────────────────────
        page.goto(base + "#watchlist", wait_until="networkidle")
        page.wait_for_timeout(1200)
        page.click("#tabWatchlist")
        page.wait_for_selector("#watchlistLayout .qcard", timeout=8000)
        page.wait_for_timeout(2500)
        snap = watch_snap
        shown = page.evaluate("""() => Array.from(document.querySelectorAll('#watchlistLayout .qcard')).map(c => ({
            sym: c.dataset.symbol,
            price: (c.querySelector('.qprice') || {}).textContent || '',
            chg: (c.querySelector('.qchg') || {}).textContent || '',
        }))""")
        badge = page.locator("#wLive")
        check("관심종목 — '● 실시간' 배지 표시", badge.is_visible() and "실시간" in badge.inner_text(),
              badge.inner_text() if badge.count() else "없음")
        live_cards = [r for r in shown if r["sym"] in quotes]
        ok_cards = []
        moved = 0
        bad: list[str] = []
        for row in live_cards:
            q = quotes[row["sym"]]
            cur = snap.get(row["sym"], {}).get("currency", "KRW" if row["sym"].endswith((".KS", ".KQ")) else "USD")
            good = close_enough(row["price"], q["price"], cur)
            ok_cards.append(good)
            old = fmt_price(snap[row["sym"]]["price"], cur) if row["sym"] in snap else ""
            if row["price"] != old:
                moved += 1
            if not good:
                bad.append(f"{row['sym']} 화면 {row['price']} / API {fmt_price(q['price'], cur)}")
        check(f"관심종목 카드 전체 현재가 = 실시간 API ({sum(ok_cards)}/{len(live_cards)})",
              bool(ok_cards) and all(ok_cards), " · ".join(bad))
        check("관심종목 — 스냅샷과 다른 값으로 갱신된 카드", moved >= 1, f"{moved}장")
        page.screenshot(path=os.path.join(SHOTS, "live-watchlist-390.png"))

        # ── ⚛️ 양자주 ────────────────────────────────────────
        page.click("#tabQuantum")
        page.wait_for_selector("#quantumLayout .qcard", timeout=8000)
        page.wait_for_timeout(2500)
        qsnap = quantum_snap
        qshown = page.evaluate("""() => Array.from(document.querySelectorAll('#quantumLayout .qcard')).map(c => ({
            sym: c.dataset.symbol, price: (c.querySelector('.qprice') || {}).textContent || ''}))""")
        qlive = [r for r in qshown if r["sym"] in quotes]
        qok = [close_enough(r["price"], quotes[r["sym"]]["price"], quotes[r["sym"]].get("currency", "USD"))
               for r in qlive]
        qbad = [f"{r['sym']} 화면 {r['price']} / API {fmt_price(quotes[r['sym']]['price'], quotes[r['sym']].get('currency','USD'))}"
                for r, good in zip(qlive, qok) if not good]
        qbadge = page.locator("#qLive")
        check("양자주 — '● 실시간' 배지 표시", qbadge.is_visible() and "실시간" in qbadge.inner_text(),
              qbadge.inner_text() if qbadge.count() else "없음")
        check(f"양자주 카드 전체 현재가 = 실시간 API ({sum(qok)}/{len(qlive)})", bool(qok) and all(qok),
              " · ".join(qbad))
        page.screenshot(path=os.path.join(SHOTS, "live-quantum-390.png"))

        # ── 주식 목록 ────────────────────────────────────────
        page.click("#tabStock")
        page.wait_for_selector("#stockGrid .stock-card", timeout=8000)
        page.wait_for_timeout(2500)
        lshown = page.evaluate("""() => Array.from(document.querySelectorAll('#stockGrid .stock-card')).slice(0,30).map(c => ({
            sym: c.dataset.symbol, price: (c.querySelector('.sc-price') || {}).textContent || ''}))""")
        missing = [r["sym"] for r in lshown if r["sym"] not in quotes]
        if missing:
            quotes.update(live(missing[:40]))
        llive = [r for r in lshown if r["sym"] in quotes]
        lok = [close_enough(r["price"], quotes[r["sym"]]["price"], quotes[r["sym"]].get("currency", "USD"))
               for r in llive]
        lbad = [f"{r['sym']} 화면 {r['price']} / API {fmt_price(quotes[r['sym']]['price'], quotes[r['sym']].get('currency','USD'))}"
                for r, good in zip(llive, lok) if not good]
        check(f"주식 목록 상위 30 — 실시간 반영 ({sum(lok)}/{len(llive)} 확인)",
              len(llive) >= 25 and all(lok), " · ".join(lbad))
        page.screenshot(path=os.path.join(SHOTS, "live-stock-list-390.png"))

        # ── 종목 상세 ────────────────────────────────────────
        for sym in detail_syms:
            page.goto(base + "#stock=" + urllib.parse.quote(sym), wait_until="networkidle")
            page.wait_for_timeout(2500)
            info = page.evaluate("""() => ({
                source: (document.getElementById('stockSource') || {}).textContent || '',
                price: (document.getElementById('stockPrice') || {}).textContent || '',
                chg: (document.getElementById('stockChange') || {}).textContent || '',
                name: (document.getElementById('stockName') || {}).textContent || '',
                detail: !(document.getElementById('stockView') || {}).hidden,
                overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
            })""")
            q = quotes.get(sym)
            cur = q.get("currency", "USD") if q else "USD"
            ok = bool(info["detail"]) and "실시간" in info["source"] and q is not None \
                and close_enough(info["price"], q["price"], cur)
            check(f"상세 {sym} — 현재가 {info['price']} / {q['price'] if q else '—'}",
                  ok, json.dumps(info, ensure_ascii=False))
            name = info["name"].strip()
            check(f"상세 {sym} — 종목 이름 표시({name})",
                  bool(name) and name.upper() not in (sym, sym.split(".")[0]), json.dumps(info, ensure_ascii=False))
            check(f"상세 {sym} — 가로 넘침 0", info["overflow"] <= 0, str(info["overflow"]))
            if sym in ("058610.KQ", "034020.KS"):
                page.screenshot(path=os.path.join(SHOTS, f"live-detail-{sym.split('.')[0]}-390.png"))

        check("콘솔 오류 0건", not errors, " / ".join(errors[:3]))
        browser.close()

    httpd.shutdown()
    ok = sum(1 for _, good, _ in checks if good)
    print(f"\n{ok}/{len(checks)} 통과")
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
