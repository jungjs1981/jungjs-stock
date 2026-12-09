#!/usr/bin/env python3
"""코인 스윙 추천 규칙 — 단기(며칠~2주) / 중기(2~4주) 선별 (표준 라이브러리만 사용)

주식용 swing.py 와 같은 구조(신호 점수 → 과거 신호 백테스트 → 눌림/추세 → 진입구간·손절선)를
코인 일봉에 맞게 조정한 판정이다. 지표 계산은 curate.py(utils.js 와 동일), 과거 성적은
backtest.py 의 신호 백테스트를 그대로 쓴다.

주식과 다른 점(코인 24시간·고변동성 조정)
  · 과열 기준 RSI 70 → 75 (코인은 70 위에서도 추세가 이어지는 경우가 많다)
  · 눌림 허용 폭을 조금 넓힘 — 단기 5일선 -3~+6%, 중기 20일선 -3~+8%
  · 손절 버퍼를 넓힘 — 단기 5일선 -4%, 중기 20일선 -6% (일중 변동으로 조기 이탈 방지)
  · 단기 모멘텀 기준 20일 +15%
  · 한 종목은 단기 조건을 먼저 보고, 아니면 중기로 분류한다(주식과 동일).

공통 자격(둘 다 만족해야 후보)
  · 신호: 매수 우위(신호 점수 2 이상)
  · 추세: 현재가 > 60일선, RSI < 75
  · 과거 신호 백테스트: 표본이 충분하면 승률 30% 이상 & 누적 수익률 0% 초과

추천은 점수(rank_score) 순으로 최대 COIN_MAX_PICKS 개(단기·중기 각 최소 1자리 보장)만 남긴다.
"""
from __future__ import annotations

import curate

SHORT = "short"
MID = "mid"

COIN_MAX_PICKS = 15         # 전체 코인 스윙 추천 상한
MIN_PER_KIND = 1            # 후보가 있으면 단기·중기 한 자리씩은 남긴다

MIN_WIN_RATE = 30.0         # 과거 신호 승률 하한(%)
MAX_RSI = 75                # 과열 제외(코인은 주식 70보다 여유)
SHORT_NEAR_MIN = -3.0       # 5일선 아래로는 이만큼까지 '눌림'
SHORT_NEAR_MAX = 6.0        # 5일선 위로는 이만큼까지 '눌림'으로 본다(%)
SHORT_MOM_MIN = 15.0        # 단기 모멘텀형 최소 20일 상승률(%)
SHORT_MOM_MAX_D5 = 10.0
MID_NEAR_MIN = -3.0         # 20일선 아래로는 이만큼까지 '눌림 지지'
MID_NEAR_MAX = 8.0          # 20일선 위로는 이만큼까지 '눌림 지지'로 본다(%)
MID_STRONG_MAX_D20 = 10.0
MID_STRONG_WIN_RATE = 50.0

SHORT_STOP_BUFFER = 0.96    # 5일선 종가 이탈 판정 여유(코인 -4%)
SHORT_ENTRY_LOW = 0.98
SHORT_ENTRY_HIGH = 1.04
MID_STOP_BUFFER = 0.94      # 20일선 종가 이탈 판정 여유(코인 -6%)
MID_ENTRY_LOW = 0.98
MID_ENTRY_HIGH = 1.05

SWING_RULE_TEXT = (
    "매수 우위(점수 2↑·60일선 위·RSI<75) + 과거 신호 승률 30%↑·누적 수익률 + & "
    "5일선>20일선이면 단기(며칠~2주, 5일선 눌림/모멘텀·손절 5일선 -4%), "
    "20일선>60일선 우상향이면 중기(2~4주, 20일선 지지·손절 20일선 -6%). "
    "점수 상위 15코인까지(단기·중기 각 1자리 보장)"
)

LABELS = {
    SHORT: {"label": "단기 스윙", "period": "며칠~2주", "emoji": "🔥"},
    MID: {"label": "중기 스윙", "period": "2~4주", "emoji": "📈"},
}


def _clip(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def _round_price(v):
    """원화 코인 가격 — 1원 미만은 소수 4자리, 그 위는 정수."""
    if v is None:
        return None
    v = float(v)
    if v >= 100:
        return int(round(v))
    if v >= 1:
        return round(v, 2)
    return round(v, 4)


def _pct(v, digits: int = 1):
    return None if v is None else round(float(v), digits)


def _rsi_text(v, digits: int = 0) -> str:
    """이유 문구용 RSI — 75/30 경계에서 반올림으로 오해하지 않게 그 근처만 소수 한 자리."""
    if v is None:
        return "—"
    if 74.0 <= v < 75.0 or 30.0 < v <= 31.0:
        return f"{v:.1f}"
    return f"{v:.{digits}f}"


def evaluate(coin: dict, market: str | None = None) -> dict | None:
    """코인 하나의 스윙 판정. 일봉이 없으면 None.

    coin 은 public/data/coins.json 의 item(또는 상세 파일)이며, candles 와
    signalBacktest(backtest.py 결과)를 함께 담고 있어야 한다.
    """
    if not coin:
        return None
    candles = coin.get("candles") or []
    closes = curate.closes_of(candles)
    mkt = str(market or coin.get("market") or "").upper()
    sym = str(coin.get("symbol") or (mkt.split("-")[1] if "-" in mkt else mkt)).upper()
    name = coin.get("name") or sym
    if len(closes) < 2:
        return {
            "symbol": sym,
            "name": name,
            "market": "COIN",
            "kind": None,
            "skip": f"일봉 {len(closes)}개 — 스윙 판정에 부족",
        }

    currency = "KRW"
    price = closes[-1]

    ma5_s = curate.sma(closes, 5)
    ma20_s = curate.sma(closes, 20)
    ma60_s = curate.sma(closes, 60)
    ma5, ma20, ma60 = ma5_s[-1], ma20_s[-1], ma60_s[-1]
    rsi_vals = curate.rsi(closes, curate.RSI_PERIOD)
    rsi = rsi_vals[-1] if rsi_vals else None
    mom = curate.momentum(candles)
    sig = curate.signal_state(candles) or {}

    bt = coin.get("signalBacktest") or {}
    win_rate = bt.get("winRate")
    total_return = bt.get("totalReturn")
    enough = bool(bt.get("enough"))

    out = {
        "symbol": sym,
        "market": "COIN",
        "name": name,
        "price": price,
        "ma5": ma5,
        "ma20": ma20,
        "ma60": ma60,
        "rsi": _pct(rsi),
        "momentum20": _pct(mom),
        "d5": _pct((price / ma5 - 1) * 100) if ma5 else None,
        "d20": _pct((price / ma20 - 1) * 100) if ma20 else None,
        "ma20Up": bool(ma20 is not None and len(ma20_s) > 6 and ma20_s[-6] is not None and ma20 > ma20_s[-6]),
        "score": sig.get("score"),
        "signal": sig.get("level"),
        "winRate": _pct(win_rate),
        "totalReturn": _pct(total_return, 2),
        "trades": bt.get("trades"),
        "enough": enough,
        "kind": None,
        "skip": None,
    }

    # ── 공통 자격 ──────────────────────────────────────────────
    if ma5 is None or ma20 is None or ma60 is None:
        out["skip"] = f"일봉 {len(closes)}개 — 60일선 계산에 부족"
        return out
    if price <= ma60:
        out["skip"] = "현재가 60일선 아래"
        return out
    if rsi is not None and rsi >= MAX_RSI:
        out["skip"] = f"RSI {rsi:.1f} 과열 — 추격 매수 자제"
        return out
    if sig.get("level") != "buy" or (sig.get("score") or 0) < 2:
        out["skip"] = f"신호 {sig.get('label') or '중립'}(점수 {sig.get('score') or 0}) — 매수 우위 아님"
        return out
    if enough:
        if win_rate is not None and win_rate < MIN_WIN_RATE:
            out["skip"] = f"과거 신호 승률 {win_rate:.1f}% (30% 미달)"
            return out
        if total_return is not None and total_return <= 0:
            out["skip"] = f"과거 신호 누적 {total_return:+.1f}% (수익 구간 아님)"
            return out

    d5, d20 = out["d5"], out["d20"]
    mom_v = mom if mom is not None else 0.0

    short_ev = None
    mid_ev = None

    # ── 단기 스윙 (며칠~2주) ────────────────────────────────────
    if ma5 > ma20:
        near_ma5 = d5 is not None and SHORT_NEAR_MIN <= d5 <= SHORT_NEAR_MAX
        momentum_led = mom_v >= SHORT_MOM_MIN and d5 is not None and 0 <= d5 <= SHORT_MOM_MAX_D5
        if near_ma5 or momentum_led:
            parts = ["5일선 눌림" if near_ma5 else f"단기 모멘텀(20일 {mom_v:+.1f}%)"]
            parts.append(f"승률 {win_rate:.1f}%" if win_rate is not None else "표본 부족")
            if rsi is not None:
                parts.append(f"RSI {_rsi_text(rsi)}")
            short_ev = {
                "reason": " · ".join(parts),
                "entryLow": _round_price(ma5 * SHORT_ENTRY_LOW),
                "entryHigh": _round_price(ma5 * SHORT_ENTRY_HIGH),
                "entryBasis": "5일선 부근 눌림 구간",
                "stop": _round_price(ma5 * SHORT_STOP_BUFFER),
                "stopBasis": "5일선 이탈(종가)",
            }

    # ── 중기 스윙 (2~4주) ──────────────────────────────────────
    if ma20 > ma60 and out["ma20Up"]:
        near_ma20 = d20 is not None and MID_NEAR_MIN <= d20 <= MID_NEAR_MAX
        win_led = (
            win_rate is not None
            and win_rate >= MID_STRONG_WIN_RATE
            and d20 is not None
            and MID_NEAR_MIN <= d20 <= MID_STRONG_MAX_D20
            and mom_v > 0
        )
        if near_ma20 or win_led:
            parts = ["20일선 지지" if near_ma20 else f"승률 {win_rate:.1f}% 추세 지속"]
            if win_rate is not None and not win_led:
                parts.append(f"승률 {win_rate:.1f}%")
            if rsi is not None:
                parts.append(f"RSI {_rsi_text(rsi)}")
            if mom is not None:
                parts.append(f"20일 {mom:+.1f}%")
            mid_ev = {
                "reason": " · ".join(parts),
                "entryLow": _round_price(ma20 * MID_ENTRY_LOW),
                "entryHigh": _round_price(ma20 * MID_ENTRY_HIGH),
                "entryBasis": "20일선 지지 구간",
                "stop": _round_price(ma20 * MID_STOP_BUFFER),
                "stopBasis": "20일선 이탈(종가)",
            }

    # 분류 우선순위 — 5일선 위에서 눌린 단기형은 단기, 5일선 아래로 내려와
    # 20일선에 붙은 경우는 중기 눌림으로 본다(주식과 같은 규칙).
    if short_ev and (d5 is not None and d5 >= 0):
        chosen, kind = short_ev, SHORT
    elif mid_ev:
        chosen, kind = mid_ev, MID
    elif short_ev:
        chosen, kind = short_ev, SHORT
    else:
        chosen, kind = None, None

    if chosen:
        out.update(chosen)
        out["kind"] = kind
        return _finish(out, price)

    # ── 왜 안 뽑혔는지 한 줄 ───────────────────────────────────
    mid_ok = ma20 > ma60 and out["ma20Up"]
    over5 = d5 is not None and d5 > SHORT_NEAR_MAX
    over20 = d20 is not None and d20 > MID_NEAR_MAX
    below5 = d5 is not None and d5 < SHORT_NEAR_MIN
    below20 = d20 is not None and d20 < MID_NEAR_MIN
    if ma5 <= ma20:
        out["skip"] = "5·20일선 역배열 — 단기 추세 아님"
    elif not mid_ok:
        out["skip"] = "20일선이 60일선 아래이거나 우상향 아님 — 중기 추세 아님"
    elif over5 and over20:
        out["skip"] = f"이동평균에서 떨어져 눌림 아님(5일선 {d5:+.1f}% · 20일선 {d20:+.1f}%)"
    elif over5:
        out["skip"] = f"5일선에서 {d5:+.1f}% 떨어져 눌림 아님"
    elif over20:
        out["skip"] = f"20일선에서 {d20:+.1f}% 떨어져 눌림 아님"
    elif below5 and below20:
        out["skip"] = "5일선·20일선 아래로 내려옴 — 눌림이 아니라 추세 이탈"
    else:
        out["skip"] = "단기·중기 스윙 조건 미달"
    return out


def _finish(out: dict, price: float) -> dict:
    """공통 표시 필드(손실 폭·현재가 위치)를 붙인다."""
    low, high, stop = out.get("entryLow"), out.get("entryHigh"), out.get("stop")
    if low is not None and high is not None and stop is not None:
        if high < low:
            low, high = high, low
        step = 0.0001 if low < 1 else 0.01 if low < 100 else 1
        if stop >= low:
            stop = low - step
        out["entryLow"], out["entryHigh"], out["stop"] = low, high, _round_price(stop)
    if high and stop:
        out["riskPct"] = _pct((high - stop) / high * 100)
    if high:
        out["aboveEntryPct"] = _pct((price / high - 1) * 100)
    out["skip"] = None
    return out


def rank_score(ev: dict) -> float:
    """같은 종류 안에서의 우선순위 — 승률·모멘텀·눌림 위치·누적 수익률."""
    kind = ev.get("kind")
    wr = float(ev.get("winRate") or 0)
    mom = _clip(float(ev.get("momentum20") or 0), -15, 40)
    tr = _clip(float(ev.get("totalReturn") or 0), 0, 200)
    score = float(ev.get("score") or 0)
    d = ev.get("d5") if kind == SHORT else ev.get("d20")
    near = max(0.0, 4.0 - abs(float(d if d is not None else 10) - 1.0))
    weight = 1.0 if kind == SHORT else 0.8
    return round(wr * 0.6 + mom * weight + near * 8 + tr * 0.05 + score * 2, 4)


def pick(evaluations, limit: int = COIN_MAX_PICKS) -> dict:
    """점수 상위 코인만 고른다(단기·중기 각 최소 1자리 보장)."""
    evs = list(evaluations.values()) if isinstance(evaluations, dict) else list(evaluations or [])
    evs = [e for e in evs if e and e.get("kind") in (SHORT, MID)]
    buckets: dict[str, list] = {}
    for ev in evs:
        buckets.setdefault(ev["kind"], []).append(ev)

    def _key(e: dict):
        return (-rank_score(e), str(e.get("symbol")))

    chosen: list[dict] = []
    rest: list[dict] = []
    for kind in (SHORT, MID):
        rows = sorted(buckets.get(kind) or [], key=_key)
        if not rows:
            continue
        if MIN_PER_KIND > 0 and len(chosen) < limit:
            chosen.append(rows[0])
            rest.extend(rows[1:])
        else:
            rest.extend(rows)
    rest.sort(key=_key)
    chosen.extend(rest[: max(0, limit - len(chosen))])
    chosen.sort(key=_key)

    picked: dict[str, dict] = {}
    for ev in chosen:
        ev = dict(ev)
        ev["rankScore"] = rank_score(ev)
        picked[ev["symbol"]] = ev
    return {"picks": picked, "count": len(picked),
            "shortCount": sum(1 for e in chosen if e["kind"] == SHORT),
            "midCount": sum(1 for e in chosen if e["kind"] == MID)}


def payload(ev: dict) -> dict:
    """coins.json 종목에 실을 스윙 정보(짧게)."""
    kind = ev.get("kind")
    meta = LABELS.get(kind, {})
    return {
        "type": kind,
        "label": meta.get("label"),
        "period": meta.get("period"),
        "reason": ev.get("reason") or "",
        "entryLow": ev.get("entryLow"),
        "entryHigh": ev.get("entryHigh"),
        "entryBasis": ev.get("entryBasis"),
        "stop": ev.get("stop"),
        "stopBasis": ev.get("stopBasis"),
        "riskPct": ev.get("riskPct"),
        "aboveEntryPct": ev.get("aboveEntryPct"),
        "winRate": ev.get("winRate"),
        "rsi": ev.get("rsi"),
        "momentum20": ev.get("momentum20"),
        "score": ev.get("rankScore"),
    }


def apply(items, evaluations) -> dict:
    """items 에 스윙 필드(swing) 또는 비추천 사유(swingSkip)를 채운다(제자리 수정)."""
    evs = evaluations if isinstance(evaluations, dict) else {
        e["symbol"]: e for e in (evaluations or []) if e and e.get("symbol")
    }
    result = pick(evs)
    picks = result["picks"]
    for item in items or []:
        sym = str(item.get("symbol") or "").upper()
        ev = evs.get(sym)
        if not ev:
            if "swing" not in item and not item.get("swingSkip"):
                item["swingSkip"] = "시세 데이터 없음 — 스윙 판정 불가"
            continue
        if sym in picks:
            item["swing"] = payload(picks[sym])
            item.pop("swingSkip", None)
        else:
            item.pop("swing", None)
            item["swingSkip"] = ev.get("skip") or "스윙 조건 미달"
    return result


def meta(result: dict, updated_at: str | None = None) -> dict:
    """coins.json 최상위 스윙 요약."""
    picks = result.get("picks") or {}
    return {
        "updatedAt": updated_at,
        "rule": SWING_RULE_TEXT,
        "count": len(picks),
        "shortCount": result.get("shortCount", 0),
        "midCount": result.get("midCount", 0),
        "maxPicks": COIN_MAX_PICKS,
        "symbols": {k: v.get("type") for k, v in picks.items()},
    }


def summary(result: dict, evs: dict | None = None) -> str:
    """Actions 로그·보고용 요약(단기/중기 코인)."""
    evs = evs or {}
    picks = result.get("picks") or {}
    bits = []
    for kind, title in ((SHORT, "단기"), (MID, "중기")):
        names = []
        for sym, ev in picks.items():
            if ev.get("kind") != kind:
                continue
            names.append(f"{sym}({(evs.get(sym) or ev).get('name') or sym})")
        bits.append(f"{title} {len(names)}: {', '.join(names) if names else '없음'}")
    return "코인 스윙 — " + " · ".join(bits)


if __name__ == "__main__":  # pragma: no cover - 빠른 확인용
    import json
    import os

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "public", "data", "coins.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    evs = {}
    for item in data.get("items") or []:
        detail_path = os.path.join(root, "public", "data", "c", item["symbol"] + ".json")
        coin = item
        if os.path.exists(detail_path):
            with open(detail_path, encoding="utf-8") as f:
                coin = json.load(f)
        evs[item["symbol"]] = evaluate(coin, item.get("market"))
    res = apply(data.get("items") or [], evs)
    print(summary(res, evs))
