#!/usr/bin/env python3
"""
빗썸·업비트 통합 코인 데이터 수집 스크립트 (표준 라이브러리만 사용)

무엇을 하나
  · 빗썸(KRW)과 업비트(KRW) 양쪽에 모두 상장된 '공통 코인'만 대상으로 한다.
  · 스테이블코인, 투자유의·경보·거래주의 지정 코인, 일봉이 너무 짧은 신규 코인은 뺀다.
  · 두 거래소 합산 24시간 거래대금 상위에서 80~100개(기본 목표 100) 대형주를 고르고,
    코인마다 2년치 일봉(public/data/c/{SYMBOL}.json)을 저장한다.
  · 주식 탭과 같은 신호 점수·과거 신호 백테스트·스윙 추천(단기/중기)을 계산해 넣는다.

사용하는 공개 API
  빗썸   /v1/market/all, /v1/ticker, /v1/candles/days, /v1/market/virtual_asset_warning
  업비트 /v1/market/all?is_details=true (경보·주의 포함), /v1/ticker

출력물 (정적 사이트가 그대로 읽습니다)
  public/data/coins.json      선별 코인 80~100개 요약 + 신호·백테스트·스윙 + 전체 검색용 목록
  public/data/c/{SYMBOL}.json 선별 코인의 2년 일봉 + 상세 지표

사용법
  python scripts/fetch_coins.py                 # 공통 대형주 100개 + 2년 일봉
  python scripts/fetch_coins.py --target 80     # 목표 개수 조정(최소 80)
  python scripts/fetch_coins.py --no-candles    # 시세·선별만 (일봉 저장 없이)
  python scripts/fetch_coins.py --only KRW-BTC KRW-ETH
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

import backtest
import coin_swing
import curate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "public", "data")
COIN_DIR = os.path.join(DATA_DIR, "c")
COINS_FILE = os.path.join(DATA_DIR, "coins.json")

KST = timezone(timedelta(hours=9))

BITHUMB = "https://api.bithumb.com"
UPBIT = "https://api.upbit.com"

TICKER_CHUNK = 100      # 한 요청에 넣을 마켓 수
CANDLE_PAGE = 200       # 거래소 일봉 최대 개수
MAX_DAYS = 760          # 약 2년
MIN_DAYS = 90           # 이보다 짧으면 신규 코인으로 보고 제외(60일선·백테스트 불가)
TARGET_MAX = 100        # 기본 목표 코인 수
TARGET_MIN = 80         # 목표를 못 채워도 이만큼은 있어야 성공으로 본다
SCAN_LIMIT = 200        # 후보를 위에서부터 이만큼 훑으며 일봉이 충분한 코인을 채운다
CANDLE_WORKERS = 4      # 일봉 수집 동시 요청 수(거래소 공개 API 부담을 낮게 유지)
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# 원화 마켓 스테이블코인(가치 고정형) — 스윙·백테스트 의미가 없어 제외
STABLECOINS = {
    "USDT", "USDC", "DAI", "TUSD", "USDE", "FDUSD", "USD1", "PYUSD", "USDP", "USDS",
    "BUSD", "GUSD", "USDD", "FRAX", "LUSD", "CRVUSD", "SUSDE", "USDY", "RLUSD", "EURC",
    "USDG", "PYUSD", "EURT", "XAUT", "PAXG",
}

SELECTION_RULE = (
    "빗썸·업비트 원화 공통 상장 + 스테이블코인·투자유의/경보/거래주의 제외 + "
    "일봉 90일 이상 → 두 거래소 합산 24시간 거래대금 상위 80~100개"
)
SWING_NOTE = coin_swing.SWING_RULE_TEXT


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def http_get_json(url: str, timeout: int = 25, retries: int = 4):
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": UA, "Accept": "application/json,text/plain,*/*"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (400, 404):  # 잘못된 마켓 등은 재시도 무의미
                raise
            if e.code == 429:
                time.sleep(1.5 * (attempt + 1))
                continue
        except Exception as e:  # noqa: BLE001 - 네트워크/파싱 오류는 재시도
            last_err = e
        time.sleep(1.0 * (attempt + 1) + random.random() * 0.3)
    raise RuntimeError(f"GET 실패: {url} ({last_err})")


# --------------------------------------------------------------------------- #
# Utils
# --------------------------------------------------------------------------- #
def num(value, digits: int | None = None):
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    if digits is None:
        return int(v) if v.is_integer() else v
    return round(v, digits)


def slug(market: str) -> str:
    """KRW-BTC → BTC (파일명)"""
    return market.split("-", 1)[1] if "-" in market else market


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


def kst_iso(ts_ms: int | None) -> str | None:
    if not ts_ms:
        return None
    return datetime.fromtimestamp(ts_ms / 1000, KST).isoformat(timespec="seconds")


def spark_values(candles, count: int = 30):
    """목록 카드 스파크라인용 최근 종가 — 코인은 소수 가격이 많아 자릿수를 살린다."""
    closes = curate.closes_of(candles)
    if len(closes) < 2:
        return None
    out = []
    for v in closes[-count:]:
        a = abs(v)
        out.append(round(v, 1) if a >= 1000 else round(v, 3) if a >= 1 else round(v, 6))
    return out


# --------------------------------------------------------------------------- #
# 거래소 조회
# --------------------------------------------------------------------------- #
def fetch_bithumb_markets() -> dict[str, dict]:
    data = http_get_json(BITHUMB + "/v1/market/all")
    out = {}
    for m in data or []:
        market = str(m.get("market") or "").upper()
        if not market.startswith("KRW-"):
            continue
        out[market] = {
            "market": market,
            "symbol": slug(market),
            "name": m.get("korean_name") or slug(market),
            "nameEn": m.get("english_name") or slug(market),
        }
    return out


def fetch_upbit_markets() -> dict[str, dict]:
    """업비트 마켓 목록 — market_event 에 유의(warning)·거래주의(caution)가 들어 있다."""
    data = http_get_json(UPBIT + "/v1/market/all?is_details=true")
    out = {}
    for m in data or []:
        market = str(m.get("market") or "").upper()
        if not market.startswith("KRW-"):
            continue
        ev = m.get("market_event") or {}
        caution = ev.get("caution") or {}
        out[market] = {
            "market": market,
            "symbol": slug(market),
            "name": m.get("korean_name") or slug(market),
            "nameEn": m.get("english_name") or slug(market),
            "warning": bool(ev.get("warning")),
            "caution": bool(any(bool(v) for v in caution.values())),
            "cautionTypes": [k for k, v in caution.items() if v],
        }
    return out


def fetch_bithumb_warnings() -> dict[str, set[str]]:
    """빗썸 경보제 — {market: {CAUTION, DANGER}}."""
    try:
        data = http_get_json(BITHUMB + "/v1/market/virtual_asset_warning")
    except Exception as e:  # noqa: BLE001 - 경보 API가 막히면 나머지로 계속
        print(f"  · 빗썸 경보 목록을 받지 못했습니다: {e}", file=sys.stderr)
        return {}
    out: dict[str, set[str]] = {}
    for row in data or []:
        market = str(row.get("market") or "").upper()
        if not market:
            continue
        step = str(row.get("warning_step") or "").upper()
        if step:
            out.setdefault(market, set()).add(step)
    return out


def fetch_tickers(base: str, markets: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(markets), TICKER_CHUNK):
        chunk = markets[i: i + TICKER_CHUNK]
        url = f"{base}/v1/ticker?markets=" + ",".join(chunk)
        try:
            data = http_get_json(url)
        except Exception as e:  # noqa: BLE001
            print(f"  · {base} 티커 묶음 실패({i}~{i + len(chunk)}): {e}", file=sys.stderr)
            continue
        for t in data or []:
            market = str(t.get("market") or "").upper()
            if market:
                out[market] = t
        time.sleep(0.12 + random.random() * 0.08)
    return out


def fetch_daily_candles(market: str, max_days: int = MAX_DAYS) -> list[dict]:
    """빗썸 일봉을 과거로 이어 받아 최대 max_days 개를 오래된 순으로 돌려준다."""
    by_date: dict[str, dict] = {}
    to: str | None = None
    for _ in range(0, math.ceil(max_days / CANDLE_PAGE) + 1):
        url = (
            BITHUMB
            + "/v1/candles/days?market="
            + urllib.parse.quote(market)
            + f"&count={CANDLE_PAGE}"
        )
        if to:
            url += "&to=" + urllib.parse.quote(to)
        page = http_get_json(url) or []
        if not page:
            break
        oldest = None
        for c in page:
            kst = str(c.get("candle_date_time_kst") or "")
            if not kst:
                continue
            day = kst.split("T")[0]
            if day in by_date:
                continue
            by_date[day] = {
                "t": day,
                "o": num(c.get("opening_price")),
                "h": num(c.get("high_price")),
                "l": num(c.get("low_price")),
                "c": num(c.get("trade_price")),
                "v": num(c.get("candle_acc_trade_volume"), 6),
            }
            if oldest is None or day < oldest:
                oldest = day
        if len(by_date) >= max_days or not oldest:
            break
        to = oldest + "T00:00:00"
        time.sleep(0.1 + random.random() * 0.08)
    return [by_date[k] for k in sorted(by_date)][-max_days:]


# --------------------------------------------------------------------------- #
# 후보 만들기
# --------------------------------------------------------------------------- #
def build_candidates(bt_markets, up_markets, bithumb_warn, bt_tickers, up_tickers):
    """공통 원화 코인 후보 + 제외 사유 집계."""
    common = sorted(set(bt_markets) & set(up_markets))
    excluded = {"stablecoin": [], "upbitWarning": [], "upbitCaution": [], "bithumbWarning": [],
                "noTicker": []}
    rows = []
    for market in common:
        b = bt_markets[market]
        u = up_markets[market]
        base = b["symbol"].upper()
        if base in STABLECOINS:
            excluded["stablecoin"].append(market)
            continue
        if u.get("warning"):
            excluded["upbitWarning"].append(market)
            continue
        if u.get("caution"):
            excluded["upbitCaution"].append(market)
            continue
        if bithumb_warn.get(market):
            excluded["bithumbWarning"].append(market)
            continue

        bt = bt_tickers.get(market) or {}
        up = up_tickers.get(market) or {}
        bt_value = float(bt.get("acc_trade_price_24h") or 0)
        up_value = float(up.get("acc_trade_price_24h") or 0)
        if not bt or not up or (bt_value <= 0 and up_value <= 0):
            excluded["noTicker"].append(market)
            continue
        rate = bt.get("signed_change_rate")
        change_pct = num(rate * 100, 2) if isinstance(rate, (int, float)) else None
        total = bt_value + up_value
        rows.append({
            "market": market,
            "symbol": base,
            "name": b.get("name") or u.get("name") or base,
            "nameEn": b.get("nameEn") or u.get("nameEn") or base,
            "alias": (u.get("name") or "") if (u.get("name") or "") != (b.get("name") or "") else "",
            "price": num(bt.get("trade_price") or up.get("trade_price")),
            "prevClose": num(bt.get("prev_closing_price") or up.get("prev_closing_price")),
            "change": num(bt.get("signed_change_price")),
            "changePercent": change_pct,
            "open": num(bt.get("opening_price")),
            "high": num(bt.get("high_price")),
            "low": num(bt.get("low_price")),
            "volume24h": num(bt.get("acc_trade_volume_24h"), 8),
            "tradeValue24h": num(total, 4),
            "bithumbTradeValue24h": num(bt_value, 4),
            "upbitTradeValue24h": num(up_value, 4),
            "bithumbSharePct": num(bt_value / total * 100, 1) if total else None,
            "upbitSharePct": num(up_value / total * 100, 1) if total else None,
            "bithumbPrice": num(bt.get("trade_price")),
            "upbitPrice": num(up.get("trade_price")),
            "bithumbChangePercent": num((bt.get("signed_change_rate") or 0) * 100, 2)
            if isinstance(bt.get("signed_change_rate"), (int, float)) else None,
            "upbitChangePercent": num((up.get("signed_change_rate") or 0) * 100, 2)
            if isinstance(up.get("signed_change_rate"), (int, float)) else None,
            "high52w": num(bt.get("highest_52_week_price")),
            "low52w": num(bt.get("lowest_52_week_price")),
            "high52wDate": bt.get("highest_52_week_date"),
            "low52wDate": bt.get("lowest_52_week_date"),
            "changed": bt.get("change"),
            "updatedAt": kst_iso(bt.get("timestamp")),
        })
    rows.sort(key=lambda r: (-(r.get("tradeValue24h") or 0), r["market"]))
    return common, rows, excluded


# --------------------------------------------------------------------------- #
# 코인 하나 상세 계산
# --------------------------------------------------------------------------- #
def indicators_of(candles) -> dict:
    closes = curate.closes_of(candles)
    ma5 = curate.sma(closes, 5)
    ma20 = curate.sma(closes, 20)
    ma60 = curate.sma(closes, 60)
    rsi = curate.rsi(closes, curate.RSI_PERIOD)
    vols = [float(c.get("v") or 0) for c in (candles or [])[-20:]]
    return {
        "ma5": num(ma5[-1], 6) if ma5 and ma5[-1] is not None else None,
        "ma20": num(ma20[-1], 6) if ma20 and ma20[-1] is not None else None,
        "ma60": num(ma60[-1], 6) if ma60 and ma60[-1] is not None else None,
        "rsi14": num(rsi[-1], 2) if rsi and rsi[-1] is not None else None,
        "momentum20": num(curate.momentum(candles), 2),
        "volumeAvg20": num(sum(vols) / len(vols), 6) if vols else None,
    }


def trend_of(candles) -> dict | None:
    ev = curate.trend_of(candles)
    if not ev or ev.get("state") in (None, "none"):
        return None
    # trend_brief 가 라벨("중립"·"상승 추세"…)·점수·신호를 사이트 형식으로 맞춰 준다.
    brief = curate.trend_brief(ev) or {}
    return {
        "state": brief.get("state"),
        "label": brief.get("label"),
        "reason": brief.get("reason") or "",
        "rsi": brief.get("rsi"),
        "momentum20": brief.get("momentum20"),
        "score": brief.get("score"),
        "signal": brief.get("signal"),
    }


def collect_detail(row: dict, days: int) -> dict | None:
    """후보 하나의 일봉·지표·백테스트. 일봉이 부족하면 None."""
    candles = fetch_daily_candles(row["market"], days)
    if len(candles) < MIN_DAYS:
        return None
    bt = backtest.backtest_signals(candles)
    closes = curate.closes_of(candles)
    high52 = row.get("high52w")
    low52 = row.get("low52w")
    if not high52 or not low52:
        year = closes[-365:] if len(closes) > 365 else closes
        high52 = max(year) if year else None
        low52 = min(year) if year else None
    item = dict(row)
    item.update({
        "high52w": high52,
        "low52w": low52,
        "candleCount": len(candles),
        "candles": candles,
        "indicators": indicators_of(candles),
        "trend": trend_of(candles),
        "spark": spark_values(candles),
        **backtest.summary_fields(bt),
    })
    return item


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", "--top", dest="target", type=int, default=TARGET_MAX,
                    help=f"선별할 코인 수 (기본 {TARGET_MAX}, 최소 {TARGET_MIN})")
    ap.add_argument("--days", type=int, default=MAX_DAYS, help="일봉 최대 개수(약 2년이면 760)")
    ap.add_argument("--no-candles", action="store_true", help="일봉 없이 시세·선별만")
    ap.add_argument("--only", nargs="*", help="특정 마켓만 상세 갱신 (예: KRW-BTC)")
    args = ap.parse_args()

    os.makedirs(COIN_DIR, exist_ok=True)
    target = max(1, min(200, args.target))

    print("· 빗썸·업비트 마켓 목록 조회")
    try:
        bt_markets = fetch_bithumb_markets()
        up_markets = fetch_upbit_markets()
    except Exception as e:  # noqa: BLE001
        print(f"마켓 목록을 받지 못했습니다 — 기존 파일 유지: {e}", file=sys.stderr)
        return 1
    if not bt_markets or not up_markets:
        print("마켓 목록이 비었습니다 — 기존 파일 유지", file=sys.stderr)
        return 1

    bithumb_warn = fetch_bithumb_warnings()
    common = sorted(set(bt_markets) & set(up_markets))
    print(f"  · 빗썸 원화 {len(bt_markets)} · 업비트 원화 {len(up_markets)} · 공통 {len(common)}")

    print("· 두 거래소 24시간 시세 조회")
    bt_tickers = fetch_tickers(BITHUMB, common)
    up_tickers = fetch_tickers(UPBIT, common)
    common, rows, excluded = build_candidates(
        bt_markets, up_markets, bithumb_warn, bt_tickers, up_tickers
    )
    if not rows:
        print("시세를 받은 코인이 없습니다 — 기존 파일 유지", file=sys.stderr)
        return 1
    print(
        f"  · 시세 {len(rows)}개 · 제외: 스테이블 {len(excluded['stablecoin'])} · "
        f"업비트 유의 {len(excluded['upbitWarning'])} · 업비트 거래주의 {len(excluded['upbitCaution'])} · "
        f"빗썸 경보 {len(excluded['bithumbWarning'])} · 시세 없음 {len(excluded['noTicker'])}"
    )

    # ── 상세(일봉) 수집 ───────────────────────────────────────
    selected: list[dict] = []
    short_history: list[str] = []
    failed: list[str] = []
    if args.only:
        wanted = {m.upper() for m in args.only}
        targets = [r for r in rows if r["market"] in wanted]
    elif args.no_candles:
        targets = []
        selected = rows[:target]
    else:
        targets = rows[:min(len(rows), SCAN_LIMIT)]

    if targets:
        print(f"· 일봉 수집 ({len(targets)}개 후보 중 {min(target, len(targets))}개 목표, 최대 {args.days}일)")

        def work(row):
            try:
                return row, collect_detail(row, args.days), None
            except Exception as e:  # noqa: BLE001
                return row, None, e

        done = 0

        def run_batch(batch, stop_at_target: bool) -> bool:
            """한 묶음을 병렬 수집한다. 목표를 채우면 True(중단)."""
            nonlocal done
            with ThreadPoolExecutor(max_workers=CANDLE_WORKERS) as pool:
                for row, detail, err in pool.map(work, batch):
                    done += 1
                    if err is not None:
                        failed.append(f"{row['market']}: {err}")
                        print(f"  [{done}/{len(targets)}] ✗ {row['market']} 실패: {err}", file=sys.stderr)
                        continue
                    if detail is None:
                        short_history.append(row["market"])
                        print(f"  [{done}/{len(targets)}] · {row['market']} 일봉 {MIN_DAYS}일 미만 — 제외")
                        continue
                    selected.append(detail)
                    print(
                        f"  [{done}/{len(targets)}] ✓ {row['market']} {detail['candleCount']}일 "
                        f"({detail['candles'][0]['t']}~{detail['candles'][-1]['t']})"
                    )
            return stop_at_target and len(selected) >= target

        batch_size = CANDLE_WORKERS * 3
        stop = False
        for i in range(0, len(targets), batch_size):
            stop = run_batch(targets[i:i + batch_size], stop_at_target=not args.only)
            if stop:
                break

        if not args.only and not stop and len(selected) < target and len(targets) < len(rows):
            print(f"  · 목표 {target}개에 못 미쳐 후보를 더 훑습니다 (현재 {len(selected)}개)")
            rest = rows[len(targets): min(len(rows), SCAN_LIMIT)]
            for i in range(0, len(rest), batch_size):
                if run_batch(rest[i:i + batch_size], stop_at_target=True):
                    break

        # 순위·스윙은 거래대금 순서 유지 (상세 수집 순서와 무관)
        selected.sort(key=lambda r: -(r.get("tradeValue24h") or 0))
        if not args.only:
            # 묶음 단위로 받았으므로 목표 개수만큼만 남긴다
            selected = selected[:target]
        for rank, it in enumerate(selected, 1):
            it["rank"] = rank

    if not selected and not args.no_candles:
        print("선별된 코인이 없습니다 — 기존 파일 유지", file=sys.stderr)
        return 1
    if not args.no_candles and len(selected) < TARGET_MIN:
        print(
            f"경고: 선별 코인이 {len(selected)}개로 최소 {TARGET_MIN}개에 못 미칩니다.",
            file=sys.stderr,
        )

    # ── 스윙 추천 ─────────────────────────────────────────────
    evaluations = {}
    for item in selected:
        ev = coin_swing.evaluate(item, item["market"])
        if ev:
            evaluations[item["symbol"]] = ev
    swing_result = coin_swing.apply(selected, evaluations)
    print("· " + coin_swing.summary(swing_result, evaluations))

    # ── 파일 저장 ─────────────────────────────────────────────
    now = datetime.now(KST).isoformat(timespec="seconds")
    keep = set()
    detail_map = {}
    for item in selected:
        sym = item["symbol"]
        path = os.path.join(COIN_DIR, sym + ".json")
        write_json(path, item)
        keep.add(sym + ".json")
        candles = item.get("candles") or []
        detail_map[item["market"]] = {
            "candleCount": len(candles),
            "from": candles[0]["t"] if candles else None,
            "to": candles[-1]["t"] if candles else None,
        }

    # 목록용 요약 — 상세 파일에만 두는 candles/indicators 를 뺀다
    light_items = []
    for item in selected:
        light = {k: v for k, v in item.items() if k not in ("candles", "indicators")}
        light["hasCandles"] = item["market"] in detail_map
        light_items.append(light)

    # 검색용 전체 원화 마켓(빗썸 기준) — 목록에 없는 코인도 찾아 상세를 열 수 있게
    searchable = [
        {
            "market": m["market"],
            "symbol": m["symbol"],
            "name": m["name"],
            "nameEn": m["nameEn"],
            "alias": (up_markets.get(m["market"], {}).get("name") or "")
            if (up_markets.get(m["market"], {}).get("name") or "") != m["name"] else "",
        }
        for m in bt_markets.values()
    ]
    searchable.sort(key=lambda x: x["market"])

    payload = {
        "exchange": "unified",
        "exchangeName": "빗썸·업비트",
        "exchanges": ["bithumb", "upbit"],
        "currency": "KRW",
        "generatedAt": now,
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "빗썸·업비트 공개 API (market/all, ticker, candles/days, virtual_asset_warning)",
        "count": len(light_items),
        "topCount": len(detail_map),
        "selection": {
            "rule": SELECTION_RULE,
            "target": target,
            "min": TARGET_MIN,
            "commonMarkets": len(common),
            "minDays": MIN_DAYS,
            "days": args.days,
            "excluded": {
                "stablecoin": len(excluded["stablecoin"]),
                "upbitWarning": len(excluded["upbitWarning"]),
                "upbitCaution": len(excluded["upbitCaution"]),
                "bithumbWarning": len(excluded["bithumbWarning"]),
                "noTicker": len(excluded["noTicker"]),
                "shortHistory": len(short_history),
            },
            "excludedMarkets": {
                "upbitWarning": excluded["upbitWarning"][:40],
                "upbitCaution": excluded["upbitCaution"][:40],
                "bithumbWarning": excluded["bithumbWarning"][:40],
            },
        },
        "swing": coin_swing.meta(swing_result, now),
        "items": light_items,
        "detail": detail_map,
        "searchable": searchable,
    }
    write_json(COINS_FILE, payload)

    # 목록에서 빠진 상세 파일 정리 (--only 로 갱신할 때는 기존 파일을 남긴다)
    if not args.only:
        for name in os.listdir(COIN_DIR):
            if name.endswith(".json") and name not in keep:
                try:
                    os.remove(os.path.join(COIN_DIR, name))
                except OSError:
                    pass

    size_kb = sum(
        os.path.getsize(os.path.join(COIN_DIR, f))
        for f in os.listdir(COIN_DIR) if f.endswith(".json")
    ) / 1024
    print(
        f"\n저장 완료 — 선별 코인 {len(light_items)}개 (상세 {len(detail_map)}개)\n"
        f"  · public/data/coins.json ({os.path.getsize(COINS_FILE) / 1024:.0f} KB)\n"
        f"  · public/data/c/*.json   ({len(keep)}개 파일, {size_kb:.0f} KB)"
    )
    if light_items:
        top3 = ", ".join(f"{i['market']} {i.get('changePercent')}%" for i in light_items[:3])
        print(f"  · 거래대금 1~3위: {top3}")
    if short_history:
        print(f"  · 일봉 부족 제외 {len(short_history)}개: {', '.join(short_history[:15])}")
    if failed:
        print("실패 목록:\n  " + "\n  ".join(failed[:20]), file=sys.stderr)
    return 0 if len(light_items) >= TARGET_MIN or args.only or args.no_candles else 1


if __name__ == "__main__":
    sys.exit(main())
