#!/usr/bin/env python3
"""스윙 추천(scripts/swing.py) 단위 테스트 — 네트워크 없이 돈다.

실행:
    python tests/swing_test.py
    (또는) python -m unittest discover -s tests -p 'swing_test.py'
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import swing  # noqa: E402


def candles(prices, market="KR"):
    currency = "KRW" if market == "KR" else "USD"
    return [
        {"t": f"2026-01-{i + 1:02d}", "o": p, "h": p, "l": p, "c": p, "v": 1000, "currency": currency}
        for i, p in enumerate(prices)
    ]


def zigzag(n=90, start=100.0, drift=0.004, amp=1.6):
    """완만한 상승 추세 + 잔물결 (curate_test 와 같은 모양)."""
    return [round(start * (1 + drift * i) + (amp if i % 3 else -amp), 3) for i in range(n)]


def stock(prices, *, symbol="005930.KS", market="KR", name="테스트종목",
          win_rate=50.0, total_return=20.0, enough=True, trades=6):
    return {
        "symbol": symbol,
        "name": name,
        "market": market,
        "currency": "KRW" if market == "KR" else "USD",
        "candles": candles(prices, market),
        "signalBacktest": {
            "winRate": win_rate,
            "totalReturn": total_return,
            "enough": enough,
            "trades": trades,
        },
    }


def dip_last(prices, factor, count=3):
    return prices[:-count] + [round(p * factor, 3) for p in prices[-count:]]


class EligibilityTest(unittest.TestCase):
    def test_short_swing_at_ma5_pullback(self):
        ev = swing.evaluate(stock(zigzag()), "005930.KS")
        self.assertEqual(ev["kind"], swing.SHORT, ev)
        self.assertIsNone(ev["skip"])
        self.assertIn("5일선", ev["entryBasis"])
        self.assertIn("승률", ev["reason"])
        # 손절선 < 매수 구간, 손실 폭 양수
        self.assertLess(ev["stop"], ev["entryLow"])
        self.assertLessEqual(ev["entryLow"], ev["entryHigh"])
        self.assertGreater(ev["riskPct"], 0)
        # 원화 가격은 정수
        for key in ("entryLow", "entryHigh", "stop"):
            self.assertEqual(float(ev[key]), int(ev[key]), key)

    def test_mid_swing_when_price_sits_on_ma20(self):
        prices = dip_last(zigzag(), 0.97)      # 5일선 아래로 눌리며 20일선에 붙음
        ev = swing.evaluate(stock(prices), "005930.KS")
        self.assertEqual(ev["kind"], swing.MID, ev)
        self.assertIn("20일선", ev["entryBasis"])
        self.assertLess(ev["stop"], ev["entryLow"])

    def test_overheat_is_rejected(self):
        ev = swing.evaluate(stock([100 + i for i in range(90)]), "005930.KS")
        self.assertIsNone(ev["kind"])
        self.assertIn("과열", ev["skip"])

    def test_low_backtest_win_rate_is_rejected(self):
        ev = swing.evaluate(stock(zigzag(), win_rate=25.0), "005930.KS")
        self.assertIsNone(ev["kind"])
        self.assertIn("승률", ev["skip"])

    def test_negative_total_return_is_rejected(self):
        ev = swing.evaluate(stock(zigzag(), total_return=-6.9), "005930.KS")
        self.assertIsNone(ev["kind"])
        self.assertIn("누적", ev["skip"])

    def test_small_sample_does_not_block(self):
        """표본이 부족(signalEnough False)하면 승률·누적 필터는 적용하지 않는다."""
        ev = swing.evaluate(stock(zigzag(), win_rate=0.0, total_return=-50.0, enough=False, trades=1), "005930.KS")
        self.assertEqual(ev["kind"], swing.SHORT, ev)

    def test_neutral_signal_is_rejected(self):
        # 하락 추세 → 매수 우위 아님
        ev = swing.evaluate(stock(zigzag(drift=-0.004)), "005930.KS")
        self.assertIsNone(ev["kind"])
        self.assertTrue(ev["skip"])

    def test_etf_is_rejected(self):
        ev = swing.evaluate(stock(zigzag(), symbol="069500.KS", name="KODEX 200"), "069500.KS")
        self.assertIsNone(ev["kind"])
        self.assertIn("ETF", ev["skip"])
        self.assertTrue(swing.is_etf("Schwab U.S. Dividend Equity ETF"))
        self.assertFalse(swing.is_etf("삼성전자"))

    def test_short_history_is_skipped(self):
        ev = swing.evaluate(stock([100 + i for i in range(30)]), "005930.KS")
        self.assertIsNone(ev["kind"])
        self.assertIn("60일선", ev["skip"])

    def test_no_candles_returns_skip_not_pick(self):
        ev = swing.evaluate({"symbol": "X"})
        self.assertIsNone(ev["kind"])
        self.assertIn("일봉", ev["skip"])
        self.assertIsNone(swing.evaluate(None))

    def test_too_extended_is_not_recommended(self):
        """5일선에서 크게 떨어진(눌림이 아닌) 종목은 단기 추천이 아니다."""
        prices = zigzag()[:-1] + [round(zigzag()[-1] * 1.12, 3)]
        ev = swing.evaluate(stock(prices), "005930.KS")
        self.assertIsNone(ev["kind"])
        self.assertTrue(ev["skip"])

    def test_us_prices_keep_decimals(self):
        ev = swing.evaluate(stock(zigzag(start=50.0), symbol="PLTR", market="US", name="Palantir"), "PLTR")
        self.assertEqual(ev["kind"], swing.SHORT, ev)
        self.assertNotEqual(float(ev["stop"]), int(ev["stop"]))


class PickTest(unittest.TestCase):
    def ev(self, symbol, kind, market="KR", win_rate=50.0, momentum=10.0, d=1.0, score=2):
        key = "d5" if kind == swing.SHORT else "d20"
        return {
            "symbol": symbol,
            "name": symbol,
            "market": market,
            "kind": kind,
            "winRate": win_rate,
            "momentum20": momentum,
            key: d,
            "score": score,
            "reason": "테스트",
        }

    def test_caps_per_market(self):
        evs = {}
        for i in range(20):
            evs[f"K{i}"] = self.ev(f"K{i}", swing.SHORT, win_rate=30 + i)
        for i in range(6):
            evs[f"M{i}"] = self.ev(f"M{i}", swing.MID, win_rate=30 + i)
        for i in range(14):
            evs[f"U{i}"] = self.ev(f"U{i}", swing.SHORT, market="US", win_rate=40 + i)
        res = swing.pick(evs)
        kr_short = res["byMarket"]["KR"][swing.SHORT]
        kr_mid = res["byMarket"]["KR"][swing.MID]
        us_short = res["byMarket"]["US"][swing.SHORT]
        # 국내 12 · 미국 10 — 2026-12-08 사용자 요청으로 넓힌 상한
        self.assertEqual(len(kr_short) + len(kr_mid), swing.MAX_PER_MARKET["KR"])
        self.assertEqual(len(us_short), swing.MAX_PER_MARKET["US"])
        # 국내는 단기·중기를 함께 남긴다(중기 승률이 낮아도 한 자리 보장)
        self.assertTrue(kr_short and kr_mid, res["byMarket"]["KR"])
        # 승률이 높은 쪽이 남는다
        self.assertIn("K19", kr_short)
        self.assertNotIn("K0", kr_short)
        # 미국은 승률 상위 10개만
        self.assertIn("U13", us_short)
        self.assertNotIn("U0", us_short)

    def test_market_cap_fills_with_best_scores(self):
        """상한을 넘는 후보는 점수 순으로 잘리고, 후보가 적으면 상한 미만으로 끝난다."""
        evs = {f"K{i}": self.ev(f"K{i}", swing.SHORT, win_rate=40 + i) for i in range(3)}
        res = swing.pick(evs)
        self.assertEqual(res["byMarket"]["KR"][swing.SHORT], ["K2", "K1", "K0"])
        self.assertNotIn("US", res["byMarket"])

    def test_ineligible_are_not_picked(self):
        evs = {
            "A": {**self.ev("A", swing.SHORT), "kind": None, "skip": "이유"},
            "B": self.ev("B", swing.SHORT),
        }
        res = swing.pick(evs)
        self.assertEqual(list(res["picks"]), ["B"])


class ApplyTest(unittest.TestCase):
    def test_apply_sets_swing_and_skip(self):
        evs = {
            "005930.KS": {**swing.evaluate(stock(zigzag()), "005930.KS")},
            "000660.KS": {**swing.evaluate(stock(zigzag(drift=-0.004), symbol="000660.KS"), "000660.KS")},
        }
        items = [
            {"symbol": "005930.KS", "name": "삼성전자"},
            {"symbol": "000660.KS", "name": "SK하이닉스"},
            {"symbol": "UNKNOWN", "name": "이번에 못 받은 종목", "swing": {"type": "short", "label": "단기 스윙"}},
        ]
        res = swing.apply(items, evs)
        self.assertIn("swing", items[0])
        self.assertEqual(items[0]["swing"]["type"], swing.SHORT)
        self.assertEqual(items[0]["swing"]["label"], "단기 스윙")
        self.assertEqual(items[0]["swing"]["period"], "며칠~2주")
        self.assertNotIn("swingSkip", items[0])
        self.assertNotIn("swing", items[1])
        self.assertTrue(items[1]["swingSkip"])
        # 평가가 없는 종목은 예전 값을 그대로 둔다
        self.assertEqual(items[2]["swing"]["type"], "short")
        self.assertEqual(len(res["picks"]), 1)

    def test_apply_drops_stale_swing_when_no_longer_recommended(self):
        ev = swing.evaluate(stock(zigzag(drift=-0.004)), "005930.KS")
        items = [{"symbol": "005930.KS", "swing": {"type": "short"}}]
        swing.apply(items, {"005930.KS": ev})
        self.assertNotIn("swing", items[0])
        self.assertTrue(items[0]["swingSkip"])

    def test_meta_counts(self):
        evs = {
            "A": {**swing.evaluate(stock(zigzag()), "005930.KS"), "symbol": "A"},
            "B": {**swing.evaluate(stock(dip_last(zigzag(), 0.97)), "005930.KS"), "symbol": "B"},
        }
        res = swing.pick(evs)
        meta = swing.meta(res, "2026-12-05T10:00:00+09:00")
        self.assertEqual(meta["count"], 2)
        self.assertEqual(meta["shortCount"], 1)
        self.assertEqual(meta["midCount"], 1)
        self.assertEqual(meta["updatedAt"], "2026-12-05T10:00:00+09:00")
        self.assertIn("5일선", meta["rule"])
        self.assertEqual(meta["markets"]["KR"][swing.SHORT], ["A"])

    def test_summary_text_lists_markets(self):
        evs = {"A": {**swing.evaluate(stock(zigzag()), "005930.KS"), "symbol": "A"}}
        text = swing.summary(swing.pick(evs), evs)
        self.assertIn("국내", text)
        self.assertIn("미국", text)
        self.assertIn("A", text)


class LiveDataTest(unittest.TestCase):
    """저장된 라이브 데이터로 실제 선별이 도는지(파일이 있을 때만)."""

    def test_live_index_swing_consistency(self):
        import json

        index_path = os.path.join(ROOT, "public", "data", "index.json")
        if not os.path.exists(index_path):
            self.skipTest("index.json 없음")
        with open(index_path, encoding="utf-8") as f:
            index = json.load(f)
        if "swing" not in index:
            self.skipTest("아직 스윙 추천이 없는 index.json")
        picked = [i for i in index["items"] if i.get("swing")]
        self.assertTrue(picked, "스윙 추천 종목이 하나도 없습니다")
        self.assertEqual(len(picked), index["swing"]["count"])
        for item in picked:
            sw = item["swing"]
            self.assertIn(sw["type"], (swing.SHORT, swing.MID))
            self.assertTrue(sw["reason"])
            self.assertIsNotNone(sw["entryLow"])
            self.assertIsNotNone(sw["stop"])
            self.assertLess(sw["stop"], sw["entryHigh"])
        for item in index["items"]:
            if item.get("swing"):
                continue
            self.assertTrue(item.get("swingSkip"), f"{item['symbol']} 비추천 사유 없음")


if __name__ == "__main__":
    unittest.main(verbosity=2)
