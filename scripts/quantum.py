#!/usr/bin/env python3
"""양자주 전용 탭 데이터 (public/data/quantum.json)

보유 양자주 6종목 + 추가 양자 관련주 4종목 + 국내 양자보안 4종목의 '저점·지지선 현황'을 계산한다.

  · 현재가·전일대비 등락률·최근 30일 종가(스파크라인)
  · 이동평균 MA5·MA20·MA60, RSI(14)
  · 1차 예상 저점(단기): MA20 — 20일선을 밑돌면 직전 20일 저점(low20)을 함께 적는다
  · 2차 바닥: 최근 6개월 최저점(low6m)
  · 현재가 → 각 지지선까지 거리(%)
  · 상태 배지: RSI 과매도 / RSI 30 돌파 반등 / 20일선 지지·5일선 회복 /
              1차 예상 저점 근접(±3%) / 20일선 위 숨고르기 / 하락 추세(대기)

대상 종목은 메인 목록(index.json)의 자동 관리와 무관하게 항상 조회한다.
(하락 추세로 index.json 에서 빠져도 양자주 탭에는 그대로 남는다)

fetch_stocks.py 가 시세 수집을 마친 뒤 이 모듈의 collect() 를 불러 quantum.json 을
다시 쓰고, 목록에 없는 종목은 상세 화면용 data/s/{SYMBOL}.json 도 함께 만들어 둔다.

  python scripts/quantum.py            # quantum.json 만 다시 생성(네트워크 사용)
  python scripts/quantum.py --static   # 저장된 data/s/*.json 일봉만으로 재계산
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import curate  # noqa: E402  (이동평균·RSI 계산을 사이트와 같은 정의로 쓴다)

ROOT = os.path.dirname(HERE)
DATA_DIR = os.path.join(ROOT, "public", "data")
SYMBOL_DIR = os.path.join(DATA_DIR, "s")
QUANTUM_FILE = os.path.join(DATA_DIR, "quantum.json")
KST = timezone(timedelta(hours=9))

GUIDE = "떨어지는 칼날 대신 20일선 지지 후 5일선 회복 · RSI 30 탈출 때 분할 진입 참고"

# 보유(holding) 종목을 먼저, 추가 관련주를 뒤에 둔다. 이 순서가 화면 카드 순서다.
UNIVERSE = [
    # ── 보유 (토스증권 계좌) ────────────────────────────────────────────
    {"symbol": "IONQ", "nameKo": "아이온큐", "holding": True},
    {"symbol": "RGTI", "nameKo": "리게티 컴퓨팅", "holding": True},
    {"symbol": "QUBT", "nameKo": "퀀텀 컴퓨팅", "holding": True},
    {"symbol": "QTEX", "nameKo": "큐트렉스", "holding": True},
    {"symbol": "ARQQ", "nameKo": "아킷 퀀텀", "holding": True, "note": "정찰병"},
    {"symbol": "LAES", "nameKo": "실SQ", "holding": True, "note": "정찰병"},
    # ── 추가 양자 관련주 ───────────────────────────────────────────────
    {"symbol": "QBTS", "nameKo": "디웨이브 퀀텀", "holding": False},
    {"symbol": "QTUM", "nameKo": "디파이언스 양자 ETF", "holding": False},
    {"symbol": "IBM", "nameKo": "IBM", "holding": False},
    {"symbol": "HON", "nameKo": "허니웰", "holding": False},
    # ── 국내 양자보안 (KRX) ───────────────────────────────────────────────
    {"symbol": "356680.KQ", "nameKo": "엑스게이트", "holding": False, "group": "kr"},
    {"symbol": "017670.KS", "nameKo": "SK텔레콤", "holding": False, "group": "kr"},
    {"symbol": "115500.KQ", "nameKo": "케이씨에스", "holding": False, "group": "kr"},
    {"symbol": "046970.KQ", "nameKo": "우리로", "holding": False, "group": "kr"},
]

# QMCO(퀀텀 코퍼레이션)는 데이터 스토리지 회사로 양자 기술 기업이 아니어서 2026-12-08 제외하고
# QTUM(디파이언스 양자 ETF)으로 교체했다.

LOW20_DAYS = 20
LOW6M_DAYS = 126  # 6개월 ≈ 126 거래일
NEAR_PCT = 3.0    # 1차 예상 저점 '근접' 기준(%)

# 2년 저점 타점 백테스트 — "20일선 부근까지 눌렸을 때 사면 2주·1달 뒤 어땠나"
#   ① 종가가 MA20 대비 -2.5% ~ +2.0%  ② 종가 >= MA60 * 0.98  ③ RSI14 < 60
#   같은 신호는 5거래일 쿨다운, 신호일 종가에 사서 10거래일(2주)·21거래일(1달) 뒤 종가로 평가
DIP_COOLDOWN = 5
DIP_BAND_BELOW = -2.5
DIP_BAND_ABOVE = 2.0
DIP_MA60_FLOOR = 0.98
DIP_RSI_MAX = 60
DIP_HORIZONS = ((10, "2주"), (21, "1달"))
DIP_MIN_BARS = 61


# --------------------------------------------------------------------------- #
# 유틸
# --------------------------------------------------------------------------- #
def read_json(path, fallback=None):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return fallback
    return fallback


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def r1(v):
    return None if v is None else round(float(v), 1)


def r_price(v, currency: str = "USD"):
    if v is None:
        return None
    v = float(v)
    if currency == "KRW":
        return int(round(v))
    if abs(v) >= 1000:
        return round(v, 1)
    if abs(v) >= 10:
        return round(v, 2)
    return round(v, 4)


def dist_pct(price, level):
    """현재가 → 지지선까지 거리(%). 지지선이 현재가 위면 음수."""
    if price is None or not level:
        return None
    return round((level / price - 1) * 100, 1)


def lows_of(candles, count: int):
    vals = []
    for c in (candles or [])[-count:]:
        try:
            v = float(c.get("l"))
        except (TypeError, ValueError):
            continue
        if v > 0:
            vals.append(v)
    return min(vals) if vals else None


# --------------------------------------------------------------------------- #
# 상태 배지
# --------------------------------------------------------------------------- #
def _dip_bars(candles) -> list[dict]:
    """유효한 종가 봉만 — 지수(index)가 신호 계산과 어긋나지 않게 종가·시각을 함께 남긴다."""
    out: list[dict] = []
    for c in candles or []:
        if not isinstance(c, dict):
            continue
        try:
            v = float(c.get("c"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(v) and v > 0:
            out.append({"c": v, "t": c.get("t")})
    return out


def dip_signal_indexes(candles) -> list[int]:
    """저점 타점(1차 예상 저점 부근) 신호가 난 봉 인덱스 — 5거래일 쿨다운 적용.

    카드의 1차 예상 저점(MA20)을 그대로 기준으로 쓴다.
    """
    closes = [b["c"] for b in _dip_bars(candles)]
    n = len(closes)
    if n < DIP_MIN_BARS:
        return []
    ma20s = curate.sma(closes, 20)
    ma60s = curate.sma(closes, 60)
    rsis = curate.rsi(closes, curate.RSI_PERIOD)
    out: list[int] = []
    last = -10 ** 9
    for i in range(n):
        ma20, ma60, rsi = ma20s[i], ma60s[i], rsis[i]
        if ma20 is None or ma60 is None or rsi is None or ma20 <= 0:
            continue
        d = (closes[i] / ma20 - 1) * 100
        if d < DIP_BAND_BELOW or d > DIP_BAND_ABOVE:
            continue
        if closes[i] < ma60 * DIP_MA60_FLOOR:
            continue
        if rsi >= DIP_RSI_MAX:
            continue
        if i - last < DIP_COOLDOWN:
            continue
        last = i
        out.append(i)
    return out


def dip_backtest(candles) -> dict | None:
    """2년 일봉 저점 타점 백테스트 — 신호 뒤 2주(10)·1달(21) 거래일 성적.

    카드에 한 줄로 보이는 값: 1달·2주 승률(%), 평균 수익률(%), 신호 횟수.
    """
    bars = _dip_bars(candles)
    closes = [b["c"] for b in bars]
    n = len(closes)
    if n < DIP_MIN_BARS:
        return None
    signals = dip_signal_indexes(candles)

    def horizon(days: int) -> dict:
        rets = [(closes[i + days] / closes[i] - 1) * 100 for i in signals if i + days < n]
        if not rets:
            return {"days": days, "trades": 0, "winRate": None, "avgReturn": None}
        wins = sum(1 for r in rets if r > 0)
        return {
            "days": days,
            "trades": len(rets),
            "winRate": round(wins / len(rets) * 100, 1),
            "avgReturn": round(sum(rets) / len(rets), 2),
        }

    bt = {
        "range": "2y",
        "bars": n,
        "signals": len(signals),
        "cooldown": DIP_COOLDOWN,
        "band": [DIP_BAND_BELOW, DIP_BAND_ABOVE],
        "ma60Floor": DIP_MA60_FLOOR,
        "rsiMax": DIP_RSI_MAX,
    }
    for days, _label in DIP_HORIZONS:
        bt[f"h{days}"] = horizon(days)
    if signals:
        bt["lastSignal"] = bars[signals[-1]]["t"]
    return bt


def backtest_text(bt: dict | None) -> str:
    """카드 한 줄용 문구 — '2년 저점 승률 · 1달 73% (+2.7%) · 2주 53% · 30회'"""
    if not bt:
        return "2년 저점 승률 — (일봉 부족)"
    signals = int(bt.get("signals") or 0)
    if not signals:
        return "2년 저점 승률 — 2년간 저점 타점 신호 없음"
    parts = []
    for days, label in reversed(DIP_HORIZONS):          # 1달 → 2주 순서
        h = bt.get(f"h{days}") or {}
        wr = h.get("winRate")
        if wr is None:
            parts.append(f"{label} —")
            continue
        avg = h.get("avgReturn")
        ret = f" ({avg:+.1f}%)" if avg is not None else ""
        parts.append(f"{label} {wr:.0f}%{ret}")
    return "2년 저점 승률 · " + " · ".join(parts) + f" · {signals}회"


def status_of(price, ma5, ma20, rsi, prev_rsi, d_ma20):
    """저점/반등 상태 배지 — 위에서부터 먼저 맞는 하나를 고른다."""
    if rsi is not None and rsi <= 30:
        return {"code": "rsi_oversold", "label": f"RSI {rsi:.1f} 과매도", "tone": "buy",
                "hint": "과매도 — 반등 신호를 확인한 뒤 분할"}
    if prev_rsi is not None and prev_rsi <= 30 < rsi:
        return {"code": "rsi_rebound", "label": "RSI 30 돌파 반등", "tone": "buy",
                "hint": "과매도 탈출 — 반등 초입"}
    if rsi is not None and rsi >= 70:
        return {"code": "rsi_overheat", "label": f"RSI {rsi:.1f} 과매수", "tone": "hot",
                "hint": "과열 — 추격보다 눌림 대기"}
    if ma5 is not None and ma20 is not None and price is not None:
        if price >= ma20 and price >= ma5:
            if ma5 > ma20:
                if d_ma20 is not None and d_ma20 < -5:
                    return {"code": "ma_uptrend", "label": "5·20일선 정배열 상승", "tone": "wait",
                            "hint": "추세 지속 — 20일선까지 눌릴 때 분할"}
                return {"code": "ma_recovery", "label": "20일선 지지 · 5일선 회복", "tone": "buy",
                        "hint": "눌림 뒤 5일선 회복 — 분할 진입 참고"}
            return {"code": "above_both", "label": "5·20일선 위 반등 시도", "tone": "watch",
                    "hint": "20일선 위로 올라섰지만 정배열은 아직"}
        if d_ma20 is not None and abs(d_ma20) <= NEAR_PCT:
            where = "위" if d_ma20 < 0 else "아래"
            return {"code": "near_ma20", "label": f"1차 예상 저점 근접 ({abs(d_ma20):.1f}% {where})", "tone": "watch",
                    "hint": "20일선 부근 — 지지 확인 대기"}
        if price > ma20:
            return {"code": "hold_above", "label": "20일선 위 숨고르기", "tone": "wait",
                    "hint": "추세 유지 — 조정 시 분할"}
    return {"code": "downtrend", "label": "하락 추세 · 대기", "tone": "avoid",
            "hint": "떨어지는 칼날 — 지지 확인 전 관망"}


# --------------------------------------------------------------------------- #
# 한 종목 계산
# --------------------------------------------------------------------------- #
def compute_item(meta: dict, stock: dict) -> dict:
    candles = stock.get("candles") or []
    closes = curate.closes_of(candles)
    if len(closes) < 2:
        raise RuntimeError("일봉 부족")

    n = len(closes) - 1
    price = stock.get("price")
    if price is None:
        price = closes[n]
    price = float(price)
    prev_close = stock.get("prevClose")
    if prev_close is None:
        prev_close = closes[n - 1]
    prev_close = float(prev_close)

    ma_series = curate.sma(closes, 5)
    ma20_series = curate.sma(closes, 20)
    ma60_series = curate.sma(closes, 60)
    rsi_series = curate.rsi(closes)
    ma5 = ma_series[n]
    ma20 = ma20_series[n]
    ma60 = ma60_series[n]
    rsi = rsi_series[n]
    prev_rsi = rsi_series[n - 1] if n >= 1 else None

    low20 = lows_of(candles, LOW20_DAYS)
    low6m = lows_of(candles, LOW6M_DAYS)
    high6m = None
    highs = []
    for c in candles[-LOW6M_DAYS:]:
        try:
            highs.append(float(c.get("h")))
        except (TypeError, ValueError):
            continue
    if highs:
        high6m = max(highs)

    cur = stock.get("currency") or meta.get("currency") or "USD"
    rp = lambda v: r_price(v, cur)  # noqa: E731  (통화별 표기 — KRW 는 원 단위 정수)

    d_ma20 = dist_pct(price, ma20)
    d_low20 = dist_pct(price, low20)
    d_low6m = dist_pct(price, low6m)

    support1 = {
        "label": "MA20",
        "caption": "1차 예상 저점 (단기)",
        "value": rp(ma20),
        "distPct": d_ma20,
    }
    # 20일선을 밑돌고 있으면 '직전 20일 저점'을 1차 예상 저점 후보로 함께 적는다
    if ma20 is not None and price < ma20 and low20:
        support1["alt"] = {
            "label": "20일 저점",
            "value": rp(low20),
            "distPct": d_low20,
        }

    status = status_of(price, ma5, ma20, rsi, prev_rsi, d_ma20)
    backtest = dip_backtest(candles)

    change = price - prev_close
    return {
        "symbol": meta["symbol"],
        "ticker": meta["symbol"],
        "name": meta["nameKo"],
        "nameKo": meta["nameKo"],
        "nameEn": stock.get("nameEn") or stock.get("name") or meta["symbol"],
        "market": meta.get("market") or ("KR" if cur == "KRW" else "US"),
        "group": meta.get("group") or ("kr" if cur == "KRW" else "us"),
        "currency": cur,
        "holding": bool(meta.get("holding")),
        "note": meta.get("note"),
        "price": rp(price),
        "prevClose": rp(prev_close),
        "change": rp(change),
        "changePercent": round(change / prev_close * 100, 2) if prev_close else None,
        "ma5": rp(ma5),
        "ma20": rp(ma20),
        "ma60": rp(ma60),
        "rsi14": r1(rsi),
        "prevRsi14": r1(prev_rsi),
        "low20": rp(low20),
        "low6m": rp(low6m),
        "high6m": rp(high6m),
        "distMa20": d_ma20,
        "distLow20": d_low20,
        "distLow6m": d_low6m,
        "support1": support1,
        "support2": {
            "label": "6개월 최저",
            "caption": "2차 바닥 (6개월 최저)",
            "value": rp(low6m),
            "distPct": d_low6m,
        },
        "status": status,
        "backtest": backtest,
        "spark": curate.spark_closes(candles, 30) or [],
        "bars": len(closes),
        "updatedAt": stock.get("updatedAt"),
    }


def summarize(items: list[dict]) -> dict:
    hold = [i for i in items if i.get("holding")]
    near = [i for i in items if i.get("status", {}).get("code") in ("near_ma20", "ma_recovery", "rsi_rebound")]
    over = [i for i in items if i.get("status", {}).get("code") == "rsi_oversold"]
    buy = [i for i in items if i.get("status", {}).get("tone") == "buy"]
    hot = [i for i in items if i.get("status", {}).get("tone") == "hot"]
    return {
        "holdingCount": len(hold),
        "extraCount": len(items) - len(hold),
        "buyCount": len(buy),
        "nearCount": len(near),
        "oversoldCount": len(over),
        "overheatCount": len(hot),
        "downtrendCount": len([i for i in items if i.get("status", {}).get("code") == "downtrend"]),
    }


# --------------------------------------------------------------------------- #
# 수집
# --------------------------------------------------------------------------- #
def _symbol_file(symbol: str) -> str:
    return os.path.join(SYMBOL_DIR, curate_slug(symbol) + ".json")


def curate_slug(symbol: str) -> str:
    return re.sub(r"[^A-Za-z0-9.\-]", "_", symbol)


def collect(universe=None, symbols=None, write_details: bool = True, prefetched: dict | None = None) -> dict | None:
    """양자주 시세를 받아 public/data/quantum.json 을 다시 쓴다.

    universe:  이번 수집에서 이미 상세 파일을 만든 종목 집합(있으면 그 파일은 건드리지 않는다)
    prefetched: 이미 받아 둔 종목 데이터(sym -> stock) — 같은 종목을 두 번 받지 않는다
    symbols:   특정 종목만 (테스트용)
    """
    import fetch_stocks as fs  # 같은 폴더 모듈 (네트워크·시세 파서 재사용)

    targets = [m for m in UNIVERSE if not symbols or m["symbol"] in symbols]
    if not targets:
        return None

    old = read_json(QUANTUM_FILE, {}) or {}
    old_items = {i.get("symbol"): i for i in (old.get("items") or []) if i.get("symbol")}

    os.makedirs(SYMBOL_DIR, exist_ok=True)
    universe = set(universe or [])
    prefetched = prefetched or {}
    items: list[dict] = []
    failed: list[str] = []

    for meta in targets:
        sym = meta["symbol"]
        path = _symbol_file(sym)
        stock = prefetched.get(sym)
        if not stock or not stock.get("candles"):
            stock = None
            try:
                stock = fs.build_stock(sym)
                if not stock.get("candles"):
                    raise RuntimeError("일봉 데이터 없음")
                # 목록에 없는 종목은 상세 화면(#stock=SYMBOL)용 파일도 남겨 둔다.
                # (메인 목록에 있는 종목은 fetch_stocks 가 이미 밸류에이션까지 채워 저장했다)
                if write_details and sym not in universe:
                    detail = dict(stock)
                    detail["name"] = meta["nameKo"]
                    detail["nameKo"] = meta["nameKo"]
                    fs.write_json(path, detail)
            except Exception as e:  # noqa: BLE001
                print(f"  · 양자주 {sym} 실패: {e}", file=sys.stderr)
                # 실패하면 저장된 일봉(상세 파일)으로라도 계산한다
                stock = read_json(path, None)
                if not stock or not stock.get("candles"):
                    if sym in old_items:
                        items.append(old_items[sym])
                        continue
                    failed.append(sym)
                    continue

        try:
            item = compute_item(meta, stock)
        except Exception as e:  # noqa: BLE001
            print(f"  · 양자주 {sym} 계산 실패: {e}", file=sys.stderr)
            if sym in old_items:
                items.append(old_items[sym])
            failed.append(sym)
            continue

        if sym in old_items and not item.get("updatedAt"):
            item["updatedAt"] = old_items[sym].get("updatedAt")
        items.append(item)
        print(f"  · 양자주 {sym} {meta['nameKo']} {item['price']} ({item['status']['label']})")

    if not items:
        print("  · 양자주 데이터 없음 — 기존 파일 유지", file=sys.stderr)
        return old or None

    # 보유 종목을 항상 위에 (UNIVERSE 순서 유지)
    order = {m["symbol"]: i for i, m in enumerate(UNIVERSE)}
    items.sort(key=lambda x: (0 if x.get("holding") else 1, order.get(x.get("symbol"), 99)))

    now = datetime.now(KST)
    payload = {
        "generatedAt": now.isoformat(timespec="seconds"),
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "Yahoo Finance (일봉 2년)",
        "guide": GUIDE,
        "count": len(items),
        "summary": summarize(items),
        "items": items,
    }
    if failed:
        payload["failed"] = failed
    write_json(QUANTUM_FILE, payload)
    return payload


def collect_static() -> dict | None:
    """네트워크 없이 저장된 data/s/*.json 일봉으로 quantum.json 만 다시 계산한다."""
    old = read_json(QUANTUM_FILE, {}) or {}
    items: list[dict] = []
    for meta in UNIVERSE:
        path = _symbol_file(meta["symbol"])
        stock = read_json(path, None)
        if not stock:
            continue
        try:
            items.append(compute_item(meta, stock))
        except Exception as e:  # noqa: BLE001
            print(f"  · {meta['symbol']} 계산 실패: {e}", file=sys.stderr)
    if not items:
        return old or None
    now = datetime.now(KST)
    payload = {
        "generatedAt": old.get("generatedAt") or now.isoformat(timespec="seconds"),
        "generatedAtUtc": old.get("generatedAtUtc"),
        "source": "저장된 일봉(정적 재계산)",
        "guide": GUIDE,
        "count": len(items),
        "summary": summarize(items),
        "items": items,
    }
    write_json(QUANTUM_FILE, payload)
    return payload


def summary_text(payload: dict | None) -> str:
    if not payload:
        return "  · 양자주 데이터 없음"
    s = payload.get("summary") or {}
    return (
        f"  · public/data/quantum.json ({payload.get('count')}종목 — 보유 {s.get('holdingCount')} · "
        f"관련주 {s.get('extraCount')} · 진입 참고 {s.get('buyCount')})"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--static", action="store_true", help="저장된 일봉만으로 다시 계산")
    ap.add_argument("--only", nargs="*", help="특정 심볼만")
    args = ap.parse_args()
    if args.static:
        payload = collect_static()
    else:
        payload = collect(universe=None, symbols=[s.upper() for s in args.only] if args.only else None)
    print("양자주 데이터 갱신 완료")
    print(summary_text(payload))
    return 0 if payload else 1


if __name__ == "__main__":
    sys.exit(main())
