#!/usr/bin/env python3
"""
신호 백테스트 — 사이트 차트에 찍히는 매수(▲)·매도(▼) 신호로 과거 성적을 계산한다.

차트 신호 규칙(public/assets/js/utils.js computeSignals)과 같은 규칙을 그대로 쓴다.
  · 매수: 5일선이 20일선을 상향 돌파(골든크로스) 또는 RSI(14) 30 이하 → 30 위 회복
  · 매도: 5일선이 20일선을 하향 이탈(데드크로스) 또는 RSI(14) 70 이상 → 70 아래 이탈
  · 같은 방향 신호는 최근 SIGNAL_MIN_GAP봉 안에서 중복으로 치지 않는다.
  · 신호 발생 봉의 종가에 사고, 매도 신호 봉의 종가에 판다(수수료·세금은 반영하지 않음).
  · 아직 매도 신호가 없는 보유분은 '완결 매매'에 넣지 않고 open 으로 따로 표시한다.

산출 지표(종목별)
  trades / wins / winRate         완결 매매 횟수 / 이긴 횟수 / 승률(%)
  avgReturn / totalReturn         매매 1회 평균 수익률(%) / 복리 누적 수익률(%)
  best / worst                    최고·최저 매매 수익률(%)
  avgDays                         평균 보유 거래일
  enough                          표본이 MIN_TRADES 이상인지
  open / openSince / openReturn   진행 중 보유(미완결) 여부·시작일·평가 수익률(%)
  from / to / bars                계산에 쓴 일봉 구간과 개수

시세 조회 없이 저장된 일봉만으로 계산하므로 fetch_stocks.py 어디서든 부를 수 있다.
"""
from __future__ import annotations

import math

import curate  # 지표 계산(utils.js 와 동일한 sma/rsi)을 그대로 쓴다

SIGNAL_MIN_GAP = 5   # utils.js SIGNAL_MIN_GAP 과 같은 값
MIN_TRADES = 3       # 완결 매매가 이보다 적으면 '표본 부족'


def _bars(candles) -> list[dict]:
    """유효한 종가만 남긴 봉 목록 (utils.js computeSignals 의 bars 와 같은 필터)."""
    out: list[dict] = []
    for c in candles or []:
        if not isinstance(c, dict):
            continue
        try:
            close = float(c.get("c"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(close) and close > 0:
            out.append({"t": c.get("t"), "c": close})
    return out


def compute_signals(candles, min_gap: int = SIGNAL_MIN_GAP) -> dict:
    """차트와 같은 매수·매도 신호 이벤트를 뽑는다.

    돌려주는 dict: {"events": [...], "counts": {"buy": n, "sell": n}, "minGap": g}
    event = {"index", "time", "type", "close", "reasons", "rsi", "ma5", "ma20"}
    """
    bars = _bars(candles)
    closes = [b["c"] for b in bars]
    ma5 = curate.sma(closes, 5)
    ma20 = curate.sma(closes, 20)
    rsi_vals = curate.rsi(closes, curate.RSI_PERIOD)

    events: list[dict] = []
    counts = {"buy": 0, "sell": 0}
    last_at = {"buy": -10**9, "sell": -10**9}

    for i in range(1, len(bars)):
        buy_reasons: list[str] = []
        sell_reasons: list[str] = []
        if ma5[i] is not None and ma20[i] is not None and ma5[i - 1] is not None and ma20[i - 1] is not None:
            if ma5[i - 1] <= ma20[i - 1] and ma5[i] > ma20[i]:
                buy_reasons.append("5·20일 골든크로스")
            if ma5[i - 1] >= ma20[i - 1] and ma5[i] < ma20[i]:
                sell_reasons.append("5·20일 데드크로스")
        if rsi_vals[i] is not None and rsi_vals[i - 1] is not None:
            if rsi_vals[i - 1] <= 30 and rsi_vals[i] > 30:
                buy_reasons.append("RSI 30 반등")
            if rsi_vals[i - 1] >= 70 and rsi_vals[i] < 70:
                sell_reasons.append("RSI 70 이탈")

        # 같은 봉에서 상반된 조건이 나오면 방향을 단정하지 않는다(차트와 동일).
        if buy_reasons and sell_reasons:
            continue
        kind = "buy" if buy_reasons else "sell" if sell_reasons else None
        if not kind:
            continue
        if i - last_at[kind] < min_gap:
            continue
        last_at[kind] = i
        counts[kind] += 1
        events.append(
            {
                "index": i,
                "time": bars[i]["t"],
                "type": kind,
                "close": bars[i]["c"],
                "reasons": buy_reasons if kind == "buy" else sell_reasons,
                "rsi": rsi_vals[i],
                "ma5": ma5[i],
                "ma20": ma20[i],
            }
        )

    return {"events": events, "counts": counts, "minGap": min_gap, "bars": len(bars)}


def _round(v, digits: int = 2):
    return None if v is None else round(float(v), digits)


def backtest_signals(candles, min_gap: int = SIGNAL_MIN_GAP, min_trades: int = MIN_TRADES) -> dict:
    """과거 신호를 매매로 이어 붙여 승률·평균·누적 수익률을 계산한다."""
    sig = compute_signals(candles, min_gap=min_gap)
    bars = _bars(candles)
    events = sig["events"]

    trades: list[dict] = []
    entry = None
    for ev in events:
        if ev["type"] == "buy" and entry is None:
            entry = ev
        elif ev["type"] == "sell" and entry is not None:
            ret = (ev["close"] / entry["close"] - 1) * 100
            trades.append(
                {
                    "entryTime": entry["time"],
                    "entryPrice": _round(entry["close"]),
                    "exitTime": ev["time"],
                    "exitPrice": _round(ev["close"]),
                    "return": _round(ret),
                    "days": ev["index"] - entry["index"],
                    "entryReasons": entry["reasons"],
                    "exitReasons": ev["reasons"],
                }
            )
            entry = None

    open_trade = None
    if entry is not None and bars:
        last = bars[-1]
        open_trade = {
            "since": entry["time"],
            "entryPrice": _round(entry["close"]),
            "close": _round(last["c"]),
            "return": _round((last["c"] / entry["close"] - 1) * 100),
            "days": len(bars) - 1 - entry["index"],
        }

    n = len(trades)
    returns = [t["return"] for t in trades]
    wins = sum(1 for r in returns if r > 0)
    losses = sum(1 for r in returns if r < 0)
    compounded = 1.0
    for r in returns:
        compounded *= 1 + r / 100

    return {
        "trades": n,
        "wins": wins,
        "losses": losses,
        "winRate": _round(wins / n * 100, 1) if n else None,
        "avgReturn": _round(sum(returns) / n) if n else None,
        "totalReturn": _round((compounded - 1) * 100) if n else None,
        "best": _round(max(returns)) if n else None,
        "worst": _round(min(returns)) if n else None,
        "avgDays": _round(sum(t["days"] for t in trades) / n, 1) if n else None,
        "enough": n >= min_trades,
        "minTrades": min_trades,
        "open": open_trade,
        "buySignals": sig["counts"]["buy"],
        "sellSignals": sig["counts"]["sell"],
        "bars": len(bars),
        "from": bars[0]["t"] if bars else None,
        "to": bars[-1]["t"] if bars else None,
        "minGap": min_gap,
        "recentTrades": trades[-3:],
    }


def summary_fields(bt: dict | None) -> dict:
    """index.json 종목 요약에 넣을 평면 필드 (봇이 바로 읽기 쉽게).

    index.json 은 목록을 그리는 첫 파일이라 가볍게 유지한다 — 매매 내역(recentTrades)은
    종목별 상세 파일(public/data/s/*.json)에만 넣고 여기서는 뺀다.
    """
    if not bt:
        return {}
    compact = {k: v for k, v in bt.items() if k != "recentTrades"}
    return {
        "signalTrades": bt.get("trades"),
        "signalWinRate": bt.get("winRate"),
        "signalAvgReturn": bt.get("avgReturn"),
        "signalTotalReturn": bt.get("totalReturn"),
        "signalEnough": bt.get("enough"),
        "signalBacktest": compact,
    }


if __name__ == "__main__":  # pragma: no cover - 빠른 확인용
    import json
    import os
    import sys

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for sym in sys.argv[1:] or ["AAPL"]:
        path = os.path.join(root, "public", "data", "s", sym.upper() + ".json")
        if not os.path.exists(path):
            print(f"{sym}: 파일 없음 ({path})")
            continue
        with open(path, encoding="utf-8") as f:
            stock = json.load(f)
        bt = backtest_signals(stock.get("candles"))
        print(
            f"{sym}: 승률 {bt['winRate']}% ({bt['trades']}회) · 평균 {bt['avgReturn']}% · "
            f"누적 {bt['totalReturn']}% · {bt['from']}~{bt['to']} · open={bool(bt['open'])}"
        )
