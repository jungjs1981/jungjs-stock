#!/usr/bin/env python3
"""라이브 확인 — 매수 타이밍 순 정렬 + 카드 2년 저점 승률 줄 (폰 390px).

  ⭐ 종수 관심종목 / ⚛️ 양자주 : 카드 순서가 buy → watch → wait → hot → avoid 인지,
    같은 등급 안에서 1차 예상 저점 거리 → 1달 승률 순인지, 카드마다 '2년 저점 승률' 줄이 있는지
  주식 / 코인 : 기본 정렬(매수 타이밍순)에서 스윙·매수 우위가 먼저, 매도 우위가 뒤인지

  python scripts/live_sort_backtest_check.py
스크린샷: screenshots/16x-live-*.png
"""
from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "screenshots")
LIVE = "https://jungjs-stock.web.app/"
for _p in ("/workspace/.libs/usr/lib/x86_64-linux-gnu",
           "/workspace/.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

TONE_RANK = {"buy": 0, "watch": 1, "wait": 2, "hot": 3, "avoid": 4}
DIST_BUCKET = 0.5
checks: list[tuple[str, bool, str]] = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


def order_ok(rows) -> tuple[bool, list]:
    """[{sym,tone,dist,win}] 이 매수 타이밍 순인지 — 상태 → 0.5% 묶음 → 승률 → 거리"""
    def key(r):
        near = r["dist"] if r["dist"] is not None else float("inf")
        bucket = float("inf") if near == float("inf") else near // DIST_BUCKET
        return (TONE_RANK.get(r["tone"], 2), bucket, -(r["win"] if r["win"] is not None else -1), near)
    return [key(r) for r in rows] == sorted(key(r) for r in rows), rows


JS_ROWS = """(grid) => Array.from(document.querySelectorAll(grid)).map((c) => {
  const sym = c.dataset.symbol;
  const st = (window.Data && window.Data.get(sym)) || null;
  const q = sym ? (window.Quantum && window.Quantum.items || []).find((i) => i.symbol === sym) : null;
  const it = q || st || {};
  const bt = it.backtest || {};
  const h21 = bt.h21 || {};
  return { sym: sym, tone: (it.status || {}).tone || c.dataset.tone || 'wait',
           dist: (it.support1 || {}).distPct == null ? null : Math.abs((it.support1 || {}).distPct),
           win: h21.winRate == null ? null : h21.winRate,
           line: (c.querySelector('.bt-line') || {}).textContent || '' };
})"""


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                            has_touch=True, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(LIVE, wait_until="networkidle")
        page.wait_for_timeout(2500)

        # ── 주식 탭 기본 정렬 ────────────────────────────────────────
        label = page.locator('#sortSeg button[data-sort="signal"]').inner_text().strip()
        check("주식 기본 정렬 버튼 = 매수 타이밍순", label == "매수 타이밍순", label)
        stocks = page.evaluate("""() => Array.from(document.querySelectorAll('.stock-card')).map((c) => {
          const sym = c.dataset.symbol, st = window.Data.get(sym), sw = window.Data.swingOf(sym);
          const sig = st && st.trend && st.trend.signal ? st.trend.signal : 'neutral';
          return { sym, sw: !!sw, sig,
                   win: sw && isFinite(sw.winRate) ? sw.winRate : (st && isFinite(st.signalWinRate) ? st.signalWinRate : -1),
                   swType: sw ? sw.type : '' };
        })""")
        g = [0 if (c["sw"] or c["sig"] == "buy") else (2 if c["sig"] == "sell" else 1) for c in stocks]
        check("주식 기본 정렬 = 스윙·매수 우위 → 관망 → 매도 우위", g == sorted(g),
              json.dumps([(c["sym"], gg) for c, gg in zip(stocks, g)][:10], ensure_ascii=False))
        pairs = [(a, b) for a, b in zip(stocks, stocks[1:])
                 if (0 if a["sw"] or a["sig"] == "buy" else 2 if a["sig"] == "sell" else 1)
                 == (0 if b["sw"] or b["sig"] == "buy" else 2 if b["sig"] == "sell" else 1)
                 and a["swType"] == b["swType"]]
        check("주식 같은 묶음 안 2년 승률 높은 순", all(a["win"] >= b["win"] for a, b in pairs),
              json.dumps([(a["sym"], a["win"], b["sym"], b["win"]) for a, b in pairs][:6], ensure_ascii=False))
        page.screenshot(path=os.path.join(SHOTS, "160-live-stock-default-sort.png"))

        # ── 코인 탭 기본 정렬 ────────────────────────────────────────
        page.click('.tab[data-tab="coin"]')
        page.wait_for_timeout(2500)
        clabel = page.locator('#coinSortSeg button[data-sort="signal"]').inner_text().strip()
        check("코인 기본 정렬 버튼 = 매수 타이밍순", clabel == "매수 타이밍순", clabel)
        coins = page.evaluate("""() => Array.from(document.querySelectorAll('.coin-card')).map((c) => ({
          sym: c.dataset.market, sw: !!c.querySelector('.swing-tag'),
          sig: (c.querySelector('.sig-badge.is-buy') ? 'buy' : c.querySelector('.sig-badge.is-sell') ? 'sell' : 'neutral') }))""")
        cg = [0 if (c["sw"] or c["sig"] == "buy") else (2 if c["sig"] == "sell" else 1) for c in coins]
        check("코인 기본 정렬 = 스윙·매수 우위 → 관망 → 매도 우위", cg == sorted(cg),
              json.dumps([(c["sym"], gg) for c, gg in zip(coins, cg)][:10], ensure_ascii=False))
        page.screenshot(path=os.path.join(SHOTS, "161-live-coin-default-sort.png"))

        # ── ⚛️ 양자주 ────────────────────────────────────────────────
        page.click("#tabQuantum")
        page.wait_for_selector("#qHoldGrid .qcard", timeout=20000)
        page.wait_for_timeout(1200)
        rows = []
        for grid in ("#qHoldGrid .qcard", "#qWatchGrid .qcard", "#qKrGrid .qcard"):
            part = page.evaluate(JS_ROWS, grid) if "qKrGrid" not in grid else page.evaluate(
                """() => Array.from(document.querySelectorAll('#qKrGrid .qcard')).map((c) => ({
                     sym: c.dataset.symbol, tone: c.dataset.tone, dist: null, win: null,
                     line: (c.querySelector('.bt-line') || {}).textContent || '' }))""")
            rows.append((grid, part))
        for grid, part in rows:
            if not part:
                continue
            if "qKrGrid" in grid:
                check("양자주 국내 카드 2년 저점 승률 줄", all("2년 저점 승률" in r["line"] for r in part),
                      json.dumps([r["line"][:40] for r in part], ensure_ascii=False))
                continue
            ok, detail = order_ok(part)
            check(f"양자주 {grid.split()[0]} 매수 타이밍 순", ok,
                  json.dumps([(r["sym"], r["tone"], r["dist"], r["win"]) for r in detail], ensure_ascii=False)[:400])
            check(f"양자주 {grid.split()[0]} 카드 2년 저점 승률 줄", all("2년 저점 승률" in r["line"] for r in part),
                  json.dumps([r["line"][:40] for r in part], ensure_ascii=False))
        first_q = page.evaluate("""() => Array.from(document.querySelectorAll('#quantumLayout .qcard')).map((c) => ({
             sym: c.dataset.symbol, line: (c.querySelector('.bt-line') || {}).textContent || '' }))""")
        print("   양자주 카드:", json.dumps(first_q[:4], ensure_ascii=False))
        page.screenshot(path=os.path.join(SHOTS, "162-live-quantum-sort.png"), full_page=False)

        # ── ⭐ 종수 관심종목 ────────────────────────────────────────
        page.click("#tabWatchlist")
        page.wait_for_selector("#wHoldGrid .qcard", timeout=20000)
        page.wait_for_timeout(1200)
        w_watch = page.evaluate("""() => Array.from(document.querySelectorAll('#wWatchGrid .qcard')).map((c) => {
          const sym = c.dataset.symbol;
          const it = (window.Watchlist.items || []).find((i) => i.symbol === sym) || {};
          const bt = it.backtest || {};
          return { sym: sym, tone: c.dataset.tone,
                   dist: (it.support1 || {}).distPct == null ? null : Math.abs((it.support1 || {}).distPct),
                   win: (bt.h21 || {}).winRate == null ? null : bt.h21.winRate,
                   line: (c.querySelector('.bt-line') || {}).textContent || '' };
        })""")
        check("관심종목 지켜보는 맨 위 = RKLB(buy)", w_watch and w_watch[0]["sym"] == "RKLB",
              json.dumps([r["sym"] for r in w_watch[:5]]))
        ok, detail = order_ok([{**r, "dist": r["dist"], "win": r["win"]} for r in w_watch])
        check("관심종목 카드 매수 타이밍 순", ok,
              json.dumps([(r["sym"], r["tone"], r["dist"], r["win"]) for r in w_watch], ensure_ascii=False)[:500])
        check("관심종목 카드 2년 저점 승률 줄", all("2년 저점 승률" in r["line"] for r in w_watch),
              json.dumps([r["line"][:40] for r in w_watch], ensure_ascii=False))
        print("   관심종목 카드:", json.dumps(w_watch[:5], ensure_ascii=False))
        page.screenshot(path=os.path.join(SHOTS, "163-live-watchlist-sort.png"), full_page=False)

        b.close()

    ok_n = sum(1 for _, o, _ in checks if o)
    print(f"\n{ok_n}/{len(checks)} 통과 — 스크린샷 {SHOTS}")
    return 0 if ok_n == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
