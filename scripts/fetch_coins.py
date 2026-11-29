#!/usr/bin/env python3
"""
빗썸(Bithumb) 원화 마켓 코인 데이터 수집 스크립트 (표준 라이브러리만 사용)

- 빗썸 공개 API
    /v1/market/all      : 마켓(종목) 목록 + 한글/영문 이름
    /v1/ticker          : 현재가·24시간 등락률·거래대금·52주 최고/최저 (여러 마켓 한 번에)
    /v1/candles/days    : 일봉 (한 번에 200개, to= 로 과거로 이어 받기)

출력물 (정적 사이트가 그대로 읽습니다)
  public/data/coins.json      원화 마켓 전체 목록 + 시세 요약 (검색·거래대금 순위용)
  public/data/c/{SYMBOL}.json 거래대금 상위 코인의 상세(일봉 포함) — 선택할 때만 내려받음

브라우저는 api.bithumb.com 을 CORS 허용(access-control-allow-origin: *)으로 직접 부를 수
있으므로, 여기서 만들어 두지 않은 코인도 사이트에서 '실시간'으로 조회할 수 있다.
이 스크립트는 GitHub Actions가 주기적으로 실행해 '항상 보이는' 스냅샷을 만든다.

사용법:
  python scripts/fetch_coins.py                 # 원화 전체 + 상위 50개 일봉
  python scripts/fetch_coins.py --top 30        # 상위 30개만 일봉 저장
  python scripts/fetch_coins.py --top 0         # 시세 요약만 (일봉 없이)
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
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "public", "data")
COIN_DIR = os.path.join(DATA_DIR, "c")
COINS_FILE = os.path.join(DATA_DIR, "coins.json")

KST = timezone(timedelta(hours=9))

BASE = "https://api.bithumb.com"
MARKET_URL = BASE + "/v1/market/all"
TICKER_URL = BASE + "/v1/ticker?markets={markets}"
CANDLE_URL = BASE + "/v1/candles/days?market={market}&count={count}"

TICKER_CHUNK = 100      # 한 요청에 넣을 마켓 수 (전체를 한 번에 넣으면 URL/응답 한도를 넘는다)
CANDLE_PAGE = 200       # 빗썸 일봉 최대 개수
MAX_DAYS = 760          # 약 2년
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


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


# --------------------------------------------------------------------------- #
# 수집
# --------------------------------------------------------------------------- #
def fetch_markets() -> list[dict]:
    data = http_get_json(MARKET_URL)
    out = []
    for m in data or []:
        market = str(m.get("market") or "").upper()
        if not market.startswith("KRW-"):
            continue
        out.append(
            {
                "market": market,
                "symbol": slug(market),
                "name": m.get("korean_name") or slug(market),
                "nameEn": m.get("english_name") or slug(market),
            }
        )
    return out


def fetch_tickers(markets: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(markets), TICKER_CHUNK):
        chunk = markets[i: i + TICKER_CHUNK]
        url = TICKER_URL.format(markets=",".join(chunk))
        try:
            data = http_get_json(url)
        except Exception as e:  # noqa: BLE001
            print(f"  · 티커 묶음 실패({i}~{i + len(chunk)}): {e}", file=sys.stderr)
            continue
        for t in data or []:
            market = str(t.get("market") or "").upper()
            if market:
                out[market] = t
        time.sleep(0.12)
    return out


def ticker_item(market: dict, t: dict) -> dict:
    rate = t.get("signed_change_rate")
    change_pct = num(rate * 100, 2) if isinstance(rate, (int, float)) else None
    return {
        "market": market["market"],
        "symbol": market["symbol"],
        "name": market["name"],
        "nameEn": market["nameEn"],
        "price": num(t.get("trade_price")),
        "prevClose": num(t.get("prev_closing_price")),
        "change": num(t.get("signed_change_price")),
        "changePercent": change_pct,
        "open": num(t.get("opening_price")),
        "high": num(t.get("high_price")),
        "low": num(t.get("low_price")),
        "volume24h": num(t.get("acc_trade_volume_24h"), 8),
        "tradeValue24h": num(t.get("acc_trade_price_24h"), 4),
        "high52w": num(t.get("highest_52_week_price")),
        "low52w": num(t.get("lowest_52_week_price")),
        "high52wDate": t.get("highest_52_week_date"),
        "low52wDate": t.get("lowest_52_week_date"),
        "changed": t.get("change"),  # RISE / FALL / EVEN
        "updatedAt": kst_iso(t.get("timestamp")),
    }


def fetch_daily_candles(market: str, max_days: int = MAX_DAYS) -> list[dict]:
    """과거로 이어 받아 최대 max_days 개의 일봉을 오래된 순으로 돌려준다."""
    by_date: dict[str, dict] = {}
    to: str | None = None
    for _ in range(0, math.ceil(max_days / CANDLE_PAGE) + 1):
        url = CANDLE_URL.format(market=urllib.parse.quote(market), count=CANDLE_PAGE)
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
        time.sleep(0.12)
    return [by_date[k] for k in sorted(by_date)][-max_days:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=50, help="일봉을 저장할 거래대금 상위 코인 수 (0=저장 안 함)")
    ap.add_argument("--days", type=int, default=MAX_DAYS, help="일봉 최대 개수(약 2년이면 730)")
    ap.add_argument("--only", nargs="*", help="특정 마켓만 상세 갱신 (예: KRW-BTC)")
    args = ap.parse_args()

    os.makedirs(COIN_DIR, exist_ok=True)

    print("· 마켓 목록 조회")
    markets = fetch_markets()
    if not markets:
        print("마켓 목록이 비었습니다 — 기존 파일 유지", file=sys.stderr)
        return 1
    by_market = {m["market"]: m for m in markets}

    print(f"· 시세 조회 ({len(markets)}개 원화 마켓)")
    tickers = fetch_tickers([m["market"] for m in markets])

    items: list[dict] = []
    for m in markets:
        t = tickers.get(m["market"])
        if t:
            items.append(ticker_item(m, t))
        else:  # 티커가 빠진 마켓은 기존 요약을 재사용
            items.append({**m, "price": None, "changePercent": None, "tradeValue24h": None})

    priced = [i for i in items if isinstance(i.get("tradeValue24h"), (int, float))]
    if len(priced) < max(3, len(items) // 10):
        print("티커를 거의 받지 못했습니다 — 기존 파일 유지", file=sys.stderr)
        return 1

    # 거래대금 24시간 순위 (거래대금을 모르는 코인은 뒤로)
    items.sort(key=lambda x: (-(x.get("tradeValue24h") or -1), x.get("market") or ""))
    for rank, it in enumerate(items, 1):
        it["rank"] = rank

    top_n = 0 if args.only else max(0, args.top)
    targets = args.only or [it["market"] for it in items[:top_n]]

    detail_ok, detail_failed = 0, []
    charts: dict[str, dict] = {}
    if targets:
        print(f"· 일봉 수집 ({len(targets)}개 코인, 최대 {args.days}일)")
    for i, market in enumerate(targets, 1):
        try:
            candles = fetch_daily_candles(market, args.days)
            if len(candles) < 30:
                raise RuntimeError(f"일봉 부족({len(candles)})")
            base = next((it for it in items if it["market"] == market), None) or {**by_market.get(market, {}), "market": market}
            detail = {**base, "candles": candles, "candleCount": len(candles)}
            write_json(os.path.join(COIN_DIR, slug(market) + ".json"), detail)
            charts[market] = {"candleCount": len(candles), "from": candles[0]["t"], "to": candles[-1]["t"]}
            detail_ok += 1
            print(f"  [{i}/{len(targets)}] ✓ {market} {len(candles)}일 ({candles[0]['t']}~{candles[-1]['t']})")
        except Exception as e:  # noqa: BLE001
            detail_failed.append(f"{market}: {e}")
            print(f"  [{i}/{len(targets)}] ✗ {market} 실패: {e}", file=sys.stderr)
        time.sleep(0.1 + random.random() * 0.15)

    for it in items:
        it["hasCandles"] = it["market"] in charts

    now = datetime.now(KST).isoformat(timespec="seconds")
    payload = {
        "exchange": "bithumb",
        "exchangeName": "빗썸",
        "currency": "KRW",
        "generatedAt": now,
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "빗썸 공개 API (market/all, ticker, candles/days)",
        "count": len(items),
        "topCount": len(charts),
        "items": items,
        "detail": charts,
    }
    write_json(COINS_FILE, payload)

    # 목록에서 빠진 상세 파일 정리 (실패한 코인은 기존 파일 유지)
    keep = {slug(m) + ".json" for m in charts}
    keep |= {slug(m) + ".json" for m in (args.only or [])}
    for name in os.listdir(COIN_DIR):
        if name.endswith(".json") and name not in keep:
            # 이번에 상세를 만들지 않은 코인 = 거래대금 순위 밖 → 정리
            try:
                os.remove(os.path.join(COIN_DIR, name))
            except OSError:
                pass

    size_kb = sum(
        os.path.getsize(os.path.join(COIN_DIR, f)) for f in os.listdir(COIN_DIR) if f.endswith(".json")
    ) / 1024
    print(
        f"\n저장 완료 — 원화 마켓 {len(items)}개 시세 / 상세 {detail_ok}개 성공, {len(detail_failed)}개 실패\n"
        f"  · public/data/coins.json ({os.path.getsize(COINS_FILE) / 1024:.0f} KB)\n"
        f"  · public/data/c/*.json   ({len(keep)}개 파일, {size_kb:.0f} KB)"
    )
    if items:
        top3 = ", ".join(f"{i['market']} {i.get('changePercent')}%" for i in items[:3])
        print(f"  · 거래대금 1~3위: {top3}")
    if detail_failed:
        print("실패 목록:\n  " + "\n  ".join(detail_failed), file=sys.stderr)
    return 0 if detail_ok or not targets else 1


if __name__ == "__main__":
    sys.exit(main())
