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

수집이 끝난 뒤에는 종목 목록을 스스로 관리한다(scripts/curate.py).
  · 상승 추세 주도주(5일선>20일선 정배열 & 현재가>60일선 & RSI<70)를 거래대금 상위에서 골라 추가
  · 하락 추세(5일선<20일선 역배열 & 현재가<60일선) 종목은 예외 없이 목록에서 제외
  · 시세를 못 받은 종목은 건드리지 않고, 목록이 최소 30종목 밑으로 내려가지 않게 안전장치
결과는 public/data/symbols.json 에 되쓰고 감사 기록(_auto)을 남긴다(워크플로가 이 폴더를 커밋한다).

시세를 다 받은 뒤에는 스윙 추천(scripts/swing.py)을 다시 계산해 index.json 에 싣는다.
  · 단기 스윙(며칠~2주): 매수 우위 + 5일선>20일선 정배열 + 5일선 눌림/단기 모멘텀, 손절 5일선
  · 중기 스윙(2~4주): 매수 우위 + 20일선>60일선 우상향 + 20일선 지지/높은 승률, 손절 20일선
  · 시장별 점수 상위 국내 12·미국 10종목까지(단기·중기 각 1자리 보장), 나머지 종목에는 비추천 사유(swingSkip) 한 줄

GitHub Actions(.github/workflows/update-stocks.yml)에서 주기적으로 실행되어
정적 사이트가 항상 '최근 데이터'를 들고 있도록 한다.

사용법:
  python scripts/fetch_stocks.py                  # symbols.json 전체 + 목록 자동 관리 (+ 코인)
  python scripts/fetch_stocks.py --only AAPL      # 특정 종목만 (코인·목록 관리 안 함)
  python scripts/fetch_stocks.py --defaults-only  # 기본 묶음만
  python scripts/fetch_stocks.py --no-coins       # 주식만
  python scripts/fetch_stocks.py --no-curate      # 종목 목록은 그대로 두고 시세만
  python scripts/fetch_stocks.py --curate-dry-run # 편입·제외 계획만 출력(파일 변경 없음)
  python scripts/fetch_stocks.py --backtest-only  # 저장된 일봉으로 신호 백테스트만 재계산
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
SYMBOLS_FILE = os.path.join(ROOT, "scripts", "symbols.json")   # 초기 시드(사람이 고치는 기본 목록)
STATE_FILE = os.path.join(DATA_DIR, "symbols.json")        # 자동 관리 결과(워크플로가 그대로 커밋하는 위치)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest  # noqa: E402  (같은 폴더의 신호 백테스트 모듈)
import curate  # noqa: E402  (같은 폴더의 종목 목록 규칙 모듈)
import quantum  # noqa: E402  (같은 폴더의 양자주 탭 데이터 모듈)
import watchlist  # noqa: E402  (같은 폴더의 ⭐ 종수 관심종목 탭 데이터 모듈)
import swing  # noqa: E402  (같은 폴더의 스윙 추천 모듈)

KST = timezone(timedelta(hours=9))

# 주도주 후보 수집처 (API 키 없이 쓰는 공개 엔드포인트)
NAVER_RANK_URL = "https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize=100"
YAHOO_SCREENER_URL = (
    "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds={scr}&count={count}"
)
YAHOO_TRENDING_URL = "https://query1.finance.yahoo.com/v1/finance/trending/US?count=25"
SYMBOLS_COMMENT = (
    "자동 관리되는 종목 목록(마지막 수집 결과). defaults는 첫 화면 종목(public/data/stocks.json), "
    "universe는 검색·추가 시 즉시 열리는 전체 목록(public/data/s/*.json)입니다. "
    "매 수집 때 상승 추세 주도주 편입·하락 추세 제외 규칙(scripts/curate.py)으로 다시 쓰이고, "
    "_auto 에 마지막 실행의 편입·제외 기록이 남습니다. "
    "이 파일은 GitHub Actions가 public/data 와 함께 커밋합니다."
)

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
def fetch_chart(symbol: str, range_: str = "2y") -> dict:
    params = urllib.parse.urlencode(
        {"range": range_, "interval": "1d", "includePrePost": "false", "events": "div,split"}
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
    """(defaults, universe) 반환.

    먼저 자동 관리 결과(public/data/symbols.json)를 읽고, 없으면 초기 시드
    (scripts/symbols.json)로 시작한다. 시드는 첫 실행·초기화용이다.
    """
    state = read_json(STATE_FILE, {}) or {}
    if isinstance(state, dict) and (state.get("universe") or state.get("defaults")):
        universe = [str(s).strip().upper() for s in (state.get("universe") or [])]
        defaults = [str(s).strip().upper() for s in (state.get("defaults") or [])]
        # 상태 파일은 기계가 쓴 결과이므로 없는 종목을 되살리지 않고 걸러내기만 한다.
        defaults = [d for d in defaults if d in universe]
        if not defaults:
            defaults = universe[:8]
        if universe:
            print(f"· 종목 목록: public/data/symbols.json ({len(universe)}종목, 기본 {len(defaults)})")
            return defaults, universe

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
        # 과거 신호 백테스트 (차트에 찍히는 매수·매도 신호와 같은 규칙)
        "signalBacktest": backtest.backtest_signals(base.get("candles")),
    }


def summarize(stock: dict) -> dict:
    """index.json 용 요약 (차트 전체는 빼고, 카드에 필요한 미니 스파크만 남긴다)."""
    keys = [
        "symbol", "ticker", "name", "market", "exchange", "currency", "price", "prevClose",
        "change", "changePercent", "volume", "marketCap", "per", "pbr", "high52w", "low52w",
        "dividendYield", "updatedAt",
    ]
    out = {k: stock.get(k) for k in keys}
    trend = curate.trend_brief(curate.trend_of(stock.get("candles")))
    if trend:
        out["trend"] = trend
    spark = curate.spark_closes(stock.get("candles"), 30)
    if spark:
        out["spark"] = spark
    # 신호 백테스트 — 봇도 index.json 만 읽어 바로 쓸 수 있게 평면 필드로도 넣는다
    bt = stock.get("signalBacktest")
    if bt is None and stock.get("candles"):
        bt = backtest.backtest_signals(stock.get("candles"))
    out.update(backtest.summary_fields(bt))
    return out


# --------------------------------------------------------------------------- #
# 종목 목록 자동 관리 — 상승 추세 주도주 편입 / 하락 추세 제외
# --------------------------------------------------------------------------- #
def collect_candidates() -> list[dict]:
    """국내(네이버 시가총액 상위·거래대금) + 미국(Yahoo 스크리너·급상승)에서 주도주 후보를 모은다."""
    out: list[dict] = []
    for market in ("KOSPI", "KOSDAQ"):
        for page in (1, 2):
            url = NAVER_RANK_URL.format(market=market, page=page)
            try:
                data = http_get_json(url, ua=MOBILE_UA)
                rows = curate.parse_naver_ranking(data, market)
            except Exception as e:  # noqa: BLE001
                print(f"  · 국내 후보 수집 실패({market} p{page}): {e}", file=sys.stderr)
                break
            if not rows:
                break
            out.extend(rows)
            time.sleep(0.4)
    for scr, count in (("most_actives", 50), ("day_gainers", 25)):
        try:
            data = http_get_json(YAHOO_SCREENER_URL.format(scr=scr, count=count))
            out.extend(curate.parse_yahoo_screener(data))
        except Exception as e:  # noqa: BLE001
            print(f"  · 미국 후보 수집 실패({scr}): {e}", file=sys.stderr)
    try:
        out.extend(curate.parse_yahoo_trending(http_get_json(YAHOO_TRENDING_URL)))
    except Exception as e:  # noqa: BLE001
        print(f"  · 미국 급상승 후보 수집 실패: {e}", file=sys.stderr)

    # 같은 종목이 여러 출처에 나오면 거래대금이 큰 쪽을 남긴다.
    merged: dict[str, dict] = {}
    for c in out:
        sym = c["symbol"]
        old = merged.get(sym)
        if old is None or (c.get("turnover") or 0) > (old.get("turnover") or 0):
            merged[sym] = c
    print(f"  · 주도주 후보 {len(merged)}종목 수집")
    return list(merged.values())


def evaluate_candidates(cands: list[dict]) -> list[dict]:
    """추세 판정 대상 후보의 차트를 받아 trend 를 붙인다(6개월치면 60일선까지 충분)."""
    evaluated: list[dict] = []
    marks = {"up": "▲", "hot": "!", "down": "▼", "flat": "·", "none": "?"}
    for i, c in enumerate(cands, 1):
        sym = c["symbol"]
        try:
            chart = fetch_chart(sym, range_="6mo")
            trend = curate.trend_of(chart.get("candles"))
            name = c.get("name") or chart.get("name") or sym
            evaluated.append({**c, "name": name, "trend": trend})
            print(f"  [{i}/{len(cands)}] {marks.get(trend['state'], '·')} {sym} {trend['state']} {name}")
        except Exception as e:  # noqa: BLE001
            print(f"  [{i}/{len(cands)}] ✗ {sym} 후보 판정 실패: {e}", file=sys.stderr)
        time.sleep(0.4 + random.random() * 0.3)
    return evaluated


def run_curation(defaults, universe, collected, now: str, min_universe: int = curate.MIN_UNIVERSE):
    """상승 추세 주도주 편입 / 하락 추세 제외 → (defaults, universe, record).

    collected: {symbol: 이번에 수집한 stock dict 또는 None} — 시세를 못 받은 종목은 None.
    """
    evaluations = {}
    for sym in universe:
        st = collected.get(sym)
        evaluations[sym] = curate.trend_of(st.get("candles")) if st and st.get("candles") else None

    up = sum(1 for e in evaluations.values() if curate.is_up(e))
    down = sum(1 for e in evaluations.values() if curate.is_down(e))
    missing = sum(1 for e in evaluations.values() if e is None)
    print(f"  · 현재 {len(universe)}종목 판정 — 상승 {up} · 하락 {down} · 그 밖 {len(universe) - up - down - missing} · 시세없음 {missing}")

    candidates = collect_candidates()
    shortlist = curate.preselect_candidates(candidates, universe)
    print(f"  · 추세 판정할 신규 후보 {len(shortlist)}종목 (거래대금 상위)")
    evaluated = evaluate_candidates(shortlist)

    plan = curate.plan_universe(universe, evaluations, evaluated, min_universe=min_universe)
    names = {sym: (st.get("name") if st else sym) for sym, st in collected.items()}
    for a in plan["added"]:
        names[a["symbol"]] = a.get("name") or a["symbol"]
    merged_evals = {**evaluations, **{a["symbol"]: a["trend"] for a in plan["added"]}}
    new_universe = plan["keep"] + [a["symbol"] for a in plan["added"]]
    caps = {sym: st.get("marketCap") for sym, st in collected.items() if st}
    new_defaults = curate.rebuild_defaults(defaults, new_universe, merged_evals, market_caps=caps)
    record = curate.curation_record(plan, merged_evals, now, names)
    return new_defaults, new_universe, record, plan


def write_symbols_json(defaults, universe, record) -> None:
    payload = {
        "_comment": SYMBOLS_COMMENT,
        "defaults": list(defaults),
        "universe": list(universe),
        "_auto": record,
    }
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, STATE_FILE)


def apply_swing(items, evaluations, now: str) -> dict | None:
    """index.json 항목에 스윙 추천(swing·swingSkip)을 채우고 요약(meta)을 돌려준다."""
    evs = {s: e for s, e in (evaluations or {}).items() if e}
    if not evs:
        return None
    try:
        result = swing.apply(items, evs)
        meta = swing.meta(result, now)
        print("\n· 스윙 추천 (단기 며칠~2주 / 중기 2~4주)")
        print(swing.summary(result, evs))
        print(f"  · 단기 {meta['shortCount']} · 중기 {meta['midCount']}종목 — public/data/index.json")
        return meta
    except Exception as e:  # noqa: BLE001 - 스윙 계산 실패가 시세 저장을 막지 않게
        print(f"  · 스윙 추천을 건너뜁니다(기존 값 유지): {e}", file=sys.stderr)
        return None


def refresh_backtests(universe, index_items, bundle_stocks) -> int:
    """저장된 일봉(public/data/s/*.json)만으로 신호 백테스트를 다시 계산한다.

    시세 조회가 없어 빠르고, 기존 시세·목록·수집 기록은 건드리지 않는다.
    index.json 항목과 기본 묶음(stocks.json)에도 같은 값을 써 넣어 봇과 화면이 바로 쓴다.
    스윙 추천도 같은 일봉으로 함께 다시 계산한다.
    """
    done, missing = 0, []
    swing_evals = {}
    for sym in universe:
        path = os.path.join(SYMBOL_DIR, file_slug(sym) + ".json")
        stock = read_json(path)
        if not stock or not stock.get("candles"):
            missing.append(sym)
            continue
        bt = backtest.backtest_signals(stock.get("candles"))
        if stock.get("signalBacktest") != bt:
            stock["signalBacktest"] = bt
            write_json(path, stock)
        if sym in bundle_stocks:
            bundle_stocks[sym]["signalBacktest"] = bt
        if sym in index_items:
            index_items[sym].update(backtest.summary_fields(bt))
        ev = swing.evaluate(stock, sym)
        if ev:
            swing_evals[sym] = ev
        done += 1

    now = datetime.now(KST).isoformat(timespec="seconds")
    old_index = read_json(INDEX_FILE, {}) or {}
    items = sorted(index_items.values(), key=lambda x: (x.get("market") or "", x.get("symbol") or ""))
    swing_meta = apply_swing(items, swing_evals, now)
    payload = {
        "generatedAt": old_index.get("generatedAt"),
        "backtestAt": now,
        "count": len(items),
        "items": items,
    }
    if swing_meta:
        payload["swing"] = swing_meta
    if old_index.get("curation"):
        payload["curation"] = old_index["curation"]
    write_json(INDEX_FILE, payload)

    old_bundle = read_json(BUNDLE_FILE, {}) or {}
    if old_bundle:
        bundle = dict(old_bundle)
        bundle["stocks"] = {k: v for k, v in bundle_stocks.items() if k in (old_bundle.get("stocks") or {})}
        bundle["symbols"] = [s for s in (old_bundle.get("symbols") or []) if s in bundle["stocks"]]
        write_json(BUNDLE_FILE, bundle)

    print(
        f"\n신호 백테스트 재계산 완료 — {done}종목 (일봉 없음 {len(missing)})\n"
        f"  · public/data/index.json  ({len(items)}종목, backtestAt {now})\n"
        f"  · public/data/s/*.json · stocks.json 동기화"
    )
    if missing:
        print("  · 일봉이 없어 건너뛴 종목: " + ", ".join(missing[:10]) + (" 외" if len(missing) > 10 else ""))
    return 0


def run_analysis() -> None:
    """📋 종목 분석 카드(analyze_stocks.py)를 이어서 갱신한다. 실패해도 기존 분석은 그대로 둔다."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analyze_stocks.py")
    if not os.path.exists(script):
        return
    print("\n· 종목 분석 카드 데이터 (scripts/analyze_stocks.py)")
    try:
        subprocess.run([sys.executable, script], check=False, timeout=1500)
    except Exception as e:  # noqa: BLE001
        print(f"  · 종목 분석을 건너뜁니다(기존 analysis.json 유지): {e}", file=sys.stderr)


def run_coin_collector(target: int = 100) -> None:
    """빗썸 코인 스냅샷(fetch_coins.py)을 이어서 수집한다. 실패해도 주식 결과는 그대로 둔다."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fetch_coins.py")
    if not os.path.exists(script):
        return
    print("\n· 빗썸 코인 데이터 수집 (scripts/fetch_coins.py)")
    try:
        subprocess.run([sys.executable, script, "--target", str(target)], check=False, timeout=1500)
    except Exception as e:  # noqa: BLE001
        print(f"  · 코인 수집을 건너뜁니다: {e}", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="특정 심볼만 갱신")
    ap.add_argument("--defaults-only", action="store_true", help="기본 묶음(stocks.json)만 갱신")
    ap.add_argument("--no-coins", action="store_true", help="빗썸 코인 수집을 건너뛴다")
    ap.add_argument("--no-curate", action="store_true", help="종목 목록 자동 관리(편입/제외)를 건너뛴다")
    ap.add_argument("--curate-dry-run", action="store_true", help="편입/제외 계획만 출력하고 파일은 그대로 둔다")
    ap.add_argument("--backtest-only", action="store_true", help="저장된 일봉으로 신호 백테스트만 다시 계산(시세 조회 없음)")
    ap.add_argument("--no-analysis", action="store_true", help="종목 분석 카드(analysis.json) 갱신을 건너뛴다")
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

    # 신호 백테스트만 다시 계산 (시세 조회 없이 저장된 일봉만 쓴다)
    if args.backtest_only:
        return refresh_backtests(universe, index_items, bundle_stocks)

    ok, failed = 0, []
    collected: dict[str, dict | None] = {}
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
            collected[norm] = stock
            ok += 1
            print(f"[{i}/{len(universe)}] ✓ {norm} {stock.get('price')} {stock.get('currency')} ({len(stock['candles'])}일)")
        except Exception as e:  # noqa: BLE001
            collected[norm] = None
            failed.append(f"{norm}: {e}")
            print(f"[{i}/{len(universe)}] ✗ {norm} 실패: {e}", file=sys.stderr)
            # 기존 데이터가 있으면 그대로 유지 (사이트가 빈 화면이 되지 않도록)
        time.sleep(0.5 + random.random() * 0.4)

    if ok == 0:
        print("모든 종목 수집 실패 — 기존 파일 유지", file=sys.stderr)
        return 1

    now = datetime.now(KST).isoformat(timespec="seconds")
    source = "Yahoo Finance (chart, quoteSummary) + Naver 증권 (국내 밸류에이션)"

    # 0) 종목 목록 자동 관리 — 상승 추세 주도주 편입 / 하락 추세 제외
    curation = None
    if not args.only and not args.defaults_only and not args.no_curate:
        print("\n· 종목 목록 자동 관리 (상승 추세 편입 / 하락 추세 제외)")
        try:
            new_defaults, new_universe, record, plan = run_curation(defaults, universe, collected, now)
            print(curate.summarize(record))
            if args.curate_dry_run:
                print("  (dry-run — symbols.json·데이터는 그대로 둡니다)")
                print("  편입 대상:")
                for a in record["added"]:
                    m = a.get("momentum20")
                    extra = f" · 20일 {m:+.1f}%" if m is not None else ""
                    print(f"    + {a['symbol']:<10} {a.get('name') or ''}{extra}")
                print("  제외 대상:")
                for r in record["removed"]:
                    print(f"    - {r['symbol']:<10} {r.get('name') or ''} — {r['reason']}")
                print(f"  · 기본 묶음: {', '.join(new_defaults)}")
            else:
                # 새로 편입한 종목은 상세 데이터까지 받아 목록에 바로 쓸 수 있게 한다
                for a in plan["added"]:
                    sym = a["symbol"]
                    try:
                        stock = build_stock(sym)
                        if not stock.get("candles"):
                            raise RuntimeError("일봉 데이터 없음")
                        write_json(os.path.join(SYMBOL_DIR, file_slug(sym) + ".json"), stock)
                        index_items[sym] = summarize(stock)
                        if sym in new_defaults:
                            bundle_stocks[sym] = stock
                        collected[sym] = stock
                        print(f"  + 편입 {sym} {stock.get('name')}")
                    except Exception as e:  # noqa: BLE001
                        print(f"  ✗ {sym} 편입 실패 — 목록에서 뺍니다: {e}", file=sys.stderr)
                        new_universe = [s for s in new_universe if s != sym]
                        new_defaults = [s for s in new_defaults if s != sym]
                        record["added"] = [a for a in record["added"] if a["symbol"] != sym]
                        record["addedCount"] = len(record["added"])
                    time.sleep(0.4 + random.random() * 0.3)
                # 제외된 종목은 요약·번들·상세 파일에서 같이 정리한다
                for r in plan["removed"]:
                    index_items.pop(r["symbol"], None)
                    bundle_stocks.pop(r["symbol"], None)
                    path = os.path.join(SYMBOL_DIR, file_slug(r["symbol"]) + ".json")
                    if os.path.exists(path):
                        try:
                            os.remove(path)
                        except OSError:
                            pass
                defaults, universe = new_defaults, new_universe
                curation = record
                print(f"  · 종목 목록 갱신 예정 — 기본 {len(defaults)} · 전체 {len(universe)}종목")
        except Exception as e:  # noqa: BLE001
            print(f"  · 목록 자동 관리를 건너뜁니다(기존 목록 유지): {e}", file=sys.stderr)

    # 목록(symbols.json)에 없는 종목은 요약에서도 빠지게 한다 (이전 실행의 잔여물 정리)
    if not args.only:
        allowed = set(universe)
        index_items = {k: v for k, v in index_items.items() if k in allowed}

    # 1) 전체 요약 인덱스 (스윙 추천 포함)
    items = sorted(index_items.values(), key=lambda x: (x.get("market") or "", x.get("symbol") or ""))
    # 스윙 추천은 전체 종목을 모아 시장별 상한을 정해야 하므로 전체 갱신일 때만 다시 계산한다
    swing_evals = {}
    if not args.only and not args.defaults_only:
        for sym, stock in collected.items():
            if not stock:
                continue
            ev = swing.evaluate(stock, sym)
            if ev:
                swing_evals[sym] = ev
    swing_meta = apply_swing(items, swing_evals, now)
    index_payload = {"generatedAt": now, "count": len(items), "items": items}
    if swing_meta:
        index_payload["swing"] = swing_meta
    if curation:
        index_payload["curation"] = curation
    write_json(INDEX_FILE, index_payload)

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

    # 3) 종목 목록(symbols.json) — 데이터 파일을 다 쓴 뒤에 저장해 부분 반영을 피한다
    if curation:
        write_symbols_json(defaults, universe, curation)
        print(f"  · public/data/symbols.json 저장 — 기본 {len(defaults)} · 전체 {len(universe)}종목")

    # 4) 목록에서 빠진 종목 파일 정리
    keep = {file_slug(s) + ".json" for s in universe}
    for name in os.listdir(SYMBOL_DIR):
        if name.endswith(".json") and name not in keep:
            try:
                os.remove(os.path.join(SYMBOL_DIR, name))
            except OSError:
                pass

    # 5) 양자주 전용 탭 데이터 — 목록 자동 관리와 무관하게 보유 6 + 관련주 4종목을 항상 갱신한다.
    #    (목록에서 빠진 종목은 상세 화면용 data/s/{SYMBOL}.json 도 여기서 다시 만든다)
    quantum_payload = None
    if not args.only and not args.defaults_only:
        print("\n· 양자주 탭 데이터 (scripts/quantum.py)")
        try:
            quantum_payload = quantum.collect(universe=set(universe), prefetched=collected)
            print(quantum.summary_text(quantum_payload))
        except Exception as e:  # noqa: BLE001
            print(f"  · 양자주 데이터를 건너뜁니다: {e}", file=sys.stderr)

    # 6) ⭐ 종수 관심종목 탭 데이터 — 사용자가 직접 고른 종목(두산에너빌리티·펩트론).
    #    양자주와 같은 이유로 목록 자동 관리와 무관하게 매번 갱신하고,
    #    목록에 없는 종목은 상세 화면용 data/s/{SYMBOL}.json 도 여기서 만든다.
    if not args.only and not args.defaults_only:
        print("\n· ⭐ 종수 관심종목 탭 데이터 (scripts/watchlist.py)")
        try:
            watch_payload = watchlist.collect(universe=set(universe), prefetched=collected)
            print(watchlist.summary_text(watch_payload))
        except Exception as e:  # noqa: BLE001
            print(f"  · 관심종목 데이터를 건너뜁니다: {e}", file=sys.stderr)

    # 7) 📋 종목 분석 카드 — 스윙 추천·보유·관심종목만 4항목 분석 (analysis.json)
    #    사용자가 요청한 대로 워크플로 파일은 건드리지 않고, 이 스크립트 흐름 안에서 호출한다.
    if not args.only and not args.defaults_only and not args.no_analysis:
        run_analysis()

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
        run_coin_collector(target=100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
