#!/usr/bin/env python3
"""빗썸·업비트 통합 코인 선별/스윙 단위 테스트 — 네트워크 없이 돈다.

대상
  scripts/fetch_coins.py  build_candidates()  — 공통 마켓·스테이블·유의 제외·합산 거래대금
  scripts/coin_swing.py   evaluate()/pick()   — 코인용 단기·중기 판정과 상한

실행:
    python tests/coin_universe_test.py
    (또는) python -m pytest tests/coin_universe_test.py
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import coin_swing  # noqa: E402
import fetch_coins  # noqa: E402


def candles(prices):
    return [
        {"t": f"D{i:04d}", "o": p, "h": p, "l": p, "c": p, "v": 1000}
        for i, p in enumerate(prices)
    ]


def wave(n=120, start=1000.0, drift=0.0035, amp=0.012):
    """완만한 상승 추세 + 하루걸러 오르내림 — RSI 가 중립(50~65)에 머무는 모양."""
    out = []
    p = start
    for i in range(n):
        p *= 1 + drift + (amp if i % 2 == 0 else -amp * 1.05)
        out.append(round(p, 4))
    return out


def zigzag(n=120, start=1000.0, **kw):
    return wave(n=n, start=start, **kw)


def dip_last(prices, factor, count=3):
    return prices[:-count] + [round(p * factor, 4) for p in prices[-count:]]


def coin(prices, *, market="KRW-TEST", name="테스트코인", symbol="TEST",
         win_rate=50.0, total_return=20.0, enough=True, trades=6):
    return {
        "market": market,
        "symbol": symbol,
        "name": name,
        "candles": candles(prices),
        "signalBacktest": {
            "winRate": win_rate,
            "totalReturn": total_return,
            "enough": enough,
            "trades": trades,
        },
    }


# --------------------------------------------------------------------------- #
# 선별 (공통 상장 · 제외 조건 · 합산 거래대금)
# --------------------------------------------------------------------------- #
def ticker(value, rate=0.01):
    return {"acc_trade_price_24h": value, "signed_change_rate": rate, "trade_price": 1000}


class UniverseTest(unittest.TestCase):
    def setUp(self):
        self.bt = {
            "KRW-AAA": {"market": "KRW-AAA", "symbol": "AAA", "name": "에이", "nameEn": "A"},
            "KRW-BBB": {"market": "KRW-BBB", "symbol": "BBB", "name": "비", "nameEn": "B"},
            "KRW-USDT": {"market": "KRW-USDT", "symbol": "USDT", "name": "테더", "nameEn": "Tether"},
            "KRW-ONLYBT": {"market": "KRW-ONLYBT", "symbol": "ONLYBT", "name": "빗썸만", "nameEn": "OnlyB"},
        }
        self.up = {
            "KRW-AAA": {"market": "KRW-AAA", "symbol": "AAA", "name": "에이", "warning": False, "caution": False},
            "KRW-BBB": {"market": "KRW-BBB", "symbol": "BBB", "name": "비", "warning": False, "caution": False},
            "KRW-USDT": {"market": "KRW-USDT", "symbol": "USDT", "name": "테더", "warning": False, "caution": False},
            "KRW-UPT": {"market": "KRW-UPT", "symbol": "UPT", "name": "업비트만", "warning": False, "caution": False},
        }
        self.bt_t = {m: ticker(1e9) for m in self.bt}
        self.up_t = {m: ticker(2e9) for m in self.up}

    def test_only_common_markets(self):
        common, rows, _ = fetch_coins.build_candidates(
            self.bt, self.up, {}, self.bt_t, self.up_t)
        self.assertEqual(common, ["KRW-AAA", "KRW-BBB", "KRW-USDT"])
        self.assertEqual({r["market"] for r in rows}, {"KRW-AAA", "KRW-BBB"})  # 테더 제외

    def test_stablecoin_excluded(self):
        _, _, excluded = fetch_coins.build_candidates(self.bt, self.up, {}, self.bt_t, self.up_t)
        self.assertIn("KRW-USDT", excluded["stablecoin"])

    def test_upbit_warning_and_caution_excluded(self):
        up = dict(self.up)
        up["KRW-AAA"] = {**up["KRW-AAA"], "warning": True}
        up["KRW-BBB"] = {**up["KRW-BBB"], "caution": True}
        _, rows, excluded = fetch_coins.build_candidates(self.bt, up, {}, self.bt_t, self.up_t)
        self.assertEqual(rows, [])
        self.assertIn("KRW-AAA", excluded["upbitWarning"])
        self.assertIn("KRW-BBB", excluded["upbitCaution"])

    def test_bithumb_warning_excluded(self):
        _, rows, excluded = fetch_coins.build_candidates(
            self.bt, self.up, {"KRW-AAA": {"CAUTION"}}, self.bt_t, self.up_t)
        self.assertEqual({r["market"] for r in rows}, {"KRW-BBB"})
        self.assertIn("KRW-AAA", excluded["bithumbWarning"])

    def test_combined_trade_value_and_rank(self):
        bt_t = {"KRW-AAA": ticker(1e9), "KRW-BBB": ticker(5e9)}
        up_t = {"KRW-AAA": ticker(9e9), "KRW-BBB": ticker(1e9)}
        _, rows, _ = fetch_coins.build_candidates(self.bt, self.up, {}, bt_t, up_t)
        self.assertEqual([r["market"] for r in rows], ["KRW-AAA", "KRW-BBB"])
        self.assertEqual(rows[0]["tradeValue24h"], 1e10)
        self.assertEqual(rows[0]["bithumbTradeValue24h"], 1e9)
        self.assertEqual(rows[0]["upbitTradeValue24h"], 9e9)
        self.assertEqual(rows[0]["bithumbSharePct"], 10.0)
        self.assertEqual(rows[0]["upbitSharePct"], 90.0)

    def test_missing_ticker_is_excluded(self):
        bt_t = {"KRW-AAA": ticker(1e9)}
        up_t = {"KRW-AAA": ticker(1e9)}
        _, rows, excluded = fetch_coins.build_candidates(self.bt, self.up, {}, bt_t, up_t)
        self.assertEqual([r["market"] for r in rows], ["KRW-AAA"])
        self.assertIn("KRW-BBB", excluded["noTicker"])


# --------------------------------------------------------------------------- #
# 코인 스윙 판정
# --------------------------------------------------------------------------- #
class CoinSwingTest(unittest.TestCase):
    def test_short_swing_at_ma5_pullback(self):
        ev = coin_swing.evaluate(coin(zigzag()), "KRW-TEST")
        self.assertEqual(ev["kind"], coin_swing.SHORT, ev)
        self.assertIn("5일선", ev["entryBasis"])
        self.assertLess(ev["stop"], ev["entryLow"])
        self.assertLessEqual(ev["entryLow"], ev["entryHigh"])

    def test_mid_swing_on_ma20(self):
        ev = coin_swing.evaluate(coin(dip_last(zigzag(), 0.965)), "KRW-TEST")
        self.assertEqual(ev["kind"], coin_swing.MID, ev)
        self.assertIn("20일선", ev["entryBasis"])

    def test_below_ma60_is_rejected(self):
        base = zigzag()
        prices = base[:-20] + [round(p * 0.7, 4) for p in base[-20:]]
        ev = coin_swing.evaluate(coin(prices), "KRW-TEST")
        self.assertIsNone(ev["kind"])
        self.assertIn("60일선", ev["skip"])

    def test_overheat_is_rejected(self):
        ev = coin_swing.evaluate(coin([1000 + i * 10 for i in range(120)]), "KRW-TEST")
        self.assertIsNone(ev["kind"])
        self.assertIn("과열", ev["skip"])

    def test_low_win_rate_is_rejected(self):
        ev = coin_swing.evaluate(coin(zigzag(), win_rate=10.0, total_return=-5.0), "KRW-TEST")
        self.assertIsNone(ev["kind"])
        self.assertIn("승률", ev["skip"])

    def test_small_sample_does_not_block(self):
        ev = coin_swing.evaluate(coin(zigzag(), win_rate=10.0, total_return=-5.0, enough=False), "KRW-TEST")
        self.assertEqual(ev["kind"], coin_swing.SHORT, ev)

    def test_pick_caps_and_keeps_both_kinds(self):
        evs = {}
        for i in range(30):
            ev = coin_swing.evaluate(coin(zigzag(start=1000 + i), market=f"KRW-T{i}"), f"KRW-T{i}")
            ev["symbol"] = f"T{i}"
            evs[ev["symbol"]] = ev
        res = coin_swing.pick(evs)
        self.assertLessEqual(res["count"], coin_swing.COIN_MAX_PICKS)
        self.assertGreaterEqual(res["shortCount"] + res["midCount"], 1)

    def test_payload_fields(self):
        ev = coin_swing.evaluate(coin(zigzag()), "KRW-TEST")
        p = coin_swing.payload(ev)
        for key in ("type", "label", "period", "reason", "entryLow", "entryHigh", "stop", "stopBasis", "winRate"):
            self.assertIn(key, p)


if __name__ == "__main__":
    unittest.main(verbosity=2)
