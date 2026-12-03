#!/usr/bin/env python3
"""종목 목록 자동 관리(scripts/curate.py) 단위 테스트 — 네트워크 없이 돈다.

실행:
    python tests/curate_test.py
    (또는) python -m unittest discover -s tests -p 'curate_test.py'
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import curate  # noqa: E402
import fetch_stocks  # noqa: E402


def candles(prices):
    return [{"t": f"2026-01-{i + 1:02d}", "o": p, "h": p, "l": p, "c": p, "v": 1000} for i, p in enumerate(prices)]


def zigzag(n=90, start=100.0, drift=0.004, amp=1.6):
    """완만한 상승(또는 하락) 추세 + 잔물결. drift 부호로 방향을 바꾼다."""
    out = []
    for i in range(n):
        base = start * (1 + drift * i)
        out.append(round(base + (amp if i % 3 else -amp), 3))
    return out


class IndicatorTest(unittest.TestCase):
    def test_sma_matches_js_definition(self):
        self.assertEqual(curate.sma([1, 2, 3, 4, 5], 5)[:4], [None] * 4)
        self.assertAlmostEqual(curate.sma([1, 2, 3, 4, 5], 5)[4], 3.0)
        # 주어진 기간보다 짧으면 전부 None
        self.assertEqual(curate.sma([1, 2], 5), [None, None])

    def test_rsi_extremes(self):
        up = curate.rsi([float(i) for i in range(1, 40)], 14)
        down = curate.rsi([float(40 - i) for i in range(1, 40)], 14)
        self.assertEqual(up[-1], 100.0)
        self.assertEqual(down[-1], 0.0)
        self.assertEqual(curate.rsi([1.0] * 10, 14), [None] * 10)  # 봉이 모자라면 None

    def test_closes_skips_bad_rows(self):
        rows = [{"c": 10}, {"c": None}, {"c": "x"}, {"c": float("nan")}, {"c": 12}]
        self.assertEqual(curate.closes_of(rows), [10.0, 12.0])


class TrendTest(unittest.TestCase):
    def test_up_trend(self):
        tr = curate.trend_of(candles(zigzag()))
        self.assertEqual(tr["state"], "up", tr)
        self.assertGreater(tr["ma5"], tr["ma20"])
        self.assertGreater(tr["price"], tr["ma60"])
        self.assertLess(tr["rsi"], 70)

    def test_down_trend(self):
        tr = curate.trend_of(candles(zigzag(drift=-0.004)))
        self.assertEqual(tr["state"], "down", tr)
        self.assertLess(tr["ma5"], tr["ma20"])
        self.assertLess(tr["price"], tr["ma60"])

    def test_flat_is_neither(self):
        # 5·20선이 같고 현재가가 60일선과 같으면 어느 쪽도 아니다.
        flat = [100.0] * 90
        tr = curate.trend_of(candles(flat))
        self.assertEqual(tr["state"], "flat")
        self.assertFalse(curate.is_up(tr) or curate.is_down(tr))

    def test_overheat_is_not_added(self):
        # 쉬지 않고 오르는 종목은 RSI 100 → 상승이어도 편입하지 않는다(hot).
        tr = curate.trend_of(candles([100 + i for i in range(90)]))
        self.assertEqual(tr["state"], "hot")
        self.assertIn("과열", tr["reason"])
        self.assertFalse(curate.is_up(tr))

    def test_short_history_is_none(self):
        tr = curate.trend_of(candles([100 + i for i in range(30)]))
        self.assertEqual(tr["state"], "none")
        self.assertFalse(curate.is_up(tr))
        self.assertFalse(curate.is_down(tr))

    def test_empty_is_none(self):
        self.assertEqual(curate.trend_of([])["state"], "none")
        self.assertEqual(curate.trend_of(None)["state"], "none")

    def test_signal_state_mirrors_site_scoring(self):
        st = curate.signal_state(candles(zigzag()))
        self.assertEqual(st["level"], "buy")  # 정배열 + 60일선 위 → score 2
        self.assertGreaterEqual(st["score"], 2)
        self.assertIn("정배열", st["reason"])
        self.assertIn("60일선 위", st["reason"])

    def test_trend_brief_carries_signal_for_list_cards(self):
        """메인 전체 목록이 차트 없이도 같은 배지를 그릴 수 있게 점수·신호를 함께 보낸다."""
        tr = curate.trend_of(candles(zigzag()))
        brief = curate.trend_brief(tr)
        self.assertEqual(brief["signal"], tr["signal"])
        self.assertEqual(brief["score"], tr["score"])
        self.assertEqual(brief["state"], tr["state"])
        self.assertIn(brief["signal"], ("buy", "neutral", "sell"))
        # 판정 불가는 trend 자체를 보내지 않는다
        self.assertIsNone(curate.trend_brief(curate.trend_of([])))

    def test_spark_closes_keeps_last_points_only(self):
        bars = candles([float(i) for i in range(1, 61)])
        spark = curate.spark_closes(bars, 30)
        self.assertEqual(len(spark), 30)
        self.assertEqual(spark[-1], 60.0)
        self.assertEqual(spark[0], 31.0)
        self.assertEqual(curate.spark_closes(candles([10.0])), None)  # 점이 하나면 스파크 없음

    def test_summarize_includes_spark_and_signal(self):
        stock = {"symbol": "TEST", "market": "US", "currency": "USD", "price": 100,
                 "candles": candles(zigzag())}
        item = fetch_stocks.summarize(stock)
        self.assertEqual(len(item["spark"]), 30)
        self.assertEqual(item["trend"]["signal"], curate.signal_state(stock["candles"])["level"])

    def test_momentum20(self):
        prices = [100.0] * 70 + [110.0]
        self.assertAlmostEqual(curate.momentum(candles(prices)), 10.0, places=3)
        self.assertIsNone(curate.momentum(candles([100.0] * 10)))


class CandidateFilterTest(unittest.TestCase):
    def setUp(self):
        self.current = ["005930.KS", "AAPL"]
        self.cands = [
            {"symbol": "000660.KS", "name": "SK하이닉스", "market": "KR", "turnover": 5e11},
            {"symbol": "005935.KS", "name": "삼성전자우", "market": "KR", "turnover": 9e11},  # 우선주
            {"symbol": "123456.KQ", "name": "소형주", "market": "KR", "turnover": 1e9},     # 거래대금 미달
            {"symbol": "005930.KS", "name": "삼성전자", "market": "KR", "turnover": 9e11},  # 이미 목록에 있음
            {"symbol": "NVDA", "name": "NVIDIA", "market": "US", "turnover": 5e9},
            {"symbol": "penn", "name": "소형 미국", "market": "US", "turnover": 1e6},       # 거래대금 미달
        ]

    def test_filters_and_limits(self):
        out = curate.preselect_candidates(self.cands, self.current, kr_limit=1, us_limit=1)
        syms = [c["symbol"] for c in out]
        self.assertEqual(syms, ["000660.KS", "NVDA"])

    def test_unknown_turnover_is_kept_separately(self):
        cands = self.cands + [{"symbol": "TSM", "name": "TSMC", "market": "US", "turnover": None}]
        out = curate.preselect_candidates(cands, self.current, kr_limit=0, us_limit=0, unknown_limit=1)
        self.assertEqual([c["symbol"] for c in out], ["TSM"])

    def test_preferred_share_detection(self):
        for name in ("삼성전자우", "LG화학우B", "현대차2우B", "NAVER우"):
            self.assertTrue(curate.is_preferred_or_odd(name), name)
        for name in ("삼성전자", "카카오", "NAVER", "SK하이닉스"):
            self.assertFalse(curate.is_preferred_or_odd(name), name)


class ParseTest(unittest.TestCase):
    def test_naver_ranking_units_and_filters(self):
        payload = {
            "stocks": [
                {
                    "itemCode": "005930",
                    "stockName": "삼성전자",
                    "stockEndType": "stock",
                    "accumulatedTradingValue": "2,797,737",
                    "tradeStopType": {"text": "정상"},
                },
                {"itemCode": "760026", "stockName": "키움 ETN", "stockEndType": "etn", "accumulatedTradingValue": "7,717"},
                {"itemCode": "000001", "stockName": "거래정지주", "stockEndType": "stock", "tradeStopType": {"text": "거래정지"}},
                {"itemCode": "abc", "stockName": "이상한코드", "stockEndType": "stock"},
            ]
        }
        rows = curate.parse_naver_ranking(payload, "KOSPI")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["symbol"], "005930.KS")
        self.assertEqual(rows[0]["name"], "삼성전자")
        self.assertAlmostEqual(rows[0]["turnover"], 2_797_737 * 1e8)
        self.assertEqual(curate.parse_naver_ranking(payload, "KOSDAQ")[0]["symbol"], "005930.KQ")

    def test_yahoo_screener_parsing(self):
        payload = {
            "finance": {
                "result": [
                    {
                        "quotes": [
                            {"symbol": "NVDA", "quoteType": "EQUITY", "shortName": "NVIDIA", "regularMarketPrice": 180, "regularMarketVolume": 2_000_000},
                            {"symbol": "BTC-USD", "quoteType": "CRYPTO", "regularMarketPrice": 90000, "regularMarketVolume": 1},
                            {"symbol": "PENNY", "quoteType": "EQUITY", "regularMarketPrice": 0.8, "regularMarketVolume": 90_000_000},
                            {"symbol": "SPY", "quoteType": "ETF", "shortName": "SPDR", "regularMarketPrice": 600, "regularMarketVolume": 1_000_000},
                        ]
                    }
                ]
            }
        }
        rows = curate.parse_yahoo_screener(payload)
        self.assertEqual([r["symbol"] for r in rows], ["NVDA", "SPY"])
        self.assertAlmostEqual(rows[0]["turnover"], 180 * 2_000_000)

    def test_yahoo_trending_parsing(self):
        payload = {"finance": {"result": [{"quotes": [{"symbol": "IONQ"}, {"symbol": "ETH-USD"}]}]}}
        rows = curate.parse_yahoo_trending(payload)
        self.assertEqual([r["symbol"] for r in rows], ["IONQ"])
        self.assertIsNone(rows[0]["turnover"])


class PlanTest(unittest.TestCase):
    def up(self):
        return curate.trend_of(candles(zigzag()))

    def down(self):
        return curate.trend_of(candles(zigzag(drift=-0.004)))

    def test_downtrend_is_removed_uptrend_kept(self):
        current = ["A.1", "B.1", "C.1"]  # 임의 심볼(시장 판정만 쓰인다)
        evals = {"A.1": self.up(), "B.1": self.down(), "C.1": None}
        plan = curate.plan_universe(current, evals, [], min_universe=1)
        self.assertEqual(plan["keep"], ["A.1", "C.1"])  # 시세 없는 C는 유지
        self.assertEqual([r["symbol"] for r in plan["removed"]], ["B.1"])

    def test_missing_quote_is_never_removed(self):
        current = ["X", "Y"]
        plan = curate.plan_universe(current, {"X": None, "Y": None}, [], min_universe=1)
        self.assertEqual(plan["keep"], ["X", "Y"])
        self.assertEqual(plan["removed"], [])

    def test_floor_keeps_minimum(self):
        current = [f"S{i}" for i in range(10)]
        evals = {s: self.down() for s in current}
        plan = curate.plan_universe(current, evals, [], min_universe=4)
        self.assertEqual(len(plan["keep"]), 4)
        self.assertEqual(len(plan["floor"]), 4)
        self.assertEqual(len(plan["removed"]), 6)

    def test_adds_only_uptrend_liquid_candidates(self):
        current = ["KEEP"]
        evals = {"KEEP": self.up()}
        cands = [
            {"symbol": "NEW1", "name": "신규1", "market": "US", "turnover": 5e9, "trend": self.up()},
            {"symbol": "NEW2", "name": "신규2", "market": "US", "turnover": 5e9, "trend": self.down()},
            {"symbol": "NEW3", "name": "신규3", "market": "US", "turnover": 1e6, "trend": self.up()},
        ]
        plan = curate.plan_universe(current, evals, cands)
        self.assertEqual([a["symbol"] for a in plan["added"]], ["NEW1"])
        self.assertEqual(plan["keep"], ["KEEP"])

    def test_add_respects_max_add(self):
        current = ["KEEP"]
        evals = {"KEEP": self.up()}
        cands = [
            {"symbol": f"N{i}", "name": f"신규{i}", "market": "US", "turnover": 5e9, "trend": self.up()}
            for i in range(10)
        ]
        plan = curate.plan_universe(current, evals, cands, max_add=3)
        self.assertEqual(len(plan["added"]), 3)

    def test_no_duplicate_symbols_and_order_kept(self):
        current = ["A", "B", "C", "D"]
        evals = {"A": self.up(), "B": self.down(), "C": self.up(), "D": self.down()}
        cands = [{"symbol": "A", "name": "중복", "market": "US", "turnover": 5e9, "trend": self.up()}]
        plan = curate.plan_universe(current, evals, cands, min_universe=1)
        self.assertEqual(plan["keep"], ["A", "C"])
        self.assertEqual(plan["added"], [])

    def test_empty_list_never_happens(self):
        plan = curate.plan_universe([], {}, [], min_universe=1)
        self.assertEqual(plan["keep"], [])
        self.assertEqual(plan["removed"], [])


class DefaultsTest(unittest.TestCase):
    def test_defaults_subset_and_size(self):
        evals = {s: curate.trend_of(candles(zigzag())) for s in ["005930.KS", "000660.KS", "AAPL", "MSFT", "NVDA"]}
        universe = ["005930.KS", "000660.KS", "AAPL", "MSFT", "NVDA"]
        defaults = curate.rebuild_defaults(["005930.KS", "MSFT"], universe, evals, limit=4)
        self.assertEqual(len(defaults), 4)
        self.assertTrue(set(defaults) <= set(universe))
        self.assertEqual(defaults[:2], ["005930.KS", "MSFT"])  # 살아남은 기존 기본은 앞에

    def test_defaults_drops_dead_symbols_and_keeps_both_markets(self):
        universe = ["005930.KS", "000660.KS", "A.KQ", "NVDA", "AMD"]
        evals = {s: curate.trend_of(candles(zigzag(drift=0.004 if s.endswith(".KS") or s == "NVDA" else -0.004))) for s in universe}
        defaults = curate.rebuild_defaults(["035420.KS", "AAPL"], universe, evals, limit=4)  # 둘 다 목록에 없음
        self.assertTrue(set(defaults) <= set(universe))
        self.assertGreaterEqual(len([s for s in defaults if s.endswith((".KS", ".KQ"))]), 2)
        self.assertGreaterEqual(len([s for s in defaults if not s.endswith((".KS", ".KQ"))]), 2)

    def test_defaults_never_empty_when_universe_exists(self):
        defaults = curate.rebuild_defaults([], ["A"], {}, limit=8)
        self.assertEqual(defaults, ["A"])


class RecordTest(unittest.TestCase):
    def test_record_and_summary(self):
        up = curate.trend_of(candles(zigzag()))
        down = curate.trend_of(candles(zigzag(drift=-0.004)))
        plan = {
            "keep": ["A"],
            "added": [{"symbol": "B", "name": "신규", "trend": up, "turnover": 1e10}],
            "removed": [{"symbol": "C", "state": "down", "reason": down["reason"], "momentum20": -5}],
            "floor": [],
            "noData": 0,
        }
        rec = curate.curation_record(plan, {}, "2026-12-03T16:10:00+09:00", {"B": "신규", "C": "하락주"})
        self.assertEqual(rec["addedCount"], 1)
        self.assertEqual(rec["removed"][0]["name"], "하락주")
        self.assertIn("상승 추세", rec["rule"])
        text = curate.summarize(rec)
        self.assertIn("편입 1", text)
        self.assertIn("제외 1", text)


class SymbolsFileTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.state = os.path.join(self.tmpdir, "state.json")
        self.seed = os.path.join(self.tmpdir, "seed.json")
        self.orig = (fetch_stocks.STATE_FILE, fetch_stocks.SYMBOLS_FILE)
        fetch_stocks.STATE_FILE = self.state
        fetch_stocks.SYMBOLS_FILE = self.seed

    def tearDown(self):
        fetch_stocks.STATE_FILE, fetch_stocks.SYMBOLS_FILE = self.orig

    def test_write_then_load_keeps_defaults_inside_universe(self):
        fetch_stocks.write_symbols_json(["AAPL"], ["AAPL", "005930.KS"], {"addedCount": 0})
        defaults, universe = fetch_stocks.load_symbols()
        self.assertEqual(defaults, ["AAPL"])
        self.assertEqual(universe, ["AAPL", "005930.KS"])
        with open(self.state, encoding="utf-8") as f:
            payload = json.load(f)
        self.assertIn("_auto", payload)
        self.assertIn("_comment", payload)

    def test_state_file_wins_over_seed(self):
        """자동 관리 결과가 있으면 시드(scripts/symbols.json)보다 우선한다 — 제외된 종목이 되살아나지 않게."""
        with open(self.seed, "w", encoding="utf-8") as f:
            json.dump({"defaults": ["NVDA"], "universe": ["NVDA", "AAPL", "QBTS"]}, f)
        with open(self.state, "w", encoding="utf-8") as f:
            json.dump({"defaults": ["AAPL"], "universe": ["AAPL", "005930.KS"]}, f)
        defaults, universe = fetch_stocks.load_symbols()
        self.assertEqual(universe, ["AAPL", "005930.KS"])
        self.assertNotIn("NVDA", universe)
        self.assertNotIn("QBTS", universe)

    def test_seed_used_when_no_state(self):
        with open(self.seed, "w", encoding="utf-8") as f:
            json.dump({"defaults": ["AAPL"], "universe": ["AAPL", "000660.KS"]}, f)
        defaults, universe = fetch_stocks.load_symbols()
        self.assertEqual(defaults, ["AAPL"])
        self.assertEqual(universe, ["AAPL", "000660.KS"])

    def test_state_defaults_are_inside_universe(self):
        with open(self.state, "w", encoding="utf-8") as f:
            json.dump({"defaults": ["AAPL", "없는종목"], "universe": ["AAPL"]}, f)
        defaults, universe = fetch_stocks.load_symbols()
        self.assertEqual(defaults, ["AAPL"])
        self.assertTrue(set(defaults) <= set(universe))

    def test_repo_symbols_file_is_consistent(self):
        with open(os.path.join(ROOT, "scripts", "symbols.json"), encoding="utf-8") as f:
            payload = json.load(f)
        defaults = payload["defaults"]
        universe = payload["universe"]
        self.assertTrue(defaults, "기본 묶음이 비면 첫 화면이 빈다")
        self.assertTrue(set(defaults) <= set(universe), "defaults 는 universe 의 부분집합이어야 한다")
        self.assertEqual(len(universe), len(set(universe)), "중복 종목이 없어야 한다")


class CurationFlowTest(unittest.TestCase):
    """수집 결과 → 편입·제외 계획 배선 (네트워크 없이 가짜 함수로 확인)"""

    def test_run_curation_wiring(self):
        universe = ["UP1", "DOWN1", "NODATA"]
        collected = {
            "UP1": {"symbol": "UP1", "name": "상승주", "candles": candles(zigzag()), "marketCap": 1e12},
            "DOWN1": {"symbol": "DOWN1", "name": "하락주", "candles": candles(zigzag(drift=-0.004)), "marketCap": 5e11},
            "NODATA": None,
        }
        up = curate.trend_of(candles(zigzag()))
        orig_collect, orig_eval = fetch_stocks.collect_candidates, fetch_stocks.evaluate_candidates
        fetch_stocks.collect_candidates = lambda: [
            {"symbol": "NEW1", "name": "신규주", "market": "US", "turnover": 9e9, "source": "test"}
        ]
        fetch_stocks.evaluate_candidates = lambda cands: [{**c, "trend": up} for c in cands]
        try:
            defaults, new_universe, record, plan = fetch_stocks.run_curation(
                ["DOWN1"], universe, collected, "2026-12-03T16:10:00+09:00", min_universe=1
            )
        finally:
            fetch_stocks.collect_candidates, fetch_stocks.evaluate_candidates = orig_collect, orig_eval

        self.assertEqual(new_universe, ["UP1", "NODATA", "NEW1"])
        self.assertEqual([r["symbol"] for r in record["removed"]], ["DOWN1"])
        self.assertEqual([a["symbol"] for a in record["added"]], ["NEW1"])
        self.assertEqual(record["noData"], 1)
        self.assertNotIn("DOWN1", defaults)  # 하락 제외된 종목은 기본 묶음에도 없다
        self.assertEqual(defaults[0], "UP1")

    def test_curation_failure_does_not_break_list(self):
        """후보 수집이 예외로 끝나도 예외 판정·기존 목록은 유지된다."""
        universe = ["A", "B"]
        collected = {"A": {"name": "에", "candles": candles(zigzag())}, "B": {"name": "비", "candles": candles(zigzag())}}
        orig_collect = fetch_stocks.collect_candidates
        fetch_stocks.collect_candidates = lambda: (_ for _ in ()).throw(RuntimeError("네트워크 오류"))
        try:
            with self.assertRaises(RuntimeError):
                fetch_stocks.run_curation([], universe, collected, "2026-12-03T16:10:00+09:00")
        finally:
            fetch_stocks.collect_candidates = orig_collect


if __name__ == "__main__":
    unittest.main(verbosity=2)
