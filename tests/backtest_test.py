#!/usr/bin/env python3
"""
신호 백테스트(scripts/backtest.py) 단위 테스트

차트 신호 규칙(utils.js computeSignals)과 같은지, 매매 손익 계산·표본 판정이 맞는지 확인한다.
실행: python tests/backtest_test.py
"""
from __future__ import annotations

import json
import math
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import backtest  # noqa: E402
import curate  # noqa: E402
import fetch_stocks  # noqa: E402


def candles_from(prices):
    """종가 리스트 → 일봉 배열 (날짜는 연속된 하루)."""
    out = []
    for i, p in enumerate(prices):
        day = 1 + i
        out.append(
            {
                "t": f"2025-{1 + (day - 1) // 28:02d}-{1 + (day - 1) % 28:02d}",
                "o": p,
                "h": p,
                "l": p,
                "c": p,
                "v": 1000,
            }
        )
    return out


def wavy_then_rise():
    """완만한 등락(RSI가 과매수·과매도까지 안 감) 뒤 상승 전환하는 종가 경로."""
    prices = [100 + 3 * math.sin(i / 2.5) for i in range(60)]
    last = prices[-1]
    for i in range(1, 30):
        prices.append(last + 1.5 * i)
    return prices


def events_of(*events):
    """compute_signals 를 대신할 가짜 이벤트 목록. events: (index, type, close)."""
    out = []
    for idx, kind, close in events:
        out.append(
            {
                "index": idx,
                "time": f"2025-01-{idx + 1:02d}",
                "type": kind,
                "close": close,
                "reasons": ["테스트"],
                "rsi": 50.0,
                "ma5": close,
                "ma20": close,
            }
        )
    counts = {"buy": sum(1 for e in out if e["type"] == "buy"), "sell": sum(1 for e in out if e["type"] == "sell")}
    return {"events": out, "counts": counts, "minGap": backtest.SIGNAL_MIN_GAP, "bars": 60}


class SignalRuleTest(unittest.TestCase):
    """차트(computeSignals)와 같은 규칙으로 신호를 뽑는지."""

    def test_golden_cross_makes_buy_signal(self):
        # 완만한 등락 뒤 상승 전환 — 5일선이 20일선을 위로 뚫는 구간이 생긴다.
        prices = wavy_then_rise()
        sig = backtest.compute_signals(candles_from(prices))
        buys = [e for e in sig["events"] if e["type"] == "buy"]
        self.assertTrue(buys, "상승 전환 구간에서 매수 신호가 나와야 한다")
        self.assertTrue(
            any("5·20일 골든크로스" in e["reasons"] for e in buys),
            "5일선이 20일선을 뚫는 구간에서는 골든크로스 매수 신호가 나온다",
        )
        # 신호는 20일선 계산이 가능한 뒤(20봉 이후)에만 나온다.
        self.assertGreaterEqual(buys[0]["index"], 20)

    def test_dead_cross_makes_sell_signal(self):
        sig = backtest.compute_signals(candles_from(wavy_then_rise()))
        sells = [e for e in sig["events"] if e["type"] == "sell"]
        self.assertTrue(sells, "하락 전환 구간에서 매도 신호가 나와야 한다")
        self.assertTrue(
            any("5·20일 데드크로스" in e["reasons"] for e in sells),
            "5일선이 20일선을 이탈하는 구간에서는 데드크로스 매도 신호가 나온다",
        )

    def test_min_gap_breaks_repeats(self):
        # 짧은 주기의 등락을 반복해 같은 방향 신호가 잦게 나오는 데이터
        prices = []
        base = 100.0
        for _ in range(12):
            prices += [base, base * 1.06, base * 1.02, base * 0.97, base * 1.01]
            base *= 0.99
        sig = backtest.compute_signals(candles_from(prices))
        last = {}
        for ev in sig["events"]:
            prev = last.get(ev["type"])
            if prev is not None:
                self.assertGreaterEqual(ev["index"] - prev, backtest.SIGNAL_MIN_GAP)
            last[ev["type"]] = ev["index"]

    def test_short_history_has_no_events(self):
        sig = backtest.compute_signals(candles_from([100, 101, 102]))
        self.assertEqual(sig["events"], [])
        bt = backtest.backtest_signals(candles_from([100, 101, 102]))
        self.assertEqual(bt["trades"], 0)
        self.assertFalse(bt["enough"])
        self.assertIsNone(bt["winRate"])


class TradeMathTest(unittest.TestCase):
    """신호 이벤트 → 매매 손익 계산."""

    def run_with(self, *events, bars=60):
        prices = [100.0] * bars
        with mock.patch.object(backtest, "compute_signals", return_value=events_of(*events)):
            return backtest.backtest_signals(candles_from(prices))

    def test_win_rate_and_average(self):
        # +10%, -5%, +20% 세 번의 완결 매매
        bt = self.run_with(
            (5, "buy", 100.0), (10, "sell", 110.0),
            (15, "buy", 100.0), (20, "sell", 95.0),
            (25, "buy", 100.0), (30, "sell", 120.0),
        )
        self.assertEqual(bt["trades"], 3)
        self.assertEqual(bt["wins"], 2)
        self.assertEqual(bt["winRate"], 66.7)
        self.assertEqual(bt["avgReturn"], 8.33)          # (10 - 5 + 20) / 3
        self.assertEqual(bt["best"], 20.0)
        self.assertEqual(bt["worst"], -5.0)
        self.assertEqual(bt["avgDays"], 5.0)
        self.assertTrue(bt["enough"])
        # 복리 누적: 1.1 * 0.95 * 1.2 - 1 = 25.4%
        self.assertAlmostEqual(bt["totalReturn"], 25.4, places=2)

    def test_losing_setups_are_not_counted_as_trades(self):
        # 매도 신호가 먼저 나오거나(보유 없음) 같은 방향이 겹치면 매매로 세지 않는다.
        bt = self.run_with(
            (3, "sell", 100.0),
            (5, "buy", 100.0),
            (7, "buy", 105.0),
            (10, "sell", 110.0),
        )
        self.assertEqual(bt["trades"], 1)
        self.assertEqual(bt["avgReturn"], 10.0)

    def test_open_position_is_separate_from_completed_trades(self):
        prices = [100.0] * 60
        prices[40] = 100.0
        # 마지막 봉 종가를 올려 평가 수익률을 확인한다
        data = candles_from(prices)
        data[-1]["c"] = 108.0
        with mock.patch.object(backtest, "compute_signals", return_value=events_of((30, "buy", 100.0))):
            bt = backtest.backtest_signals(data)
        self.assertEqual(bt["trades"], 0)
        self.assertFalse(bt["enough"])
        self.assertIsNotNone(bt["open"])
        self.assertEqual(bt["open"]["since"], "2025-01-31")
        self.assertEqual(bt["open"]["return"], 8.0)
        self.assertEqual(bt["open"]["days"], 29)

    def test_sample_threshold(self):
        two = self.run_with((5, "buy", 100.0), (9, "sell", 110.0), (15, "buy", 100.0), (19, "sell", 90.0))
        self.assertEqual(two["trades"], 2)
        self.assertFalse(two["enough"])
        self.assertEqual(two["minTrades"], 3)
        three = self.run_with(
            (5, "buy", 100.0), (9, "sell", 110.0),
            (15, "buy", 100.0), (19, "sell", 90.0),
            (25, "buy", 100.0), (29, "sell", 105.0),
        )
        self.assertTrue(three["enough"])

    def test_window_and_counts(self):
        bt = self.run_with((5, "buy", 100.0), (10, "sell", 110.0), (20, "buy", 100.0), bars=45)
        self.assertEqual(bt["bars"], 45)
        self.assertEqual(bt["buySignals"], 2)
        self.assertEqual(bt["sellSignals"], 1)
        self.assertEqual(bt["from"], "2025-01-01")
        self.assertEqual(bt["to"], "2025-02-17")
        self.assertEqual(len(bt["recentTrades"]), 1)


class SummaryFieldTest(unittest.TestCase):
    """index.json 요약에 봇이 읽을 평면 필드가 들어가는지."""

    def test_summary_fields_names(self):
        bt = {
            "trades": 6, "winRate": 66.7, "avgReturn": 4.2, "totalReturn": 27.9, "enough": True,
            "recentTrades": [{"return": 1.0}],
        }
        fields = backtest.summary_fields(bt)
        self.assertEqual(fields["signalTrades"], 6)
        self.assertEqual(fields["signalWinRate"], 66.7)
        self.assertEqual(fields["signalAvgReturn"], 4.2)
        self.assertEqual(fields["signalTotalReturn"], 27.9)
        self.assertTrue(fields["signalEnough"])
        self.assertEqual(fields["signalBacktest"]["trades"], 6)
        self.assertEqual(fields["signalBacktest"]["winRate"], 66.7)
        # index.json 은 가볍게 — 매매 내역은 상세 파일에만 남긴다.
        self.assertNotIn("recentTrades", fields["signalBacktest"])
        self.assertEqual(backtest.summary_fields(None), {})

    def test_fetch_summarize_includes_backtest(self):
        stock = {
            "symbol": "TEST",
            "name": "테스트",
            "market": "US",
            "candles": candles_from([100 + (i % 7) * 3 for i in range(120)]),
        }
        out = fetch_stocks.summarize(stock)
        self.assertIn("signalBacktest", out)
        self.assertIn("signalTrades", out)
        self.assertIn("signalWinRate", out)
        # 신호 백테스트는 차트 클로즈만으로 계산되므로 bars 수가 일봉 수와 같다.
        self.assertEqual(out["signalBacktest"]["bars"], 120)


class RealDataTest(unittest.TestCase):
    """저장된 실제 일봉으로 계산이 끝까지 도는지(데이터 파일이 있을 때만)."""

    def test_aapl_backtest(self):
        path = os.path.join(ROOT, "public", "data", "s", "AAPL.json")
        if not os.path.exists(path):
            self.skipTest("AAPL.json 없음")
        with open(path, encoding="utf-8") as f:
            stock = json.load(f)
        bt = backtest.backtest_signals(stock["candles"])
        self.assertGreaterEqual(bt["bars"], 200)
        self.assertGreater(bt["trades"], 0)
        self.assertIsNotNone(bt["winRate"])
        self.assertTrue(0 <= bt["winRate"] <= 100)
        self.assertLessEqual(bt["worst"], bt["avgReturn"])
        self.assertLessEqual(bt["avgReturn"], bt["best"])
        # index.json 요약에도 같은 값이 들어가 있어야 한다.
        index_path = os.path.join(ROOT, "public", "data", "index.json")
        with open(index_path, encoding="utf-8") as f:
            index = json.load(f)
        item = next((i for i in index["items"] if i["symbol"] == "AAPL"), None)
        self.assertIsNotNone(item)
        self.assertEqual(item["signalTrades"], bt["trades"])
        self.assertEqual(item["signalWinRate"], bt["winRate"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
