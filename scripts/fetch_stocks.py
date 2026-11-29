#!/usr/bin/env python3
"""
국내·미국 주식 데이터 수집 스크립트 (표준 라이브러리만 사용)

- Yahoo Finance Chart API   : 일봉 시세 + 기본 메타 (국내/미국 공통)
- Yahoo Finance quoteSummary: 미국 종목 밸류에이션 (PER, PBR, 배당수익률 등)
- Naver 증권 모바일 API      : 국내 종목 밸류에이션 (PER, PBR, 배당수익률, 시가총액)

출력물 (정적 사이트가 그대로 읽습니다)
  public/data/stocks.json        기본 관심종목 묶음 (첫 화면 즉시 표시용)
  public/data/index.json         전체 종목 요약 목록 (검색·관심종목 이름/가격 표시용)
  public/data/s/{SYMBOL}.json    종목별 상세(일봉 포함) — 선택할 때만 내려받음

주식 수집이 끝나면 scripts/fetch_coins.py 를 이어서 실행해 빗썸 코인 스냅샷도 갱신한다.
(데이터 갱신 워크플로가 이 스크립트 하나만 호출해도 주식+코인이 함께 갱신되도록)
코인 수집을 건너뛰려면 --no-coins 를 준다.

GitHub Actions(.github/workflows/update-stocks.yml)에서 주기적으로 실행되어
정적 사이트가 항상 '최근 데이터'를 들고 있도록 한다.

사용법:
  python scripts/fetch_stocks.py                 # symbols.json 전체 (+ 코인)
  python scripts/fetch_stocks.py --only AAPL     # 특정 종목만 (코인 수집 안 함)
  python scripts/fetch_stocks.py --defaults-only  # 기본 묶음만
  python scripts/fetch_stocks.py --no-coins      # 주식만
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "public", "data")
SYMBOL_DIR = os.path.join(DATA_DIR, "s")
BUNDLE_FILE = os.path.join(DATA_DIR, "stocks.json")
INDEX_FILE = os.path.join(DATA_DIR, "index.json")
SYMBOLS_FILE = os.path.join(ROOT, "scripts", "symbols.json")

KST = timezone(timedelta(hours=9))

DEFAULT_SYMBOLS = [
    "005930.KS", "000660.KS", "035420.KS", "247540.KQ",
    "AAPL", "NVDA", "TSLA", "MSFT",
]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
MOBILE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
QUOTE_SUMMARY_URL = (
    "https://query1.finance.yahoo.com/v10/finance/quoteSummary/{symbol}"
    "?modules=summaryDetail,defaultKeyStatistics,financialData,price&crumb={crumb}"
)
CRUMB_URL = "https://query1.finance.yahoo.com/v1/test/getcrumb"
NAVER_URL = "https://m.stock.naver.com/api/stock/{code}/integration"

MAX_CANDLES = 520  # 약 2년치 일봉


# --------------------------------------------------------------------------- #
# HTTP helpers
# --------------------------------------------------------------------------- #
_cookiejar = http.cookiejar.CookieJar()
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_cookiejar))


def http_get(url: str, timeout: int = 20, retries: int = 3, ua: str = UA) -> bytes:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": ua,
                    "Accept": "application/json,text/plain,*/*",
                    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
                },
            )
            with _opener.open(req, timeout=timeout) as res:
                return res.read()
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (400, 401, 403, 404, 409):
                raise
        except Exception as e:  # noqa: BLE001 - 네트워크 오류는 재시도
            last_err = e
        time.sleep(1.2 * (attempt + 1) + random.random() * 0.4)
    raise RuntimeError(f"GET 실패: {url} ({last_err})")


def http_get_json(url: str, **kwargs):
    return json.loads(http_get(url, **kwargs).decode("utf-8"))


_yahoo_crumb: str | None = None


def yahoo_crumb() -> str:
    """Yahoo quoteSummary 호출에 필요한 쿠키+crumb 확보."""
    global _yahoo_crumb
    if _yahoo_crumb:
        return _yahoo_crumb
    try:
        http_get("https://fc.yahoo.com", retries=1)  # 404지만 쿠키를 심는다
    except Exception:
        pass
    try:
        _yahoo_crumb = http_get(CRUMB_URL, retries=2).decode("utf-8").strip()
    except Exception:
        _yahoo_crumb = ""
    return _yahoo_crumb


# --------------------------------------------------------------------------- #
# Utils
# --------------------------------------------------------------------------- #
def num(value):
    """Yahoo의 {"raw": ...} 형태와 숫자/문자열을 모두 숫자로."""
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("raw", value.get("fmt"))
    if isinstance(value, str):
        value = value.replace(",", "").replace("원", "").replace("배", "").replace("%", "").strip()
        if value in ("", "-", "N/A"):
            return None
        try:
            value = float(value)
        except ValueError:
            return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return None
        return value
    return None


def round_price(v):
    if v is None:
        return None
    if abs(v) >= 1000:
        return round(v, 1)
    if abs(v) >= 10:
        return round(v, 2)
    return round(v, 4)


def is_korean(symbol: str) -> bool:
    return bool(re.fullmatch(r"\d{6}\.(KS|KQ)", symbol.upper()))


def korean_code(symbol: str) -> str:
    return symbol.split(".")[0]


def yahoo_symbol(symbol: str) -> str:
    """사용자가 넣은 심볼을 Yahoo 형식으로 정규화 (6자리 코드 → .KS)."""
    s = symbol.strip().upper()
    if re.fullmatch(r"\d{6}", s):
        return s + ".KS"
    return s


def file_slug(symbol: str) -> str:
    """data/s/ 아래 파일명 (영문·숫자·.·- 만 허용)."""
    return re.sub(r"[^A-Za-z0-9.\-]", "_", symbol)


# --------------------------------------------------------------------------- #
# Yahoo chart → 시세 + 일봉
# --------------------------------------------------------------------------- #
def fetch_chart(symbol: str) -> dict:
    params = urllib.parse.urlencode(
        {"range": "2y", "interval": "1d", "includePrePost": "false", "events": "div,split"}
    )
    url = CHART_URL.format(symbol=urllib.parse.quote(symbol)) + "?" + params
    data = http_get_json(url)
    chart = data.get("chart") or {}
    if chart.get("error"):
        raise RuntimeError(f"Yahoo 오류: {chart['error']}")
    result = (chart.get("result") or [None])[0]
    if not result:
        raise RuntimeError("Yahoo 응답에 result 없음")

    meta = result.get("meta") or {}
    ts = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []

    tz = timezone.utc
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(meta.get("exchangeTimezoneName") or "UTC")
    except Exception:
        pass

    candles = []
    for i, t in enumerate(ts):
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        d = datetime.fromtimestamp(t, tz)
        candles.append(
            {
                "t": d.strftime("%Y-%m-%d"),
                "o": round_price(opens[i] if i < len(opens) and opens[i] is not None else c),
                "h": round_price(highs[i] if i < len(highs) and highs[i] is not None else c),
                "l": round_price(lows[i] if i < len(lows) and lows[i] is not None else c),
                "c": round_price(c),
                "v": int(volumes[i]) if i < len(volumes) and volumes[i] else 0,
            }
        )

    dedup = {}
    for c in candles:
        dedup[c["t"]] = c
    candles = [dedup[k] for k in sorted(dedup)][-MAX_CANDLES:]

    price = num(meta.get("regularMarketPrice"))
    if price is None and candles:
        price = candles[-1]["c"]

    # 주의: 2년 범위 응답의 chartPreviousClose는 '범위 시작 직전' 종가라 등락률 계산에 쓸 수 없다.
    # 마지막 일봉이 오늘 봉이면 전일 종가는 그 앞 봉이다.
    prev = None
    if len(candles) >= 2:
        prev = candles[-2]["c"]
    elif candles:
        prev = candles[-1]["c"]
    if prev is None:
        prev = num(meta.get("previousClose")) or num(meta.get("chartPreviousClose"))

    change = None
    change_pct = None
    if price is not None and prev:
        change = price - prev
        change_pct = change / prev * 100

    last = candles[-1] if candles else {}
    return {
        "symbol": symbol,
        "name": meta.get("longName") or meta.get("shortName") or symbol,
        "nameEn": meta.get("longName") or meta.get("shortName") or symbol,
        "exchange": meta.get("fullExchangeName") or meta.get("exchangeName"),
        "currency": meta.get("currency") or ("KRW" if is_korean(symbol) else "USD"),
        "price": round_price(price),
        "prevClose": round_price(prev),
        "change": round_price(change),
        "changePercent": round(change_pct, 2) if change_pct is not None else None,
        "open": round_price(num(meta.get("regularMarketOpen")) or last.get("o")),
        "high": round_price(num(meta.get("regularMarketDayHigh")) or last.get("h")),
        "low": round_price(num(meta.get("regularMarketDayLow")) or last.get("l")),
        "volume": int(num(meta.get("regularMarketVolume")) or last.get("v") or 0),
        "high52w": round_price(num(meta.get("fiftyTwoWeekHigh"))),
        "low52w": round_price(num(meta.get("fiftyTwoWeekLow"))),
        "marketTime": num(meta.get("regularMarketTime")),
        "candles": candles,
    }


# --------------------------------------------------------------------------- #
# 밸류에이션: 미국(Yahoo) / 국내(Naver)
# --------------------------------------------------------------------------- #
def fetch_us_fundamentals(symbol: str) -> dict:
    out = {}
    crumb = yahoo_crumb()
    if not crumb:
        return out
    try:
        url = QUOTE_SUMMARY_URL.format(symbol=urllib.parse.quote(symbol), crumb=urllib.parse.quote(crumb))
        data = http_get_json(url)
        res = ((data.get("quoteSummary") or {}).get("result") or [None])[0]
        if not res:
            return out
        sd = res.get("summaryDetail") or {}
        ks = res.get("defaultKeyStatistics") or {}
        fd = res.get("financialData") or {}
        pr = res.get("price") or {}

        out["marketCap"] = num(pr.get("marketCap")) or num(sd.get("marketCap"))
        out["per"] = num(sd.get("trailingPE")) or num(ks.get("forwardPE"))
        out["forwardPer"] = num(sd.get("forwardPE"))
        out["pbr"] = num(ks.get("priceToBook"))
        out["eps"] = num(ks.get("trailingEps"))
        out["bps"] = num(ks.get("bookValue"))
        dy = num(sd.get("dividendYield"))
        out["dividendYield"] = round(dy * 100, 2) if dy is not None and dy < 1.5 else dy
        out["dividendPerShare"] = num(sd.get("dividendRate"))
        out["high52w"] = out.get("high52w") or round_price(num(sd.get("fiftyTwoWeekHigh")))
        out["low52w"] = out.get("low52w") or round_price(num(sd.get("fiftyTwoWeekLow")))
        out["recommendation"] = fd.get("recommendationKey")
        out["targetMeanPrice"] = round_price(num(fd.get("targetMeanPrice")))
    except Exception as e:  # noqa: BLE001
        print(f"  · 미국 밸류에이션 실패({symbol}): {e}", file=sys.stderr)
    return out


def fetch_kr_fundamentals(symbol: str) -> dict:
    """네이버 증권 모바일 API: PER/PBR/배당수익률/시가총액/한글 종목명."""
    out = {}
    code = korean_code(symbol)
    try:
        data = http_get_json(NAVER_URL.format(code=code), ua=MOBILE_UA)
    except Exception as e:  # noqa: BLE001
        print(f"  · 네이버 밸류에이션 실패({symbol}): {e}", file=sys.stderr)
        return out

    if data.get("stockName"):
        out["name"] = data["stockName"]
        out["nameKo"] = data["stockName"]

    infos = {i.get("code"): i.get("value") for i in data.get("totalInfos", [])}

    def pick(key):
        v = infos.get(key)
        return num(v) if v else None

    out["per"] = pick("per")
    out["pbr"] = pick("pbr")
    out["eps"] = pick("eps")
    out["bps"] = pick("bps")
    out["dividendYield"] = pick("dividendYieldRatio")
    out["dividendPerShare"] = pick("dividend")

    # 시가총액: "1,049조 4,070억" 형태 → 숫자
    mv = infos.get("marketValue")
    if mv:
        total = 0.0
        m_jo = re.search(r"([\d,\.]+)\s*조", mv)
        m_eok = re.search(r"([\d,\.]+)\s*억", mv)
        if m_jo:
            total += float(m_jo.group(1).replace(",", "")) * 1e12
        if m_eok:
            total += float(m_eok.group(1).replace(",", "")) * 1e8
        if total:
            out["marketCap"] = round(total)

    h52 = num(infos.get("highPriceOf52Weeks"))
    l52 = num(infos.get("lowPriceOf52Weeks"))
    if h52:
        out["high52w"] = round_price(h52)
    if l52:
        out["low52w"] = round_price(l52)
    return out


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def load_symbols() -> tuple[list[str], list[str]]:
    """(defaults, universe) 반환."""
    if os.path.exists(SYMBOLS_FILE):
        with open(SYMBOLS_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        if isinstance(cfg, list):
            syms = [str(s).upper() for s in cfg]
            return syms, syms
        defaults = cfg.get("defaults") or cfg.get("symbols") or DEFAULT_SYMBOLS
        universe = cfg.get("universe") or defaults
        defaults = [str(s).strip().upper() for s in defaults]
        universe = [str(s).strip().upper() for s in universe]
        for d in defaults:
            if d not in universe:
                universe.insert(0, d)
        return defaults, universe
    return list(DEFAULT_SYMBOLS), list(DEFAULT_SYMBOLS)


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


def build_stock(symbol: str) -> dict:
    symbol = yahoo_symbol(symbol)
    base = fetch_chart(symbol)
    fundamentals = fetch_kr_fundamentals(symbol) if is_korean(symbol) else fetch_us_fundamentals(symbol)

    market = "KR" if is_korean(symbol) else "US"
    ticker = korean_code(symbol) if market == "KR" else symbol
    name = fundamentals.get("name") or base.get("name") or symbol

    return {
        "symbol": symbol,
        "ticker": ticker,
        "name": name,
        "nameEn": base.get("nameEn"),
        "market": market,
        "exchange": base.get("exchange"),
        "currency": base.get("currency"),
        "price": base.get("price"),
        "prevClose": base.get("prevClose"),
        "change": base.get("change"),
        "changePercent": base.get("changePercent"),
        "open": base.get("open"),
        "high": base.get("high"),
        "low": base.get("low"),
        "volume": base.get("volume"),
        "marketCap": fundamentals.get("marketCap"),
        "per": fundamentals.get("per"),
        "forwardPer": fundamentals.get("forwardPer"),
        "pbr": fundamentals.get("pbr"),
        "eps": fundamentals.get("eps"),
        "bps": fundamentals.get("bps"),
        "high52w": fundamentals.get("high52w") or base.get("high52w"),
        "low52w": fundamentals.get("low52w") or base.get("low52w"),
        "dividendYield": fundamentals.get("dividendYield"),
        "dividendPerShare": fundamentals.get("dividendPerShare"),
        "targetMeanPrice": fundamentals.get("targetMeanPrice"),
        "recommendation": fundamentals.get("recommendation"),
        "source": "yahoo+naver" if market == "KR" else "yahoo",
        "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "candles": base.get("candles", []),
    }


def summarize(stock: dict) -> dict:
    """index.json 용 요약 (차트 데이터 제외)."""
    keys = [
        "symbol", "ticker", "name", "market", "exchange", "currency", "price", "prevClose",
        "change", "changePercent", "volume", "marketCap", "per", "pbr", "high52w", "low52w",
        "dividendYield", "updatedAt",
    ]
    return {k: stock.get(k) for k in keys}


def run_coin_collector(top: int = 50) -> None:
    """빗썸 코인 스냅샷(fetch_coins.py)을 이어서 수집한다. 실패해도 주식 결과는 그대로 둔다."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fetch_coins.py")
    if not os.path.exists(script):
        return
    print("\n· 빗썸 코인 데이터 수집 (scripts/fetch_coins.py)")
    try:
        subprocess.run([sys.executable, script, "--top", str(top)], check=False, timeout=900)
    except Exception as e:  # noqa: BLE001
        print(f"  · 코인 수집을 건너뜁니다: {e}", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="특정 심볼만 갱신")
    ap.add_argument("--defaults-only", action="store_true", help="기본 묶음(stocks.json)만 갱신")
    ap.add_argument("--no-coins", action="store_true", help="빗썸 코인 수집을 건너뛴다")
    args = ap.parse_args()

    defaults, universe = load_symbols()
    if args.only:
        universe = [s.upper() for s in args.only]
        defaults = [d for d in defaults if d in universe] or universe
    if args.defaults_only:
        universe = list(defaults)

    os.makedirs(SYMBOL_DIR, exist_ok=True)

    old_index = read_json(INDEX_FILE, {}) or {}
    index_items = {i["symbol"]: i for i in (old_index.get("items") or []) if i.get("symbol")}
    old_bundle = read_json(BUNDLE_FILE, {}) or {}
    bundle_stocks = dict(old_bundle.get("stocks") or {})

    ok, failed = 0, []
    for i, sym in enumerate(universe, 1):
        norm = yahoo_symbol(sym)
        try:
            stock = build_stock(norm)
            if not stock.get("candles"):
                raise RuntimeError("일봉 데이터 없음")
            write_json(os.path.join(SYMBOL_DIR, file_slug(norm) + ".json"), stock)
            index_items[norm] = summarize(stock)
            if norm in defaults:
                bundle_stocks[norm] = stock
            ok += 1
            print(f"[{i}/{len(universe)}] ✓ {norm} {stock.get('price')} {stock.get('currency')} ({len(stock['candles'])}일)")
        except Exception as e:  # noqa: BLE001
            failed.append(f"{norm}: {e}")
            print(f"[{i}/{len(universe)}] ✗ {norm} 실패: {e}", file=sys.stderr)
            # 기존 데이터가 있으면 그대로 유지 (사이트가 빈 화면이 되지 않도록)
        time.sleep(0.5 + random.random() * 0.4)

    if ok == 0:
        print("모든 종목 수집 실패 — 기존 파일 유지", file=sys.stderr)
        return 1

    now = datetime.now(KST).isoformat(timespec="seconds")
    source = "Yahoo Finance (chart, quoteSummary) + Naver 증권 (국내 밸류에이션)"

    # 1) 전체 요약 인덱스
    items = sorted(index_items.values(), key=lambda x: (x.get("market") or "", x.get("symbol") or ""))
    write_json(INDEX_FILE, {"generatedAt": now, "count": len(items), "items": items})

    # 2) 기본 묶음 (첫 화면 즉시 표시)
    available_bundle = {k: v for k, v in bundle_stocks.items() if k in defaults}
    write_json(
        BUNDLE_FILE,
        {
            "generatedAt": now,
            "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": source,
            "currencyNote": "국내 종목은 KRW, 미국 종목은 USD 기준입니다.",
            "symbols": sorted(available_bundle.keys()),
            "stocks": available_bundle,
        },
    )

    # 3) 목록에서 빠진 종목 파일 정리
    keep = {file_slug(s) + ".json" for s in universe}
    for name in os.listdir(SYMBOL_DIR):
        if name.endswith(".json") and name not in keep:
            try:
                os.remove(os.path.join(SYMBOL_DIR, name))
            except OSError:
                pass

    total_kb = sum(
        os.path.getsize(os.path.join(SYMBOL_DIR, f)) for f in os.listdir(SYMBOL_DIR) if f.endswith(".json")
    ) / 1024
    print(
        f"\n저장 완료 — 종목 {ok}개 성공 / {len(failed)}개 실패\n"
        f"  · public/data/index.json  ({len(items)}종목 요약)\n"
        f"  · public/data/stocks.json ({len(available_bundle)}종목 기본 묶음, "
        f"{os.path.getsize(BUNDLE_FILE)/1024:.0f} KB)\n"
        f"  · public/data/s/*.json    ({len(keep)}개 파일, {total_kb:.0f} KB)"
    )
    if failed:
        print("실패 목록:\n  " + "\n  ".join(failed), file=sys.stderr)

    # 주식 저장이 끝나면 빗썸 코인 스냅샷도 갱신 (워크플로는 이 스크립트 하나만 호출한다)
    if not args.only and not args.no_coins:
        run_coin_collector(top=50)
    return 0


if __name__ == "__main__":
    sys.exit(main())
