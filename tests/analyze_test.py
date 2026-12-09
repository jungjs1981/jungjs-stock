#!/usr/bin/env python3
"""📋 종목 분석(scripts/analyze_stocks.py) 단위 테스트 — 네트워크 없이 돈다.

실행:
    python tests/analyze_test.py
    (또는) python -m unittest discover -s tests -p 'analyze_test.py'
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import analyze_stocks as A  # noqa: E402


def candles(prices):
    return [
        {"t": f"2026-01-{i + 1:02d}", "o": p, "h": p * 1.01, "l": p * 0.99, "c": p, "v": 1000}
        for i, p in enumerate(prices)
    ]


def zigzag(n=90, start=100.0, drift=0.005, amp=1.5):
    return [round(start * (1 + drift * i) + (amp if i % 3 else -amp), 2) for i in range(n)]


class TargetTest(unittest.TestCase):
    def test_swing_watch_holding_merged_and_deduped(self):
        index = {"items": [
            {"symbol": "AAA", "name": "에이", "swing": {"type": "short"}},
            {"symbol": "BBB", "name": "비", "swing": {"type": "mid"}},
            {"symbol": "CCC", "name": "시", "swingSkip": "이유"},
        ]}
        watch = {"items": [{"symbol": "CCC", "nameKo": "시", "note": "지켜보기"}]}
        holdings = [{"symbol": "AAA", "note": "보유"}, {"symbol": "DDD", "note": "보유"}]
        targets = A.pick_targets(index, watch, holdings)
        by = {t["symbol"]: t for t in targets}
        self.assertEqual(list(by), ["AAA", "BBB", "CCC", "DDD"])
        self.assertIn("swing-short", by["AAA"]["tags"])
        self.assertIn("holding", by["AAA"]["tags"])
        self.assertEqual(by["BBB"]["tags"], ["swing-mid"])
        self.assertIn("watch", by["CCC"]["tags"])
        self.assertEqual(by["DDD"]["tags"], ["holding"])

    def test_only_filter(self):
        index = {"items": [{"symbol": "AAA", "swing": {"type": "short"}}]}
        targets = A.pick_targets(index, {}, [], only=["aaa"])
        self.assertEqual([t["symbol"] for t in targets], ["AAA"])


class FormatTest(unittest.TestCase):
    def test_money(self):
        self.assertEqual(A.fmt_krw(170579), "17.1조원")
        self.assertEqual(A.fmt_krw(7627), "7,627억원")
        self.assertEqual(A.fmt_krw(-213), "-213억원")
        self.assertEqual(A.fmt_krw_won(1_067_500_000_000), "1.1조원")
        self.assertEqual(A.fmt_usd(91_930_000_000), "$91.93B")
        self.assertEqual(A.fmt_market_cap(1_067_500_000_000, "KRW"), "1.1조원")
        self.assertEqual(A.fmt_market_cap(91_930_000_000, "USD"), "$91.93B")
        self.assertEqual(A.fmt_price(61112.4, "KRW"), "61,112원")
        self.assertEqual(A.fmt_price(86.458, "USD"), "$86.46")

    def test_yoy_note(self):
        self.assertEqual(A.yoy_note(110, 100), " (+10.0%)")
        self.assertEqual(A.yoy_note(-213, -165), " (적자 확대)")
        self.assertEqual(A.yoy_note(-50, -165), " (적자 축소)")
        self.assertEqual(A.yoy_note(-10, 20), " (적자 전환)")
        self.assertEqual(A.yoy_note(10, -20), " (흑자 전환)")
        self.assertEqual(A.yoy_note(10, None), "")

    def test_short_text(self):
        text = "가" * 400
        self.assertTrue(A.short_text(text, 100).endswith("…"))
        self.assertEqual(A.short_text("짧은 소개입니다.", 100), "짧은 소개입니다.")


class FinancialLinesTest(unittest.TestCase):
    def test_kr_lines(self):
        fin = {
            "marketCap": 31_932_000_000_000, "per": 147.05, "pbr": 4.28,
            "dividendYield": 0.0, "currency": "KRW", "unit": "억원",
            "year": "2025.12.", "revenue": 170579, "prevRevenue": 162331,
            "operatingProfit": 7627, "prevOperatingProfit": 10176,
            "operatingMargin": 4.47, "netIncome": 2052, "roe": 1.11, "debtRatio": 129.1,
        }
        lines = A.build_financial_lines(fin, "KRW")
        self.assertGreaterEqual(len(lines), 4)
        self.assertIn("시가총액 31.9조원", lines[0])
        self.assertIn("PER 147.1배", lines[0])
        self.assertIn("배당 없음", lines[0])
        self.assertIn("매출 17.1조원", lines[1])
        self.assertIn("+5.1%", lines[1])
        self.assertTrue(all("None" not in ln and "nan" not in ln.lower() for ln in lines))

    def test_us_lines(self):
        fin = {
            "marketCap": 91_930_000_000, "per": 28.39, "pbr": 5.86,
            "dividendYield": 2.89, "totalRevenue": 12_677_000_000,
            "revenueGrowth": 12.3, "operatingMargin": 36.6, "profitMargin": 24.7,
            "returnOnEquity": 18.3, "debtToEquity": 157.9, "currentRatio": 0.75,
            "targetMeanPrice": 86.46, "analystCount": 24, "recommendation": "strong_buy",
            "unit": "USD",
        }
        lines = A.build_financial_lines(fin, "USD")
        self.assertGreaterEqual(len(lines), 4)
        self.assertIn("$91.93B", lines[0])
        self.assertIn("TTM 매출 $12.68B", lines[1])
        self.assertIn("목표가 $86.46", lines[-1])

    def test_missing_values_are_omitted(self):
        lines = A.build_financial_lines({"currency": "KRW", "unit": "억원"}, "KRW")
        self.assertEqual(lines, [])


class RiskTest(unittest.TestCase):
    def stock(self, currency="KRW", per=None):
        return {"symbol": "AAA", "currency": currency, "price": 100, "per": per}

    def test_overheat_and_alignment(self):
        tech = {"price": 100, "ma5": 90, "ma20": 95, "ma60": 110, "rsi": 75.2,
                "high52w": 120, "low52w": 50}
        risks = A.build_risks(tech, {"per": 20}, self.stock())
        joined = " ".join(risks)
        self.assertIn("RSI(14) 75.2", joined)
        self.assertIn("5일선(90원)이 20일선(95원) 아래", joined)
        self.assertIn("60일선(110원) 아래", joined)

    def test_high_per_and_debt(self):
        tech = {"price": 100, "ma5": 105, "ma20": 100, "ma60": 90, "rsi": 55}
        risks = A.build_risks(tech, {"per": 147.1, "debtRatio": 250.0}, self.stock())
        joined = " ".join(risks)
        self.assertIn("PER 147.1배", joined)
        self.assertIn("부채비율 250.0%", joined)

    def test_loss_skips_per_warning(self):
        tech = {"price": 100, "ma5": 105, "ma20": 100, "ma60": 90, "rsi": 50}
        fin = {"netIncome": -138, "operatingProfit": -213, "per": 64.9}
        risks = A.build_risks(tech, fin, self.stock())
        joined = " ".join(risks)
        self.assertIn("순이익 적자", joined)
        self.assertIn("영업이익 적자", joined)
        self.assertNotIn("높은 밸류에이션", joined)

    def test_no_risk_line(self):
        tech = {"price": 100, "ma5": 105, "ma20": 100, "ma60": 90, "rsi": 55,
                "high52w": 110, "low52w": 80}
        risks = A.build_risks(tech, {"per": 12, "debtRatio": 40}, self.stock())
        self.assertEqual(len(risks), 1)
        self.assertIn("두드러지는 경고 신호는 없습니다", risks[0])


class TechnicalTest(unittest.TestCase):
    def test_indicators(self):
        tech = A.technicals(candles(zigzag(120)))
        for key in ("price", "ma5", "ma20", "ma60", "rsi"):
            self.assertIsNotNone(tech.get(key), key)
        self.assertGreater(tech["ma5"], tech["ma60"])

    def test_empty(self):
        self.assertEqual(A.technicals([]), {})


class NewsTest(unittest.TestCase):
    def test_dedupe(self):
        items = [{"title": "같은 제목 - 출처"}, {"title": "같은 제목  출처"}, {"title": "다른 제목"}]
        self.assertEqual(len(A.dedupe_news(items)), 2)

    def test_us_relevance_filters_market_news(self):
        stock = {"market": "US", "nameEn": "Palantir Technologies Inc."}
        target = {"symbol": "PLTR", "name": "Palantir"}
        news = [
            {"title": "Dow Jones Futures Fall"},
            {"title": "Palantir (PLTR) wins a defense deal"},
            {"title": "PLTR stock jumps"},
        ]
        kept = A.relevant_news(target, stock, news)
        self.assertEqual([n["title"] for n in kept], ["Palantir (PLTR) wins a defense deal", "PLTR stock jumps"])

    def test_materials(self):
        mats = A.build_materials([
            {"date": "12-09 10:31", "press": "헤럴드경제", "title": "제목1"},
            {"date": "", "press": "", "title": "제목2"},
        ])
        self.assertEqual(mats[0], "12-09 10:31 · 헤럴드경제 — 제목1")
        self.assertEqual(mats[1], "제목2")
        self.assertIn("없습니다", A.build_materials([])[0])


class CompanyGuardTest(unittest.TestCase):
    def test_gst_vat_article_rejected(self):
        self.assertFalse(A.company_ok(
            "부가가치세(附加價値稅, 영어: value-added tax, GST)는 재화나 용역의 거래에 부과하는 세금이다.",
            "GST", "부가가치세"))
        self.assertTrue(A.company_ok(
            "주식회사 에스피지(영어: SPG CO., LTD)는 소형 기어드 모터를 제조하는 기업이다.",
            "에스피지", "에스피지"))


class SchemaTest(unittest.TestCase):
    def test_generated_file_schema(self):
        path = os.path.join(ROOT, "public", "data", "analysis.json")
        self.assertTrue(os.path.exists(path), "analysis.json 이 없습니다")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["count"], len(data["items"]))
        self.assertGreater(data["count"], 0)
        datetime.fromisoformat(data["updatedAt"])
        for sym, it in data["items"].items():
            self.assertEqual(it["symbol"], sym)
            self.assertEqual(len(it["tags"]) > 0, True)
            self.assertTrue(it["company"]["text"])
            # ETF(QTUM)는 PER 외 재무 지표가 없어 1줄이 정상이다
            self.assertGreaterEqual(len(it["financialLines"]), 1 if sym == "QTUM" else 2)
            self.assertTrue(it["risks"])
            datetime.fromisoformat(it["updatedAt"])

    def test_clean_item_drops_empty(self):
        cleaned = A.clean_item({"a": None, "b": "", "c": 0, "d": {"e": None, "f": "x"}, "g": [None, ""]})
        self.assertEqual(cleaned, {"c": 0, "d": {"f": "x"}, "g": []})


if __name__ == "__main__":
    unittest.main(verbosity=2)
