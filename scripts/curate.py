#!/usr/bin/env python3
"""종목 목록 자동 관리 규칙 (표준 라이브러리만 사용)

사이트의 신호 판정(public/assets/js/utils.js 의 signalState)과 같은 이동평균·RSI 정의를
파이썬으로 옮겨, 서버에서도 같은 기준으로 '상승 추세' / '하락 추세'를 가른다.

  · 상승 추세(편입 후보): 5일선 > 20일선 정배열 AND 현재가 > 60일선 AND RSI(14) < 70
  · 하락 추세(제외 대상): 5일선 < 20일선 역배열 AND 현재가 < 60일선
  · 그 밖은 중립 — 현재 목록에 있으면 유지하고, 새로 넣지는 않는다.
  · 일봉이 모자라거나 시세를 못 받은 종목은 판정하지 않고 그대로 둔다(잘못 삭제 방지).

이 파일은 네트워크를 쓰지 않는다. 시세·후보 수집은 fetch_stocks.py 가 맡고,
여기서는 판정과 목록 계획(유지/편입/제외)만 세운다.
"""

from __future__ import annotations

import math
import re

# --------------------------------------------------------------------------- #
# 기본값
# --------------------------------------------------------------------------- #
MIN_UNIVERSE = 30      # 목록이 이보다 작아지면 하락 제외를 멈추고 위에서 채운다
MAX_UNIVERSE = 150     # 목록 상한 (수집 시간 보호)
MAX_ADD = 30           # 한 번에 새로 편입하는 최대 종목 수
DEFAULT_COUNT = 8      # symbols.json 의 defaults(첫 화면 기본 묶음) 크기
DEFAULT_MIN_KR = 2     # 기본 묶음에 최소한 남길 국내 종목 수
DEFAULT_MIN_US = 2     # 기본 묶음에 최소한 남길 미국 종목 수

RSI_PERIOD = 14
OVERHEAT_RSI = 70      # 과열(이 이상이면 편입하지 않음)
LOOKBACK_MOMENTUM = 20  # 20거래일 상승률

KR_MIN_TURNOVER = 10_000_000_000   # 100억원 — 국내 편입 후보 최소 거래대금
US_MIN_TURNOVER = 30_000_000       # $30M — 미국 편입 후보 최소 거래대금(달러 거래대금)

RULE_TEXT = (
    "상승 추세(5일선>20일선 정배열 & 현재가>60일선 & RSI<70) 종목만 편입, "
    "하락 추세(5일선<20일선 역배열 & 현재가<60일선) 종목은 예외 없이 제외"
)


# --------------------------------------------------------------------------- #
# 지표 (utils.js 와 같은 계산)
# --------------------------------------------------------------------------- #
def closes_of(candles) -> list[float]:
    """[{t,o,h,l,c,v}] → 유한한 종가 리스트."""
    out: list[float] = []
    for c in candles or []:
        if not isinstance(c, dict):
            continue
        try:
            v = float(c.get("c"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(v) and v > 0:
            out.append(v)
    return out


def sma(values, period: int) -> list[float | None]:
    """단순이동평균. 앞부분은 None (utils.js 의 sma 와 동일)."""
    out: list[float | None] = [None] * len(values)
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= period:
            total -= values[i - period]
        if i >= period - 1:
            out[i] = total / period
    return out


def rsi(values, period: int = RSI_PERIOD) -> list[float | None]:
    """Wilder 방식 RSI (utils.js 의 rsi 와 동일)."""
    out: list[float | None] = [None] * len(values)
    if len(values) <= period:
        return out
    gain = 0.0
    loss = 0.0
    for i in range(1, period + 1):
        d = values[i] - values[i - 1]
        if d >= 0:
            gain += d
        else:
            loss -= d
    avg_gain = gain / period
    avg_loss = loss / period
    out[period] = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
    for i in range(period + 1, len(values)):
        d = values[i] - values[i - 1]
        g = d if d > 0 else 0.0
        l = -d if d < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
        out[i] = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
    return out


def _fmt1(v) -> str:
    return "—" if v is None else f"{float(v):.1f}"


def _rsi_zone(v):
    if v is None:
        return None
    if v >= OVERHEAT_RSI:
        return "over"
    if v <= 30:
        return "under"
    return "neutral"


def momentum(candles, lookback: int = LOOKBACK_MOMENTUM) -> float | None:
    """최근 lookback 거래일 상승률(%)."""
    closes = closes_of(candles)
    if len(closes) <= lookback:
        return None
    past = closes[-1 - lookback]
    if not past:
        return None
    return (closes[-1] / past - 1) * 100


def signal_state(candles) -> dict | None:
    """utils.js signalState 와 같은 점수·라벨 계산 (사이트 배지와 같은 기준)."""
    closes = closes_of(candles)
    if not closes:
        return None
    n = len(closes) - 1
    price = closes[n]
    ma5 = sma(closes, 5)[n]
    ma20 = sma(closes, 20)[n]
    ma60 = sma(closes, 60)[n]
    rv = rsi(closes, RSI_PERIOD)[n]

    score = 0
    parts: list[str] = []
    if ma5 is not None and ma20 is not None:
        if ma5 > ma20:
            score += 1
            parts.append("5·20일 정배열")
        elif ma5 < ma20:
            score -= 1
            parts.append("5·20일 역배열")
        else:
            parts.append("5·20일 일치")
    else:
        parts.append("5·20일 확인 중")

    if ma60 is not None:
        if price > ma60:
            score += 1
            parts.append("60일선 위")
        elif price < ma60:
            score -= 1
            parts.append("60일선 아래")

    zone = _rsi_zone(rv)
    if zone == "over":
        score -= 1
        parts.append(f"RSI {_fmt1(rv)} 과매수")
    elif zone == "under":
        score += 1
        parts.append(f"RSI {_fmt1(rv)} 과매도")
    elif zone == "neutral":
        parts.append(f"RSI {_fmt1(rv)} 중립")

    level = "buy" if score >= 2 else "sell" if score <= -2 else "neutral"
    return {
        "level": level,
        "label": {"buy": "매수 우위", "neutral": "중립", "sell": "매도 주의"}[level],
        "score": score,
        "reason": " · ".join(parts),
        "price": price,
        "ma5": ma5,
        "ma20": ma20,
        "ma60": ma60,
        "rsi": rv,
        "bars": len(closes),
    }


def trend_of(candles) -> dict:
    """추세 판정.

    state
      up    상승 추세  — 5>20 정배열 AND 현재가>60일선 (RSI 과열이면 hot)
      hot   상승이지만 과열(RSI>=70) — 새로 편입하지 않음
      down  하락 추세  — 5<20 역배열 AND 현재가<60일선 → 목록에서 제외
      flat  중립
      none  판정 불가(일봉 부족·시세 없음) → 그대로 유지
    """
    st = signal_state(candles)
    if not st:
        return {"state": "none", "reason": "일봉 없음", "bars": 0}
    price, ma5, ma20, ma60, rv = st["price"], st["ma5"], st["ma20"], st["ma60"], st["rsi"]
    out = {
        "price": price,
        "ma5": ma5,
        "ma20": ma20,
        "ma60": ma60,
        "rsi": rv,
        "bars": st["bars"],
        "momentum20": momentum(candles),
        "score": st["score"],
        "signal": st["level"],
        "reason": st["reason"],
    }
    if ma5 is None or ma20 is None or ma60 is None:
        out.update(state="none", reason=f"일봉 {st['bars']}개 — 60일선 계산에 부족")
        return out
    if ma5 > ma20 and price > ma60:
        if rv is not None and rv >= OVERHEAT_RSI:
            out.update(state="hot", reason=f"과열(RSI {_fmt1(rv)}) — 편입 보류")
        else:
            out.update(state="up")
    elif ma5 < ma20 and price < ma60:
        out.update(state="down")
    else:
        out.update(state="flat")
    return out


def is_up(ev) -> bool:
    return bool(ev) and ev.get("state") == "up"


def is_down(ev) -> bool:
    return bool(ev) and ev.get("state") == "down"


TREND_LABELS = {
    "up": "상승 추세",
    "hot": "과열",
    "down": "하락 추세",
    "flat": "중립",
    "none": "판정 불가",
}


def trend_brief(ev) -> dict | None:
    """index.json 에 실어 보낼 짧은 추세 정보.

    score·signal(매수 우위/중립/매도 주의)은 사이트 상세 화면 배지(utils.js signalState)와
    같은 계산 결과다. 메인 전체 목록이 차트 없이도 같은 배지를 그릴 수 있게 함께 보낸다.
    """
    if not ev or ev.get("state") in (None, "none"):
        return None
    trunc = lambda v: round(float(v), 2) if v is not None else None  # noqa: E731
    return {
        "state": ev["state"],
        "label": TREND_LABELS.get(ev["state"], ev["state"]),
        "reason": ev.get("reason") or "",
        "rsi": trunc(ev.get("rsi")),
        "momentum20": trunc(ev.get("momentum20")),
        "score": ev.get("score"),
        "signal": ev.get("signal"),
    }


def spark_closes(candles, count: int = 30) -> list[float] | None:
    """목록 카드의 미니 스파크라인용 최근 종가 (index.json 크기를 작게 유지)."""
    closes = closes_of(candles)
    if len(closes) < 2:
        return None
    tail = closes[-count:]
    return [round(float(v), 2) for v in tail]


# --------------------------------------------------------------------------- #
# 후보 필터
# --------------------------------------------------------------------------- #
def market_of(symbol: str) -> str:
    s = str(symbol or "").upper()
    return "KR" if s.endswith(".KS") or s.endswith(".KQ") else "US"


def min_turnover_for(symbol: str) -> float:
    return KR_MIN_TURNOVER if market_of(symbol) == "KR" else US_MIN_TURNOVER


_PREFERRED_RE = re.compile(r"(?:\d?우[A-Z]?)$")


def is_preferred_or_odd(name: str) -> bool:
    """우선주(이름이 '우'·'우B'·'2우B'로 끝남)는 주도주 목록에서 뺀다."""
    return bool(_PREFERRED_RE.search(str(name or "").strip()))


def preselect_candidates(candidates, current, kr_limit: int = 30, us_limit: int = 30, unknown_limit: int = 10):
    """추세 판정을 돌릴 후보를 거래대금 순으로 추린다(차트 요청 수를 제한).

    거래대금을 모르는 후보(Yahoo 급상승 목록 등)는 따로 묶어 소수만 덧붙인다.
    """
    current_set = {str(s).upper() for s in current}
    seen = set()
    picked = {"KR": [], "US": []}
    unknown = {"KR": [], "US": []}
    for c in candidates or []:
        sym = str(c.get("symbol") or "").upper()
        if not sym or sym in current_set or sym in seen:
            continue
        if is_preferred_or_odd(c.get("name")):
            continue
        mkt = market_of(sym)
        turnover = c.get("turnover")
        if turnover is None:
            seen.add(sym)
            unknown[mkt].append({**c, "symbol": sym})
            continue
        if float(turnover) < min_turnover_for(sym):
            continue
        # 미국은 달러 거래대금, 국내는 원화 거래대금이라 시장별로 따로 정렬한다.
        seen.add(sym)
        picked[mkt].append({**c, "symbol": sym, "turnover": float(turnover)})
    out = []
    for mkt, limit in (("KR", kr_limit), ("US", us_limit)):
        rows = sorted(picked[mkt], key=lambda x: -float(x.get("turnover") or 0))[:limit]
        out.extend(rows)
    for mkt in ("KR", "US"):
        out.extend(unknown[mkt][:unknown_limit])
    return out


# --------------------------------------------------------------------------- #
# 후보 수집 응답 파싱 (네트워크 없이 테스트 가능하게 분리)
# --------------------------------------------------------------------------- #
def _to_float(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", "").replace("원", "").strip()
    if not s or s in ("-", "N/A", "null"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_naver_ranking(payload, market: str) -> list[dict]:
    """네이버 증권 모바일 시가총액 순위 응답 → 후보 목록.

    accumulatedTradingValue 단위는 '억원'이다.
    """
    suffix = ".KS" if str(market).upper() == "KOSPI" else ".KQ"
    out = []
    for row in (payload or {}).get("stocks") or []:
        code = str(row.get("itemCode") or "").strip()
        if not re.fullmatch(r"\d{6}", code):
            continue
        if str(row.get("stockEndType") or "stock") != "stock":
            continue
        stop = str(((row.get("tradeStopType") or {}).get("text")) or "")
        if "정지" in stop or "관리" in stop:
            continue
        turnover = _to_float(row.get("accumulatedTradingValue"))
        out.append(
            {
                "symbol": code + suffix,
                "name": str(row.get("stockName") or code).strip(),
                "market": "KR",
                "turnover": turnover * 1e8 if turnover is not None else None,
                "source": "naver-marketcap",
            }
        )
    return out


def parse_yahoo_screener(payload) -> list[dict]:
    """Yahoo 스크리너(most_actives / day_gainers) 응답 → 후보 목록."""
    out = []
    results = ((payload or {}).get("finance") or {}).get("result") or []
    for block in results:
        for q in block.get("quotes") or []:
            sym = str(q.get("symbol") or "").upper()
            if not re.fullmatch(r"[A-Z]{1,5}(?:\.[A-Z])?", sym):
                continue  # -USD(코인), 지수(^), 워런트 등 제외
            if q.get("quoteType") not in (None, "EQUITY", "ETF"):
                continue
            price = _to_float(q.get("regularMarketPrice"))
            vol = _to_float(q.get("regularMarketVolume"))
            if price is not None and price < 3:
                continue  # 동전주 제외
            out.append(
                {
                    "symbol": sym,
                    "name": str(q.get("shortName") or q.get("longName") or sym).strip(),
                    "market": "US",
                    "turnover": (price * vol) if price is not None and vol is not None else None,
                    "source": "yahoo-screener",
                }
            )
    return out


def parse_yahoo_trending(payload) -> list[dict]:
    """Yahoo 관심 종목(trending) 응답 → 후보 목록(거래대금은 알 수 없음)."""
    out = []
    results = ((payload or {}).get("finance") or {}).get("result") or []
    for block in results:
        for q in block.get("quotes") or []:
            sym = str(q.get("symbol") or "").upper()
            if not re.fullmatch(r"[A-Z]{1,5}(?:\.[A-Z])?", sym):
                continue
            out.append(
                {
                    "symbol": sym,
                    "name": str(q.get("shortName") or q.get("longName") or sym).strip(),
                    "market": "US",
                    "turnover": None,
                    "source": "yahoo-trending",
                }
            )
    return out


def leader_score(ev) -> float:
    """편입 순위 — 상승 추세 안에서 20일 상승률을 우선 보고, 없으면 신호 점수."""
    if not ev:
        return -1e9
    m = ev.get("momentum20")
    base = float(m) if m is not None else float(ev.get("score") or 0)
    if ev.get("state") == "up":
        base += 5.0
    return base


# --------------------------------------------------------------------------- #
# 목록 계획
# --------------------------------------------------------------------------- #
def plan_universe(
    current,
    evaluations,
    candidates,
    *,
    min_universe: int = MIN_UNIVERSE,
    max_universe: int = MAX_UNIVERSE,
    max_add: int = MAX_ADD,
):
    """현재 목록 + 추세 판정 → 새 목록 계획.

    current      : 지금 universe 순서
    evaluations  : {symbol: trend_of 결과 또는 None(시세 실패)}
    candidates   : 추세 판정까지 끝난 후보 [{symbol,name,market,turnover,trend}]

    반환
      keep     유지할 종목(현재 순서 유지)
      added    새로 편입할 후보(점수 순)
      removed  제외할 종목 [{symbol, reason, state}]
      floor    안전장치로 되살린 종목 [{symbol, reason}]
    """
    current = [str(s).upper() for s in current]
    restore: list[str] = []
    dropped: list[str] = []
    no_data = 0

    for sym in current:
        ev = evaluations.get(sym)
        if ev is None:
            no_data += 1          # 시세를 못 받은 종목은 건드리지 않는다
            continue
        if is_down(ev):
            dropped.append(sym)

    dropped_set = set(dropped)
    keep = [s for s in current if s not in dropped_set]

    # 안전장치: 목록이 너무 작아지면(전 시장 하락 등) 하락 종목 중 '덜 나쁜' 순으로 채운다.
    if len(keep) < min_universe and dropped:
        ranked = sorted(dropped, key=lambda s: leader_score(evaluations.get(s)), reverse=True)
        need = min_universe - len(keep)
        for sym in ranked[:need]:
            restore.append(sym)
        keep = [s for s in current if s not in dropped_set or s in set(restore)]

    # 신규 편입 — 상승 추세 + 유동성 기준을 통과한 후보만, 점수 순으로.
    added = []
    have = set(keep)
    room = max(0, min(max_add, max_universe - len(have)))
    for c in sorted(candidates or [], key=lambda x: -leader_score(x.get("trend"))):
        sym = str(c.get("symbol") or "").upper()
        if not sym or sym in have:
            continue
        ev = c.get("trend") or {}
        if not is_up(ev):
            continue
        if float(c.get("turnover") or 0) < min_turnover_for(sym):
            continue
        if len(added) >= room:
            break
        added.append({**c, "symbol": sym})
        have.add(sym)

    removed = []
    for sym in current:
        if sym in dropped_set and sym not in set(restore):
            ev = evaluations.get(sym) or {}
            removed.append(
                {
                    "symbol": sym,
                    "state": ev.get("state"),
                    "reason": ev.get("reason") or "하락 추세",
                    "momentum20": ev.get("momentum20"),
                }
            )

    floor = [
        {"symbol": s, "reason": "안전장치 — 목록 최소 %d종목 유지" % min_universe}
        for s in restore
    ]

    return {
        "keep": keep,
        "added": added,
        "removed": removed,
        "floor": floor,
        "noData": no_data,
    }


def rebuild_defaults(old_defaults, universe, evaluations, limit: int = DEFAULT_COUNT, market_caps=None):
    """첫 화면 기본 묶음(defaults) — 살아남은 기존 기본 종목을 우선, 모자라면
    상승 추세 → 시가총액 → 모멘텀 순으로 채운다."""
    universe = [str(s).upper() for s in universe]
    in_set = set(universe)
    caps = market_caps or {}
    picks = list(dict.fromkeys(str(s).upper() for s in (old_defaults or []) if str(s).upper() in in_set))[:limit]

    state_rank = {"up": 0, "flat": 1, "hot": 2, "none": 3, "down": 4}

    def fill_key(sym):
        ev = evaluations.get(sym) or {}
        state = ev.get("state") or "none"
        cap = caps.get(sym) or 0
        try:
            cap = float(cap)
        except (TypeError, ValueError):
            cap = 0.0
        return (state_rank.get(state, 3), -cap, -leader_score(ev))

    if len(picks) < limit:
        for s in sorted(universe, key=fill_key):
            if s in picks:
                continue
            picks.append(s)
            if len(picks) >= limit:
                break

    # 국내·미국이 한쪽으로 쏠리지 않게 최소 몇 개씩은 남긴다(자리가 없으면 다른 시장 꼴지를 밀어낸다).
    for mkt, need in (("KR", DEFAULT_MIN_KR), ("US", DEFAULT_MIN_US)):
        have = [s for s in picks if market_of(s) == mkt]
        if len(have) >= need:
            continue
        for s in sorted(universe, key=fill_key):
            if market_of(s) != mkt or s in picks:
                continue
            if len(picks) >= limit:
                for i in range(len(picks) - 1, -1, -1):
                    if market_of(picks[i]) != mkt:
                        picks.pop(i)
                        break
            picks.append(s)
            have.append(s)
            if len(have) >= need:
                break

    return picks


def curation_record(plan, evaluations, updated_at: str, names=None) -> dict:
    """symbols.json / index.json 에 남길 감사 기록(사이트 표시용)."""
    names = names or {}

    def label(sym):
        return names.get(sym) or sym

    return {
        "updatedAt": updated_at,
        "rule": RULE_TEXT,
        "kept": len(plan["keep"]),
        "addedCount": len(plan["added"]),
        "removedCount": len(plan["removed"]),
        "added": [
            {
                "symbol": a["symbol"],
                "name": label(a["symbol"]),
                "momentum20": round(a["trend"]["momentum20"], 2)
                if a.get("trend") and a["trend"].get("momentum20") is not None
                else None,
            }
            for a in plan["added"]
        ],
        "removed": [
            {
                "symbol": r["symbol"],
                "name": label(r["symbol"]),
                "reason": r["reason"],
            }
            for r in plan["removed"]
        ],
        "floorKept": [f["symbol"] for f in plan.get("floor") or []],
        "noData": plan.get("noData", 0),
    }


def summarize(record: dict) -> str:
    """Actions 로그·보고용 여러 줄 요약."""
    def line(items, key):
        if not items:
            return "없음"
        return ", ".join(f"{i['symbol']}" + (f"({i.get(key)})" if i.get(key) else "") for i in items[:15])

    lines = [
        f"종목 목록 자동 관리 — 유지 {record.get('kept')} · 편입 {record.get('addedCount')} · 제외 {record.get('removedCount')}"
        + (f" · 시세 없음 {record['noData']}(유지)" if record.get("noData") else ""),
        f"  편입: {line(record.get('added'), 'name')}",
        f"  제외: {line(record.get('removed'), 'name')}",
    ]
    if record.get("floorKept"):
        lines.append(f"  안전장치 유지: {', '.join(record['floorKept'])}")
    return "\n".join(lines)
