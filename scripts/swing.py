#!/usr/bin/env python3
"""스윙 추천 규칙 — 단기(며칠~2주) / 중기(2~4주) 선별 (표준 라이브러리만 사용)

사이트(index.json)와 한투 스윙 봇이 같은 일봉 지표·백테스트 승률을 보도록, 판정에 쓰는
이동평균·RSI·신호 점수는 curate.py(utils.js 와 같은 계산)와 신호 백테스트(backtest.py) 결과를
그대로 쓴다.

공통 자격(둘 다 만족해야 후보)
  · 신호: 매수 우위(신호 점수 2 이상) — 5·20일 정배열·60일선 위·RSI 중립이 겹친 상태
  · 추세: 현재가 > 60일선, RSI(14) < 70 (과열 제외)
  · 과거 신호 백테스트: 표본이 충분하면(signalEnough) 승률 30% 이상 & 누적 수익률 0% 초과
    (한투 스윙 봇의 후보 필터와 같은 기준)
  · ETF(KODEX·TIGER·SCHD 등)는 종목 스윙이 아니라서 뺀다.

단기 스윙 (며칠~2주) — 5일선 > 20일선 정배열
  · 5일선 부근 눌림: 현재가가 5일선 -2% ~ +4%
  · 또는 단기 모멘텀형: 20일 상승률 10% 이상이고 5일선 +8% 이내(과하게 뜨지 않은 상태)
  · 이탈/손절 기준선: 5일선(종가 기준, -1.5% 버퍼)

중기 스윙 (2~4주) — 20일선 > 60일선, 20일선이 5일 전보다 위(우상향)
  · 20일선 부근 눌림 지지: 현재가가 20일선 -2% ~ +6%
  · 또는 승률 높은 추세 지속형: 과거 승률 50% 이상이고 20일선 +8% 이내에서 상승 지속
  · 이탈/손절 기준선: 20일선(종가 기준, -3% 버퍼)

한 종목은 단기 조건을 먼저 보고, 아니면 중기로 분류한다. 시장(국내·미국)별로
점수(rank_score) 상위 국내 12종목·미국 10종목까지만 남기고(단기·중기 각 최소 1자리 보장)
나머지는 비추천 사유 한 줄을 남긴다. 자격 기준은 그대로 두고 후보 수만 넓힌 것이다.
"""
from __future__ import annotations

import curate  # 같은 폴더의 지표 계산

SHORT = "short"
MID = "mid"

# 시장별 스윙 추천 총량 — 2026-12-08 사용자 요청: 자본금을 늘리지 않고도 실전 표본을
# 쌓을 수 있게 국내 12 · 미국 10종목까지. 자격(신호·과거 성과·눌림)은 그대로 두고
# 점수(rank_score) 높은 순으로 이만큼만 남긴다.
MAX_PER_MARKET = {"KR": 12, "US": 10}
DEFAULT_MAX_PER_MARKET = 12
MIN_PER_KIND = 1            # 후보가 있으면 단기·중기 한 자리씩은 남긴다

MIN_WIN_RATE = 30.0     # 과거 신호 승률 하한(%)
MAX_RSI = 70            # 과열 제외
SHORT_NEAR_MIN = -1.5   # 5일선 아래로는 이만큼까지 '눌림'(손절 버퍼와 같은 선)
SHORT_NEAR_MAX = 4.0    # 5일선 위로는 이만큼까지 '눌림'으로 본다(%)
SHORT_MOM_MIN = 10.0    # 단기 모멘텀형 최소 20일 상승률(%)
SHORT_MOM_MAX_D5 = 8.0
MID_NEAR_MIN = -2.0     # 20일선 아래로는 이만큼까지 '눌림 지지'
MID_NEAR_MAX = 6.0      # 20일선 위로는 이만큼까지 '눌림 지지'로 본다(%)
MID_STRONG_MAX_D20 = 8.0
MID_STRONG_WIN_RATE = 50.0

SHORT_STOP_BUFFER = 0.985   # 5일선 종가 이탈 판정 여유
SHORT_ENTRY_LOW = 0.99
SHORT_ENTRY_HIGH = 1.025
MID_STOP_BUFFER = 0.97      # 20일선 종가 이탈 판정 여유
MID_ENTRY_LOW = 0.99
MID_ENTRY_HIGH = 1.03

SWING_RULE_TEXT = (
    "매수 우위(점수 2↑·60일선 위·RSI<70) + 과거 신호 승률 30%↑·누적 수익률 + & "
    "5일선>20일선이면 단기(며칠~2주, 5일선 눌림/모멘텀·손절 5일선), "
    "20일선>60일선 우상향이면 중기(2~4주, 20일선 지지·손절 20일선). "
    "시장별 점수 상위 국내 12·미국 10종목까지(단기·중기 각 1자리 보장), ETF 제외"
)

LABELS = {
    SHORT: {"label": "단기 스윙", "period": "며칠~2주", "emoji": "🔥"},
    MID: {"label": "중기 스윙", "period": "2~4주", "emoji": "📈"},
}


# --------------------------------------------------------------------------- #
# 작은 도우미
# --------------------------------------------------------------------------- #
def _clip(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def _round_price(v, currency: str | None = None):
    """표시용 가격 반올림. 원화는 정수, 달러는 크기에 따라 소수점."""
    if v is None:
        return None
    v = float(v)
    if str(currency or "").upper() == "KRW":
        return int(round(v))
    if abs(v) >= 1000:
        return round(v, 1)
    if abs(v) >= 10:
        return round(v, 2)
    return round(v, 4)


def _pct(v, digits: int = 1):
    return None if v is None else round(float(v), digits)


def _rsi_text(v, digits: int = 0) -> str:
    """이유 문구용 RSI — 70/30 경계에서 반올림으로 오해하지 않게 그 근처만 소수 한 자리."""
    if v is None:
        return "—"
    if 69.0 <= v < 70.0 or 30.0 < v <= 31.0:
        return f"{v:.1f}"
    return f"{v:.{digits}f}"


def market_of(symbol: str) -> str:
    return curate.market_of(symbol)


def is_etf(name: str) -> bool:
    """ETF/지수 상품은 종목 스윙 추천에서 뺀다."""
    n = str(name or "").upper()
    if not n:
        return False
    if "ETF" in n:
        return True
    return any(tag in n for tag in ("KODEX", "TIGER", "ARIRANG", "KBSTAR", "HANARO",
                                    "SPDR", "ISHARES", "VANGUARD", "PROSHARES"))


# --------------------------------------------------------------------------- #
# 종목 하나 판정
# --------------------------------------------------------------------------- #
def evaluate(stock: dict, symbol: str | None = None) -> dict | None:
    """종목 하나의 스윙 판정. 일봉이 없으면 None.

    돌려주는 dict 는 판정 재료(이동평균·RSI·승률·거리)와 결과(kind·reason·entry·stop·
    skip)를 모두 담는다. 여러 종목을 모아 시장별 상한을 적용하는 일은 pick() 이 한다.
    """
    if not stock:
        return None
    candles = stock.get("candles") or []
    closes = curate.closes_of(candles)
    sym = str(symbol or stock.get("symbol") or "").upper()
    if len(closes) < 2:
        return {
            "symbol": sym,
            "name": stock.get("name") or sym,
            "market": stock.get("market") or market_of(sym),
            "kind": None,
            "skip": f"일봉 {len(closes)}개 — 스윙 판정에 부족",
        }

    market = stock.get("market") or market_of(sym)
    name = stock.get("name") or sym
    currency = stock.get("currency") or ("KRW" if market == "KR" else "USD")
    price = closes[-1]

    ma5_s = curate.sma(closes, 5)
    ma20_s = curate.sma(closes, 20)
    ma60_s = curate.sma(closes, 60)
    ma5, ma20, ma60 = ma5_s[-1], ma20_s[-1], ma60_s[-1]
    rsi_vals = curate.rsi(closes, curate.RSI_PERIOD)
    rsi = rsi_vals[-1] if rsi_vals else None
    mom = curate.momentum(candles)
    sig = curate.signal_state(candles) or {}

    bt = stock.get("signalBacktest") or {}
    win_rate = bt.get("winRate")
    total_return = bt.get("totalReturn")
    enough = bool(bt.get("enough"))

    out = {
        "symbol": sym,
        "name": name,
        "market": market,
        "price": price,
        "ma5": ma5,
        "ma20": ma20,
        "ma60": ma60,
        "rsi": _pct(rsi),
        "momentum20": _pct(mom),
        "d5": _pct((price / ma5 - 1) * 100) if ma5 else None,
        "d20": _pct((price / ma20 - 1) * 100) if ma20 else None,
        "ma20Up": bool(ma20 is not None and len(ma20_s) > 6 and ma20_s[-6] is not None and ma20 > ma20_s[-6]),
        "ma60Up": bool(ma60 is not None and len(ma60_s) > 11 and ma60_s[-11] is not None and ma60 > ma60_s[-11]),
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
    if is_etf(name):
        out["skip"] = "ETF — 개별 종목 스윙 추천에서 제외"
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
                "entryLow": _round_price(ma5 * SHORT_ENTRY_LOW, currency),
                "entryHigh": _round_price(ma5 * SHORT_ENTRY_HIGH, currency),
                "entryBasis": "5일선 부근 눌림 구간",
                "stop": _round_price(ma5 * SHORT_STOP_BUFFER, currency),
                "stopBasis": "5일선 이탈(종가)",
                "currency": currency,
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
                "entryLow": _round_price(ma20 * MID_ENTRY_LOW, currency),
                "entryHigh": _round_price(ma20 * MID_ENTRY_HIGH, currency),
                "entryBasis": "20일선 지지 구간",
                "stop": _round_price(ma20 * MID_STOP_BUFFER, currency),
                "stopBasis": "20일선 이탈(종가)",
                "currency": currency,
            }

    # 분류 우선순위 — 5일선 위(양전)에서 눌린 단기형은 단기, 5일선 아래로 내려와
    # 20일선에 붙은 경우는 중기 눌림으로 본다(단기 손절선을 이미 건드린 상태).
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
    elif below5 and not mid_ok:
        out["skip"] = "5일선 아래 · 20일선이 60일선 아래 — 단기·중기 모두 이탈"
    else:
        out["skip"] = "단기·중기 스윙 조건 미달"
    return out


def _finish(out: dict, price: float) -> dict:
    """공통 표시 필드(손실 폭·현재가 위치)를 붙인다."""
    currency = out.pop("currency", None)
    # 반올림 뒤에도 손절선이 매수 구간 아래에 오게 한 단계씩 내린다(저가 종목 보호)
    step = 1 if str(currency or "").upper() == "KRW" else 0.01
    low, high, stop = out.get("entryLow"), out.get("entryHigh"), out.get("stop")
    if low is not None and high is not None and stop is not None:
        if high < low:
            low, high = high, low
        if stop >= low:
            stop = low - step
        stop = int(round(stop)) if isinstance(low, int) and isinstance(high, int) else round(stop, 2)
        out["entryLow"], out["entryHigh"], out["stop"] = low, high, stop
    if high and stop:
        out["riskPct"] = _pct((high - stop) / high * 100)
    if high:
        out["aboveEntryPct"] = _pct((price / high - 1) * 100)
    out["skip"] = None
    return out


# --------------------------------------------------------------------------- #
# 여러 종목 → 시장별 선별
# --------------------------------------------------------------------------- #
def rank_score(ev: dict) -> float:
    """같은 종류 안에서의 우선순위 — 승률·모멘텀·눌림 위치·누적 수익률."""
    kind = ev.get("kind")
    wr = float(ev.get("winRate") or 0)
    mom = _clip(float(ev.get("momentum20") or 0), -10, 25)
    tr = _clip(float(ev.get("totalReturn") or 0), 0, 100)
    score = float(ev.get("score") or 0)
    d = ev.get("d5") if kind == SHORT else ev.get("d20")
    near = max(0.0, 3.0 - abs(float(d if d is not None else 10) - 1.0))
    weight = 1.0 if kind == SHORT else 0.8
    return round(wr * 0.6 + mom * weight + near * 8 + tr * 0.05 + score * 2, 4)


def pick(evaluations) -> dict:
    """시장별 점수 상위 종목만 고른다(국내 12 · 미국 10).

    평가 목록(또는 {symbol: 평가} dict) → {"picks": {sym: 평가}, "byMarket": {...}}

    단기·중기를 한 점수판에 놓고 자르면 한 종류가 통째로 빠질 수 있어, 후보가 있는
    종류마다 최소 한 자리를 먼저 배정한 뒤 남은 자리를 점수 순으로 채운다.
    """
    evs = list(evaluations.values()) if isinstance(evaluations, dict) else list(evaluations or [])
    evs = [e for e in evs if e]
    buckets: dict[tuple, list] = {}
    for ev in evs:
        if ev.get("kind") not in (SHORT, MID):
            continue
        buckets.setdefault((ev.get("market"), ev["kind"]), []).append(ev)

    def _key(e: dict):
        return (-rank_score(e), str(e.get("symbol")))

    picked: dict[str, dict] = {}
    by_market: dict[str, dict] = {}
    for market in sorted({m for (m, _k) in buckets}):
        limit = int(MAX_PER_MARKET.get(market, DEFAULT_MAX_PER_MARKET))
        chosen: list[dict] = []
        rest: list[dict] = []
        for kind in (SHORT, MID):
            rows = sorted(buckets.get((market, kind)) or [], key=_key)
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
        slot = by_market.setdefault(market, {SHORT: [], MID: []})
        for ev in chosen:
            ev = dict(ev)
            ev["rankScore"] = rank_score(ev)
            picked[ev["symbol"]] = ev
            slot[ev["kind"]].append(ev["symbol"])
    return {"picks": picked, "byMarket": by_market}


def payload(ev: dict) -> dict:
    """index.json 종목에 실을 스윙 정보(짧게)."""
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
    """index.json 종목 목록에 스윙 필드를 채운다(제자리 수정).

    evaluations 에 없는 종목(이번에 시세를 못 받은 종목)은 예전 값을 그대로 둔다.
    추천은 item["swing"], 나머지는 item["swingSkip"] 한 줄.
    """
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
    """index.json 최상위에 실을 스윙 요약(규칙·시장별 종목)."""
    picks = result.get("picks") or {}
    markets = {}
    for market, slot in (result.get("byMarket") or {}).items():
        markets[market] = {kind: list(slot.get(kind) or []) for kind in (SHORT, MID)}
    return {
        "updatedAt": updated_at,
        "rule": SWING_RULE_TEXT,
        "count": len(picks),
        "shortCount": sum(len(v.get(SHORT) or []) for v in markets.values()),
        "midCount": sum(len(v.get(MID) or []) for v in markets.values()),
        "markets": markets,
    }


def summary(result: dict, evs: dict | None = None) -> str:
    """Actions 로그·보고용 요약(시장별 단기/중기 종목)."""
    evs = evs or {}
    by_market = result.get("byMarket") or {}
    lines = []
    for market in ("KR", "US"):
        slot = by_market.get(market) or {}
        bits = []
        for kind, title in ((SHORT, "단기"), (MID, "중기")):
            syms = slot.get(kind) or []
            names = []
            for s in syms:
                ev = (result.get("picks") or {}).get(s) or evs.get(s) or {}
                names.append(f"{s}({ev.get('name') or s})" if ev.get("name") else s)
            bits.append(f"{title} {len(syms)}: {', '.join(names) if names else '없음'}")
        lines.append(("국내" if market == "KR" else "미국") + " — " + " · ".join(bits))
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover - 빠른 확인용
    import json
    import os
    import sys

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    index_path = os.path.join(root, "public", "data", "index.json")
    with open(index_path, encoding="utf-8") as f:
        index = json.load(f)
    evs = {}
    for item in index.get("items") or []:
        sym = item.get("symbol")
        path = os.path.join(root, "public", "data", "s", str(sym) + ".json")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            stock = json.load(f)
        evs[sym] = evaluate(stock, sym)
    res = apply(index.get("items") or [], evs)
    print(summary(res, evs))
    if len(sys.argv) > 1 and sys.argv[1] == "--write":
        with open(index_path, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
        print(f"· {index_path} 다시 씀")
