#!/usr/bin/env python3
"""📋 종목 분석 카드 데이터 (public/data/analysis.json)

`🔥 스윙 추천` · 한투 보유 종목 · `⭐ 종수 관심종목` 에 해당하는 주식만 골라
한국어 4항목 분석을 만들어 정적 JSON 으로 저장한다. (코인은 다루지 않는다)

  1) 무슨 회사인가 — 업종 + 회사 소개 (한국어 위키백과 → 없으면 영어 위키/야후 파이낸스)
  2) 최근 재료 · 이슈 — 네이버 증권 뉴스(국내) / 구글 뉴스 RSS(미국) 헤드라인 (날짜·출처)
  3) 실적 · 재무 — 시가총액·PER·PBR·ROE·매출·영업이익·부채비율 등 실제 조회값
  4) 주의할 리스크 — 적자·고PER·고부채·RSI 과열·이평선 역배열·52주 고점 대비 조정 등
                       실제 데이터에서 확인되는 것만 적는다.

원칙
  · 유료 LLM·유료 API 를 쓰지 않는다. 공개 소스(네이버 증권, 야후 파이낸스,
    위키백과 REST, 구글 뉴스 RSS)만 조합하고 표준 라이브러리로만 동작한다.
  · 조회되지 않은 수치는 추측해 채우지 않는다. 값이 없으면 그 항목을 빼거나 "-" 로 둔다.
  · 모든 항목에 updatedAt 을 남긴다.

실행
  python3 scripts/analyze_stocks.py              # 대상 종목 분석 (네트워크 사용)
  python3 scripts/analyze_stocks.py --static      # 저장된 일봉·기존 분석만으로 리스크 재계산
  python3 scripts/analyze_stocks.py --only WMB 034020.KS
  python3 scripts/analyze_stocks.py --holdings WMB,011200.KS

정기 갱신
  scripts/fetch_stocks.py 가 시세·양자주·관심종목을 갱신한 뒤 이 스크립트를 자동 호출한다.
  워크플로(.github/workflows/update-stocks.yml)는 public/data 를 통째로 커밋하므로
  analysis.json 도 같은 커밋·배포에 실린다. (워크플로 파일은 건드리지 않는다)
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fetch_stocks as fs  # noqa: E402  (HTTP·시세·지표 헬퍼 재사용)
import curate  # noqa: E402  (SMA·RSI 계산)

ROOT = os.path.dirname(HERE)
DATA_DIR = os.path.join(ROOT, "public", "data")
SYMBOL_DIR = os.path.join(DATA_DIR, "s")
INDEX_FILE = os.path.join(DATA_DIR, "index.json")
WATCHLIST_FILE = os.path.join(DATA_DIR, "watchlist.json")
QUANTUM_FILE = os.path.join(DATA_DIR, "quantum.json")      # ⚛️ 양자주 탭 14종목
HOLDINGS_FILE = os.path.join(DATA_DIR, "holdings.json")   # 선택: {"symbols": [...]}
ANALYSIS_FILE = os.path.join(DATA_DIR, "analysis.json")

KST = timezone(timedelta(hours=9))

# 한투 봇이 들고 있거나 최근에 들고 있던 종목. (2026-12-09 장부 기준 —
# 국내 positions 는 비어 있고 미국 봇이 WMB 3주 보유, 삼성생명·HMM 은 당일 청산)
# public/data/holdings.json 이 있으면 그 목록이 이 기본값을 대신한다.
HOLDINGS = [
    {"symbol": "WMB", "note": "한투 미국 봇 보유 3주", "tag": "holding"},
    {"symbol": "011200.KS", "note": "한투 국내 봇 12-09 청산(최근 보유)", "tag": "recent"},
    {"symbol": "032830.KS", "note": "한투 국내 봇 12-09 청산(최근 보유)", "tag": "recent"},
]

NAVER_NEWS_URL = "https://m.stock.naver.com/api/news/stock/{code}?pageSize=20"
NAVER_INDUSTRY_URL = "https://m.stock.naver.com/api/stocks/industry/{code}?pageSize=1"
NAVER_ANNUAL_URL = "https://m.stock.naver.com/api/stock/{code}/finance/annual"
WIKI_REST = "https://{lang}.wikipedia.org/api/rest_v1/page/summary/{title}"
WIKI_SEARCH = "https://{lang}.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&format=json&srlimit=5"
GNEWS_RSS = "https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"
YAHOO_PROFILE_URL = (
    "https://query1.finance.yahoo.com/v10/finance/quoteSummary/{symbol}"
    "?modules=assetProfile,financialData,defaultKeyStatistics,summaryDetail,price&crumb={crumb}"
)

UA = fs.UA
WIKI_UA = "jungjs-stock-analyzer/1.0 (personal stock dashboard; https://jungjs-stock.web.app)"

SECTOR_KO = {
    "Energy": "에너지", "Technology": "정보기술", "Healthcare": "헬스케어",
    "Financial Services": "금융", "Industrials": "산업재", "Consumer Cyclical": "경기소비재",
    "Consumer Defensive": "필수소비재", "Communication Services": "커뮤니케이션",
    "Utilities": "유틸리티", "Real Estate": "부동산", "Basic Materials": "소재",
}

INDUSTRY_KO = {
    "Oil & Gas Midstream": "천연가스 수송·처리(미드스트림)",
    "Software—Application": "응용 소프트웨어",
    "Software—Infrastructure": "소프트웨어 인프라",
    "Software - Infrastructure": "소프트웨어 인프라",
    "Software - Application": "응용 소프트웨어",
    "Specialty Industrial Machinery": "전력·산업 기계",
    "Utilities - Independent Power Producers": "민자 발전(전력 판매)·원전",
    "Utilities - Regulated Electric": "전력 유틸리티",
    "Information Technology Services": "IT 서비스",
    "Semiconductors": "반도체",
    "Semiconductor Equipment & Materials": "반도체 장비·소재",
    "Internet Content & Information": "인터넷 콘텐츠",
    "Credit Services": "신용카드·결제",
    "Discount Stores": "할인점·유통",
    "Specialty Retail": "전문 소매",
    "Biotechnology": "바이오테크",
    "Drug Manufacturers—General": "제약",
    "Medical Devices": "의료기기",
    "Aerospace & Defense": "항공우주·방산",
    "Banks—Diversified": "은행",
    "Insurance—Life": "생명보험",
    "Asset Management": "자산운용",
    "Capital Markets": "증권·자본시장",
    "Communication Equipment": "통신장비",
    "Electronic Components": "전자부품",
    "Auto Manufacturers": "자동차",
    "Machinery": "기계",
    "Railroads": "철도",
    "Marine Shipping": "해운",
    "Utilities—Regulated Electric": "전력 유틸리티",
    "Oil & Gas Integrated": "석유·가스 통합",
    "Oil & Gas E&P": "석유·가스 탐사·생산",
}

COMPANY_HINT = (
    "기업", "회사", "주식회사", "법인", "그룹", "제조", "서비스", "사업",
    "업체", "선사", "은행", "보험", "증권", "제약", "바이오", "플랫폼", "브랜드",
)


# --------------------------------------------------------------------------- #
# 파일·숫자 도우미
# --------------------------------------------------------------------------- #
def read_json(path, fallback=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return fallback


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, path)


def parse_num(value):
    """'1,234.5', '-', 'N/A', {'raw': ...} 를 숫자로. 없으면 None."""
    return fs.num(value)


def fmt_pct(v, digits=1, sign=False):
    if v is None:
        return "-"
    try:
        n = float(v)
    except (TypeError, ValueError):
        return "-"
    return f"{n:+.{digits}f}%" if sign else f"{n:.{digits}f}%"


def fmt_usd(v):
    """달러 금액 — B/M 단위."""
    if v is None:
        return "-"
    n = float(v)
    if abs(n) >= 1e12:
        return f"${n/1e12:,.2f}T"
    if abs(n) >= 1e9:
        return f"${n/1e9:,.2f}B"
    if abs(n) >= 1e6:
        return f"${n/1e6:,.1f}M"
    return f"${n:,.0f}"


def fmt_krw_won(n):
    """원 단위 금액 — 조/억으로 줄여 표기."""
    if n is None:
        return "-"
    n = float(n)
    if abs(n) >= 1e12:
        return f"{n/1e12:,.1f}조원"
    if abs(n) >= 1e8:
        return f"{n/1e8:,.0f}억원"
    return f"{n:,.0f}원"


def fmt_krw(eok):
    """네이버 재무제표 값(억원 단위)을 조/억 표기로."""
    if eok is None:
        return "-"
    return fmt_krw_won(float(eok) * 1e8)


def fmt_market_cap(v, currency):
    if v is None:
        return "-"
    return fmt_krw_won(v) if currency == "KRW" else fmt_usd(v)


def fmt_price(v, currency):
    if v is None:
        return "-"
    n = float(v)
    return f"{n:,.0f}원" if currency == "KRW" else f"${n:,.2f}"


def fmt_ratio(v):
    if v is None:
        return "-"
    return f"{float(v):,.1f}배"


def short_text(text, limit=320):
    """회사 소개를 2문장 안쪽으로 자른다 (문장 끝에서 자름)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return ""
    if len(t) <= limit:
        return t
    cut = t[:limit]
    ends = [cut.rfind(". "), cut.rfind("다."), cut.rfind(".")]
    end = max(ends)
    if end >= 80:
        return cut[: end + 1].strip()
    return cut.rstrip() + "…"


def kst_now():
    return datetime.now(KST)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def date_label(dt: datetime) -> str:
    return dt.astimezone(KST).strftime("%m-%d %H:%M")


# --------------------------------------------------------------------------- #
# 대상 종목
# --------------------------------------------------------------------------- #
def slug(symbol: str) -> str:
    return fs.file_slug(str(symbol).upper())


def load_holdings() -> list[dict]:
    payload = read_json(HOLDINGS_FILE, None)
    if isinstance(payload, dict) and isinstance(payload.get("symbols"), list):
        return [{"symbol": str(s).upper(), "note": "", "tag": "holding"} for s in payload["symbols"] if s]
    if isinstance(payload, list):
        return [{"symbol": str(s).upper(), "note": ""} for s in payload if s]
    return [dict(h) for h in HOLDINGS]


def pick_targets(index_payload, watch_payload, holdings=None, only=None, quantum_payload=None) -> list[dict]:
    """분석 대상 = 스윙 추천 + 보유 + 관심종목 + ⚛️ 양자주 탭 (심볼 기준 중복 제거, 순서 유지)."""
    targets: dict[str, dict] = {}

    def add(sym, name, tag, note=""):
        s = str(sym or "").upper()
        if not s:
            return
        cur = targets.get(s)
        if cur is None:
            targets[s] = {"symbol": s, "name": name or s, "tags": [tag] if tag else [], "note": note}
        else:
            if tag and tag not in cur["tags"]:
                cur["tags"].append(tag)
            if name and cur["name"] == cur["symbol"]:
                cur["name"] = name
            if note and not cur.get("note"):
                cur["note"] = note

    for item in (index_payload or {}).get("items") or []:
        sw = item.get("swing") or {}
        if sw.get("type") in ("short", "mid"):
            add(item.get("symbol"), item.get("name"), "swing-" + sw["type"])

    for item in (watch_payload or {}).get("items") or []:
        add(item.get("symbol"), item.get("nameKo") or item.get("name"), "watch", item.get("note") or "")

    # ⚛️ 양자주 탭 종목(보유 양자주 + 관련주 + 국내 양자보안) — 상세 화면의 📋 종목 분석 카드도 채운다
    for item in (quantum_payload or {}).get("items") or []:
        add(item.get("symbol"), item.get("nameKo") or item.get("name"), "quantum", item.get("note") or "")

    for h in holdings if holdings is not None else load_holdings():
        add(h.get("symbol"), h.get("name"), h.get("tag") or "holding", h.get("note") or "")

    out = list(targets.values())
    if only:
        wanted = {str(s).upper() for s in only}
        out = [t for t in out if t["symbol"] in wanted]
    return out


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def get_json(url, ua=UA, timeout=20, retries=2):
    return json.loads(fs.http_get(url, timeout=timeout, retries=retries, ua=ua).decode("utf-8"))


def get_text(url, ua=UA, timeout=20, retries=2) -> str:
    return fs.http_get(url, timeout=timeout, retries=retries, ua=ua).decode("utf-8", "replace")


# --------------------------------------------------------------------------- #
# 1) 무슨 회사인가
# --------------------------------------------------------------------------- #
def company_ok(text: str, needle: str, title: str = "") -> bool:
    if not text:
        return False
    if needle and needle.lower() not in text.lower():
        return False
    # 문서 제목이 회사명과 같아야 한다 — 'GST' 검색이 '부가가치세' 로 새는 것을 막는다
    if title:
        n = re.sub(r"[^0-9a-z가-힣]", "", needle.lower())
        t = re.sub(r"[^0-9a-z가-힣]", "", title.lower())
        if len(n) >= 2 and n not in t:
            return False
    return any(h in text for h in COMPANY_HINT)


def us_company_ok(text: str) -> bool:
    """한국어 위키의 미국 기업 문서인지 — 나라와 회사 표지를 함께 본다."""
    if not text or "미국" not in text:
        return False
    return any(m in text for m in ("기업", "회사", "상장", "제조", "체인", "브랜드"))


def company_ok_en(text: str, needle: str, title: str = "") -> bool:
    """영어 위키 문서가 회사 문서인지."""
    if not text or needle.lower() not in text.lower():
        return False
    if title:
        n = re.sub(r"[^0-9a-z]", "", needle.lower())
        t = re.sub(r"[^0-9a-z]", "", title.lower())
        if len(n) >= 2 and n not in t:
            return False
    low = text.lower()
    return any(m in low for m in (
        "company", "corporation", "inc.", "firm", "manufacturer", "provider", "retailer",
        "bank", "maker", "developer", "operator", "group", "business", "enterprise",
    ))


def wiki_summary(lang: str, title: str) -> dict | None:
    try:
        data = get_json(WIKI_REST.format(lang=lang, title=urllib.parse.quote(title, safe="")), ua=WIKI_UA)
    except Exception:  # noqa: BLE001
        return None
    extract = data.get("extract") or ""
    if not extract or data.get("type", "").lower() == "disambiguation":
        return None
    return {
        "text": extract,
        "title": data.get("title") or title,
        "url": ((data.get("content_urls") or {}).get("desktop") or {}).get("page") or "",
        "lang": lang,
    }


def wiki_langlink(title: str, lang: str = "ko") -> str | None:
    """영어 위키 문서에 연결된 다른 언어 문서 제목 (없으면 None)."""
    url = (
        "https://en.wikipedia.org/w/api.php?action=query&redirects=1&prop=langlinks"
        f"&lllang={lang}&format=json&titles={urllib.parse.quote(title, safe='')}"
    )
    try:
        data = get_json(url, ua=WIKI_UA)
        pages = ((data.get("query") or {}).get("pages") or {})
        for page in pages.values():
            links = page.get("langlinks") or []
            if links:
                return links[0].get("*") or links[0].get("title")
    except Exception:  # noqa: BLE001
        pass
    return None


def wiki_company(target: dict, stock: dict) -> dict | None:
    """회사 소개 — 이름이 실제로 그 문서에 나오는 경우에만 채택한다(동명 문서 방지)."""
    name_ko = target.get("name") or stock.get("name") or ""
    name_en = stock.get("nameEn") or (name_ko if stock.get("market") != "KR" else "")
    market = stock.get("market") or ("KR" if fs.is_korean(target["symbol"]) else "US")

    if market == "KR" and name_ko:
        for title in (name_ko, name_ko + " (기업)"):
            got = wiki_summary("ko", title)
            if got and company_ok(got["text"], name_ko, got.get("title") or title):
                return got
        try:
            found = get_json(WIKI_SEARCH.format(lang="ko", q=urllib.parse.quote(name_ko)), ua=WIKI_UA)
            for hit in ((found.get("query") or {}).get("search") or [])[:3]:
                got = wiki_summary("ko", hit["title"])
                if got and company_ok(got["text"], name_ko, got.get("title") or hit["title"]):
                    return got
        except Exception:  # noqa: BLE001
            pass
        return None

    if name_en:
        # 영어 위키에서 회사 문서를 찾고, 그 문서에 연결된 한국어 문서가 있으면 한국어로 쓴다.
        base_en = re.sub(r"^(the|a|an)\s+", "", name_en.strip(), flags=re.I)
        key = re.split(r"[\s,]+", re.sub(r"\b(Inc|Corp|Corporation|Company|Co|Ltd|plc|Holdings)\b\.?", "", base_en))[0].strip()
        if len(key) >= 3:
            try:
                found = get_json(WIKI_SEARCH.format(lang="en", q=urllib.parse.quote('"' + name_en + '"')), ua=WIKI_UA)
                nn = re.sub(r"[^0-9a-z]", "", name_en.lower())
                for hit in ((found.get("query") or {}).get("search") or [])[:3]:
                    title = hit.get("title") or ""
                    nt = re.sub(r"[^0-9a-z]", "", title.lower())
                    if not (nt and (nt == nn or nt in nn or nn in nt or nt.startswith(key.lower()))):
                        continue
                    en = wiki_summary("en", title)
                    if not en:
                        continue
                    ko_title = wiki_langlink(en["title"])
                    if ko_title:
                        ko = wiki_summary("ko", ko_title)
                        if ko and us_company_ok(ko["text"]):
                            return ko
                    if company_ok_en(en["text"], key, en.get("title") or title):
                        return en
            except Exception:  # noqa: BLE001
                pass
    return None


def naver_industry(code: str) -> str | None:
    try:
        info = get_json(fs.NAVER_URL.format(code=code), ua=fs.MOBILE_UA)
    except Exception:  # noqa: BLE001
        return None
    ic = info.get("industryCode")
    if not ic:
        return None
    try:
        data = get_json(NAVER_INDUSTRY_URL.format(code=ic), ua=fs.MOBILE_UA)
        return ((data.get("groupInfo") or {}).get("name")) or None
    except Exception:  # noqa: BLE001
        return None


def build_company(target, stock, profile, static=False, prev=None) -> dict:
    if static and prev:
        return dict(prev)

    market = stock.get("market") or "US"
    currency = stock.get("currency") or ("KRW" if market == "KR" else "USD")
    wiki = wiki_company(target, stock)
    industry = (profile or {}).get("industry") or None
    sector_en = None
    industry_en = None
    if profile:
        sector_en = profile.get("sector")
        industry_en = profile.get("industry")
    if market == "KR":
        listing = "코스피" if target["symbol"].endswith(".KS") else "코스닥"
        tail = f"{industry + ' 업종 · ' if industry else ''}{listing} 상장 · 시가총액 {fmt_market_cap(stock.get('marketCap'), currency)}"
    else:
        listing = exchange_ko(stock.get("exchange"))
        sector_ko = SECTOR_KO.get(sector_en or "", sector_en or "")
        industry_ko = industry_ko_of(industry_en)
        cats = " · ".join([x for x in (sector_ko, industry_ko) if x]) or "업종 미확인"
        tail = f"{listing} 상장 {cats} 기업. 시가총액 {fmt_market_cap(stock.get('marketCap'), currency)}"

    out = {"text": "", "source": "", "url": "", "original": "", "originalLang": "", "industry": industry or industry_en or ""}
    if wiki and wiki.get("lang") == "ko":
        out["text"] = short_text(wiki["text"])
        out["source"] = "한국어 위키백과"
        out["url"] = wiki.get("url") or ""
    elif wiki:  # 영어 위키
        out["text"] = tail + "."
        out["source"] = "영어 위키백과 · 야후 파이낸스"
        out["url"] = wiki.get("url") or ""
        out["original"] = short_text(wiki["text"], 260)
        out["originalLang"] = "en"
    else:
        out["text"] = tail + "."
        src = "네이버 증권" if market == "KR" else "야후 파이낸스"
        out["source"] = src
        if profile and profile.get("businessSummary"):
            out["original"] = short_text(profile["businessSummary"], 260)
            out["originalLang"] = "en"
    return out


# --------------------------------------------------------------------------- #
# 2) 최근 재료 · 이슈 (뉴스)
# --------------------------------------------------------------------------- #
def clean_title(title: str, press: str = "") -> str:
    t = re.sub(r"\s+", " ", html.unescape(str(title or ""))).strip()
    for suffix in (f" - {press}", f" | {press}", f" — {press}"):
        if press and t.endswith(suffix):
            t = t[: -len(suffix)].strip()
    return t


def naver_news(code: str, limit=5) -> list[dict]:
    try:
        data = get_json(NAVER_NEWS_URL.format(code=code), ua=fs.MOBILE_UA)
    except Exception:  # noqa: BLE001
        return []
    raw = []
    for group in data if isinstance(data, list) else []:
        raw.extend((group or {}).get("items") or [])
    out = []
    for it in raw:
        dt = None
        try:
            dt = datetime.strptime(str(it.get("datetime")), "%Y%m%d%H%M").replace(tzinfo=KST)
        except (TypeError, ValueError):
            pass
        title = clean_title(it.get("title") or it.get("titleFull") or "", it.get("officeName") or "")
        if not title:
            continue
        url = it.get("mobileNewsUrl") or ""
        if not url and it.get("officeId") and it.get("articleId"):
            url = f"https://n.news.naver.com/mnews/article/{it['officeId']}/{it['articleId']}"
        out.append({
            "title": title,
            "press": it.get("officeName") or "",
            "date": date_label(dt) if dt else "",
            "time": dt.timestamp() if dt else 0,
            "url": url,
            "_body": re.sub(r"\s+", " ", html.unescape(str(it.get("body") or ""))),
        })
    out.sort(key=lambda n: n.get("time") or 0, reverse=True)
    return dedupe_news(out)[:limit]


def google_news(query: str, hl="ko", gl="KR", ceid="KR:ko", limit=6) -> list[dict]:
    try:
        xml_text = get_text(GNEWS_RSS.format(q=urllib.parse.quote(query), hl=hl, gl=gl, ceid=ceid))
        root = ET.fromstring(xml_text)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for it in root.findall(".//item"):
        title = clean_title(it.findtext("title") or "")
        press = (it.findtext("source") or "").strip()
        title = clean_title(title, press)
        when = it.findtext("pubDate") or ""
        dt = None
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(when)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            pass
        if not title:
            continue
        out.append({
            "title": title,
            "press": press,
            "date": date_label(dt) if dt else "",
            "time": dt.timestamp() if dt else 0,
            "url": it.findtext("link") or "",
        })
    out.sort(key=lambda n: n.get("time") or 0, reverse=True)
    return out


def dedupe_news(items: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for n in items:
        key = re.sub(r"[^0-9a-z가-힣]", "", (n.get("title") or "").lower())[:40]
        if key and key in seen:
            continue
        seen.add(key)
        out.append(n)
    return out


def relevant_news(target, stock, news) -> list[dict]:
    """미국 종목은 티커/회사명이 제목에 있는 기사만 남긴다 (일반 시황 기사 제외)."""
    market = stock.get("market") or "US"
    if market == "KR" or not news:
        return news
    sym = target["symbol"].upper()
    key = re.sub(r"\b(Inc|Corp|Corporation|Company|Co|Ltd|Holdings|plc)\b\.?", "", stock.get("nameEn") or "").strip()
    key = (key.split()[0] if key else "").lower()
    kept = []
    for n in news:
        t = (n.get("title") or "").lower()
        if sym.lower() in t or (len(key) >= 4 and key in t):
            kept.append(n)
    return kept


def build_news(target, stock, static=False, prev=None) -> dict:
    if static and isinstance(prev, list):
        return {"items": list(prev), "query": ""}
    if static and isinstance(prev, dict) and prev:
        return {"items": list(prev.get("items") or []), "query": prev.get("query") or ""}
    market = stock.get("market") or "US"
    items = []
    query = ""
    if market == "KR":
        code = fs.korean_code(target["symbol"])
        name = target.get("name") or stock.get("name") or ""
        query = name
        cand = naver_news(code, limit=20)
        # 종목에 연결된 기사라도 일반 시황 기사가 섞인다 — 제목·본문에 회사명이 있는 기사만 남긴다
        related = [n for n in cand if name and name in ((n.get("title") or "") + (n.get("_body") or ""))]
        gnews = []
        if name and len(related) < 3:
            # 네이버 종목 뉴스가 부족할 때만 구글 뉴스 RSS 를 더 본다 (요청 수·시간 절약)
            gnews = [n for n in google_news(name, limit=8) if name in (n.get("title") or "")]
        items = dedupe_news(related + gnews)[:6]
        for n in cand:
            n.pop("_body", None)
    else:
        name_en = stock.get("nameEn") or target.get("name") or target["symbol"]
        query = f"{name_en} {target['symbol']}"
        items = google_news(query, hl="en-US", gl="US", ceid="US:en", limit=12)
        items = relevant_news(target, stock, items)[:6]
    for n in items:
        n.pop("time", None)
        n.pop("_body", None)
    return {"items": items, "query": query}


def news_source_label(news_items: list[dict]) -> str:
    """기사 링크의 출처를 그대로 적는다 (네이버 종목 뉴스 / 구글 뉴스 RSS)."""
    labels = []
    for n in news_items:
        url = str(n.get("url") or "")
        if "news.google." in url and "구글 뉴스 RSS" not in labels:
            labels.append("구글 뉴스 RSS")
        elif "naver.com" in url and "네이버 증권 종목 뉴스" not in labels:
            labels.append("네이버 증권 종목 뉴스")
    return " · ".join(labels)


def build_materials(news_items: list[dict]) -> list[str]:
    if not news_items:
        return ["최근 확인된 관련 뉴스가 없습니다."]
    out = []
    for n in news_items[:4]:
        date = n.get("date") or ""
        press = n.get("press") or ""
        prefix = " · ".join([x for x in (date, press) if x])
        out.append(f"{prefix} — {n.get('title')}" if prefix else n.get("title") or "")
    return out


# --------------------------------------------------------------------------- #
# 3) 실적 · 재무
# --------------------------------------------------------------------------- #
def naver_annual(code: str) -> dict:
    """네이버 연간 재무 — 확정치(isConsensus=N) 최근 2개 연도만 쓴다."""
    try:
        data = get_json(NAVER_ANNUAL_URL.format(code=code), ua=fs.MOBILE_UA)
    except Exception:  # noqa: BLE001
        return {}
    info = (data or {}).get("financeInfo") or {}
    years = [t for t in info.get("trTitleList") or [] if str(t.get("isConsensus", "N")).upper() == "N"]
    years.sort(key=lambda t: str(t.get("key") or ""))
    if not years:
        return {}
    rows = {r.get("title"): (r.get("columns") or {}) for r in info.get("rowList") or []}

    def value(row, key):
        cell = (rows.get(row) or {}).get(key) or {}
        return parse_num(cell.get("value"))

    def pack(t):
        key = str(t.get("key"))
        return {
            "year": t.get("title") or key,
            "revenue": value("매출액", key),
            "operatingProfit": value("영업이익", key),
            "netIncome": value("당기순이익", key),
            "operatingMargin": value("영업이익률", key),
            "roe": value("ROE", key),
            "debtRatio": value("부채비율", key),
            "eps": value("EPS", key),
            "bps": value("BPS", key),
        }

    latest = pack(years[-1])
    prev = pack(years[-2]) if len(years) >= 2 else {}
    latest["prev"] = prev
    latest["unit"] = "억원"
    return latest


def yahoo_profile(symbol: str, crumb: str) -> dict:
    if not crumb:
        return {}
    try:
        data = get_json(YAHOO_PROFILE_URL.format(symbol=urllib.parse.quote(symbol), crumb=urllib.parse.quote(crumb)))
        res = ((data.get("quoteSummary") or {}).get("result") or [None])[0] or {}
    except Exception:  # noqa: BLE001
        return {}
    ap = res.get("assetProfile") or {}
    fd = res.get("financialData") or {}
    ks = res.get("defaultKeyStatistics") or {}
    sd = res.get("summaryDetail") or {}
    pr = res.get("price") or {}

    def raw(v):
        return parse_num(v)

    return {
        "sector": ap.get("sector") or "",
        "industry": ap.get("industry") or "",
        "businessSummary": ap.get("longBusinessSummary") or "",
        "marketCap": raw(pr.get("marketCap")) or raw(sd.get("marketCap")),
        "per": raw(sd.get("trailingPE")),
        "forwardPer": raw(sd.get("forwardPE")),
        "pbr": raw(ks.get("priceToBook")),
        "eps": raw(ks.get("trailingEps")),
        "bps": raw(ks.get("bookValue")),
        "dividendYield": (lambda v: round(v * 100, 2) if v is not None and v < 1.5 else v)(raw(sd.get("dividendYield"))),
        "totalRevenue": raw(fd.get("totalRevenue")),
        "revenueGrowth": (lambda v: v * 100 if v is not None else None)(raw(fd.get("revenueGrowth"))),
        "operatingMargin": (lambda v: v * 100 if v is not None else None)(raw(fd.get("operatingMargins"))),
        "profitMargin": (lambda v: v * 100 if v is not None else None)(raw(fd.get("profitMargins"))),
        "returnOnEquity": (lambda v: v * 100 if v is not None else None)(raw(fd.get("returnOnEquity"))),
        "debtToEquity": raw(fd.get("debtToEquity")),
        "currentRatio": raw(fd.get("currentRatio")),
        "totalDebt": raw(fd.get("totalDebt")),
        "totalCash": raw(fd.get("totalCash")),
        "targetMeanPrice": raw(fd.get("targetMeanPrice")),
        "analystCount": raw(fd.get("numberOfAnalystOpinions")),
        "recommendation": fd.get("recommendationKey") or "",
        "financialCurrency": fd.get("financialCurrency") or "USD",
    }


def collect_financials(target, stock, profile, static=False, prev=None) -> dict:
    if static and prev:
        return dict(prev)
    market = stock.get("market") or "US"
    out = {
        "marketCap": stock.get("marketCap"),
        "per": stock.get("per"),
        "pbr": stock.get("pbr"),
        "eps": stock.get("eps"),
        "bps": stock.get("bps"),
        "dividendYield": stock.get("dividendYield"),
        "currency": stock.get("currency") or ("KRW" if market == "KR" else "USD"),
    }
    if market == "KR":
        annual = naver_annual(fs.korean_code(target["symbol"]))
        if annual:
            prev_year = annual.pop("prev", {}) or {}
            out.update({k: v for k, v in annual.items() if v is not None})
            out["prevYear"] = prev_year.get("year")
            for k in ("revenue", "operatingProfit", "netIncome", "operatingMargin", "roe", "debtRatio"):
                if prev_year.get(k) is not None:
                    out["prev" + k[0].upper() + k[1:]] = prev_year[k]
            out["unit"] = "억원"
        if profile:
            out["industry"] = profile.get("industry") or ""
    else:
        if profile:
            for k in ("marketCap", "per", "forwardPer", "pbr", "eps", "bps", "dividendYield",
                      "totalRevenue", "revenueGrowth", "operatingMargin", "profitMargin",
                      "returnOnEquity", "debtToEquity", "currentRatio", "targetMeanPrice",
                      "analystCount", "recommendation", "totalDebt", "totalCash"):
                if profile.get(k) not in (None, ""):
                    out[k] = profile[k]
            out["industry"] = profile.get("industry") or ""
            out["sector"] = profile.get("sector") or ""
        out.setdefault("currency", "USD")
        out["unit"] = "USD"
    return out


def yoy_note(cur, prev) -> str:
    """전년 대비 표기 — 적자 구간에서는 퍼센트 대신 적자 확대/축소로 적는다."""
    if cur is None or prev in (None, 0):
        return ""
    if cur < 0 or prev < 0:
        if cur < 0 and prev < 0:
            return " (적자 확대)" if abs(cur) > abs(prev) else " (적자 축소)"
        return " (적자 전환)" if cur < 0 else " (흑자 전환)"
    return f" ({fmt_pct((cur / prev - 1) * 100, 1, sign=True)})"


def build_financial_lines(fin: dict, currency: str) -> list[str]:
    lines = []
    head = []
    if fin.get("marketCap") is not None:
        head.append(f"시가총액 {fmt_market_cap(fin.get('marketCap'), currency)}")
    if fin.get("per") is not None:
        head.append(f"PER {fmt_ratio(fin.get('per'))}")
    if fin.get("pbr") is not None:
        head.append(f"PBR {fmt_ratio(fin.get('pbr'))}")
    if fin.get("dividendYield") is not None:
        dy = fin.get("dividendYield")
        head.append("배당 없음" if not dy else f"배당수익률 {fmt_pct(dy, 2)}")
    if head:
        lines.append(" · ".join(head))

    if fin.get("unit") == "억원":
        year = fin.get("year") or ""
        rev, prev_rev = fin.get("revenue"), fin.get("prevRevenue")
        if rev is not None:
            seg = f"매출 {fmt_krw(rev)}({year})"
            if prev_rev:
                seg += f" ← 전년 {fmt_krw(prev_rev)}" + yoy_note(rev, prev_rev)
            lines.append(seg)
        op, prev_op = fin.get("operatingProfit"), fin.get("prevOperatingProfit")
        if op is not None:
            seg = f"영업이익 {fmt_krw(op)}({year})"
            if prev_op:
                seg += f" ← 전년 {fmt_krw(prev_op)}" + yoy_note(op, prev_op)
            if fin.get("operatingMargin") is not None:
                seg += f" · 영업이익률 {fmt_pct(fin.get('operatingMargin'), 1)}"
            lines.append(seg)
        net = fin.get("netIncome")
        if net is not None:
            lines.append(f"순이익 {fmt_krw(net)}({year})")
        tail = []
        if fin.get("roe") is not None:
            tail.append(f"ROE {fmt_pct(fin.get('roe'), 1)}")
        if fin.get("debtRatio") is not None:
            tail.append(f"부채비율 {fmt_pct(fin.get('debtRatio'), 1)}")
        if tail:
            lines.append(" · ".join(tail) + (f" ({year})" if year else ""))
    else:
        rev, growth = fin.get("totalRevenue"), fin.get("revenueGrowth")
        if rev is not None:
            seg = f"TTM 매출 {fmt_usd(rev)}"
            if growth is not None:
                seg += f" (전년 대비 {fmt_pct(growth, 1, sign=True)})"
            if fin.get("operatingMargin") is not None:
                seg += f" · 영업이익률 {fmt_pct(fin.get('operatingMargin'), 1)}"
            lines.append(seg)
        tail = []
        if fin.get("profitMargin") is not None:
            tail.append(f"순이익률 {fmt_pct(fin.get('profitMargin'), 1)}")
        if fin.get("returnOnEquity") is not None:
            tail.append(f"ROE {fmt_pct(fin.get('returnOnEquity'), 1)}")
        if fin.get("debtToEquity") is not None:
            tail.append(f"부채비율(D/E) {fmt_pct(fin.get('debtToEquity'), 1)}")
        if fin.get("currentRatio") is not None:
            tail.append(f"유동비율 {float(fin.get('currentRatio')):,.2f}")
        if tail:
            lines.append(" · ".join(tail))
        if fin.get("targetMeanPrice") is not None:
            seg = f"애널리스트 평균 목표가 {fmt_price(fin.get('targetMeanPrice'), 'USD')}"
            if fin.get("analystCount"):
                seg += f" ({int(fin['analystCount'])}명)"
            if fin.get("recommendation") and str(fin["recommendation"]).lower() != "none":
                seg += f" · 투자의견 {rec_label(fin['recommendation'])}"
            lines.append(seg)
    return lines


def exchange_ko(ex: str | None) -> str:
    e = str(ex or "").lower()
    if e.startswith("nasdaq"):
        return "나스닥"
    if e in ("nyse", "nysemkt", "amex"):
        return "뉴욕증권거래소(NYSE)" if e == "nyse" else "미국증권거래소(AMEX)"
    if e in ("kse", "kospi"):
        return "코스피"
    if e in ("kosdaq", "kq"):
        return "코스닥"
    return ex or "미국"


def industry_ko_of(industry_en: str | None) -> str:
    name = str(industry_en or "")
    if not name:
        return ""
    return INDUSTRY_KO.get(name) or INDUSTRY_KO.get(name.replace(" - ", "—")) or name


def rec_label(key: str) -> str:
    return {
        "strong_buy": "강력 매수", "buy": "매수", "hold": "보유", "underperform": "시장 하회",
        "sell": "매도", "strong_sell": "강력 매도", "none": "없음",
    }.get(str(key).lower(), str(key))


# --------------------------------------------------------------------------- #
# 4) 주의할 리스크 (기술적 지표 + 재무)
# --------------------------------------------------------------------------- #
def technicals(candles: list[dict]) -> dict:
    closes = [c.get("c") for c in candles or [] if c.get("c") is not None]
    highs = [c.get("h") for c in candles or [] if c.get("h") is not None]
    lows = [c.get("l") for c in candles or [] if c.get("l") is not None]
    if not closes:
        return {}
    out = {"price": closes[-1]}
    for period in (5, 20, 60):
        series = curate.sma(closes, period)
        out[f"ma{period}"] = series[-1] if series else None
    rsis = curate.rsi(closes, 14)
    out["rsi"] = rsis[-1] if rsis else None
    if highs:
        out["high52w"] = max(highs[-252:]) if len(highs) >= 20 else max(highs)
    if lows:
        out["low52w"] = min(lows[-252:]) if len(lows) >= 20 else min(lows)
    return out


def build_risks(tech: dict, fin: dict, stock: dict) -> list[str]:
    risks = []
    cur = stock.get("currency") or fin.get("currency") or "USD"
    per = fin.get("per")
    eps = fin.get("eps")

    # 재무
    loss = False
    if fin.get("netIncome") is not None and fin["netIncome"] < 0:
        risks.append(f"최근 연도 순이익 적자 ({fmt_krw(fin['netIncome'])})")
        loss = True
    if fin.get("operatingProfit") is not None and fin["operatingProfit"] < 0:
        risks.append(f"최근 연도 영업이익 적자 ({fmt_krw(fin['operatingProfit'])})")
        loss = True
    # 절대 금액(국내)이 없고 비율(미국 TTM)만 있을 때만 비율로 적자를 알린다 (중복 방지)
    if fin.get("profitMargin") is not None and fin["profitMargin"] < 0 and fin.get("netIncome") is None:
        risks.append(f"순이익률 {fmt_pct(fin['profitMargin'], 1)} — 적자")
        loss = True
    if fin.get("operatingMargin") is not None and fin["operatingMargin"] < 0 and fin.get("operatingProfit") is None:
        risks.append(f"영업이익률 {fmt_pct(fin['operatingMargin'], 1)} — 영업 적자")
        loss = True
    if per is not None and per < 0:
        risks.append(f"적자로 PER 음수 ({fmt_ratio(per)}) — 이익 기준 밸류에이션 불가")
    elif per is not None and per >= 35 and not loss:
        risks.append(f"PER {fmt_ratio(per)} — 이익 대비 높은 밸류에이션")
    elif per is None and fin.get("netIncome") is None and eps is not None and eps < 0:
        risks.append("EPS 마이너스 — 적자 상태")
    debt = fin.get("debtRatio")
    if debt is not None and debt >= 200:
        risks.append(f"부채비율 {fmt_pct(debt, 1)} — 재무 부담 큼")
    de = fin.get("debtToEquity")
    if debt is None and de is not None and de >= 150:
        risks.append(f"부채비율(D/E) {fmt_pct(de, 1)} — 재무 부담 큼")
    rev, prev_rev = fin.get("revenue"), fin.get("prevRevenue")
    if rev is not None and prev_rev:
        if rev < prev_rev:
            risks.append(f"매출 감소 ({fmt_krw(prev_rev)} → {fmt_krw(rev)})")
    op, prev_op = fin.get("operatingProfit"), fin.get("prevOperatingProfit")
    if op is not None and prev_op and op < prev_op and op > 0 and prev_op > 0:
        risks.append(f"영업이익 감소 ({fmt_krw(prev_op)} → {fmt_krw(op)})")

    # 기술적
    rsi = tech.get("rsi")
    price = tech.get("price") or stock.get("price")
    if rsi is not None and rsi >= 70:
        risks.append(f"RSI(14) {rsi:.1f} — 과열권(70 이상), 단기 조정 부담")
    elif rsi is not None and rsi <= 30:
        risks.append(f"RSI(14) {rsi:.1f} — 과매도권, 반등 여부 확인 필요")
    ma5, ma20, ma60 = tech.get("ma5"), tech.get("ma20"), tech.get("ma60")
    if ma5 and ma20 and ma5 < ma20:
        risks.append(f"5일선({fmt_price(ma5, cur)})이 20일선({fmt_price(ma20, cur)}) 아래 — 단기 역배열")
    if price and ma60 and price < ma60:
        risks.append(f"현재가가 60일선({fmt_price(ma60, cur)}) 아래 — 중기 추세 약함")
    high, low = tech.get("high52w") or stock.get("high52w"), tech.get("low52w") or stock.get("low52w")
    if price and high and high > 0:
        from_high = (price / high - 1) * 100
        if from_high <= -20:
            risks.append(f"52주 최고 대비 {fmt_pct(from_high, 1)} — 긴 조정 구간")
    if price and low and low > 0:
        from_low = (price / low - 1) * 100
        if from_low >= 80:
            risks.append(f"52주 최저 대비 {fmt_pct(from_low, 1, sign=True)} — 단기 급등 부담")

    if not risks:
        risks.append("데이터에서 두드러지는 경고 신호는 없습니다 (RSI·이동평균·재무 지표 기준).")
    return risks[:5]


# --------------------------------------------------------------------------- #
# 종목 하나
# --------------------------------------------------------------------------- #
def load_stock(target, write_missing=True) -> dict | None:
    sym = target["symbol"]
    path = os.path.join(SYMBOL_DIR, slug(sym) + ".json")
    stock = read_json(path, None)
    if stock and stock.get("candles"):
        return stock
    try:
        stock = fs.build_stock(sym)
    except Exception as e:  # noqa: BLE001
        print(f"    · 시세 조회 실패({sym}): {e}", file=sys.stderr)
        return stock if stock else None
    if stock.get("candles"):
        if write_missing:
            write_json(path, stock)
        return stock
    return None


def analyze_one(target, prev, crumb, static=False, write_missing=True, refresh_company=False) -> dict | None:
    sym = target["symbol"]
    stock = load_stock(target, write_missing=write_missing)
    if not stock:
        return None
    market = stock.get("market") or ("KR" if fs.is_korean(sym) else "US")
    stock.setdefault("market", market)
    if stock.get("name") and (not target.get("name") or target.get("name") == sym):
        target["name"] = stock["name"]

    prev = prev or {}
    prev_company = prev.get("company") or {}
    has_company = bool(prev_company.get("text"))
    profile = {}
    if not static:
        if market == "KR":
            # 업종은 거의 바뀌지 않는다 — 이미 만들어 둔 소개가 있으면 그대로 쓴다
            if refresh_company or not has_company:
                profile = {"industry": naver_industry(fs.korean_code(sym)) or ""}
        else:
            # 미국은 재무(TTM)를 위해 야후 프로필을 매번 읽는다
            profile = yahoo_profile(sym, crumb)

    company = build_company(target, stock, profile,
                            static=static or (has_company and not refresh_company),
                            prev=prev_company)
    news = build_news(target, stock, static=static, prev=prev.get("news"))
    fin = collect_financials(target, stock, profile, static=static, prev=prev.get("financials"))
    tech = technicals(stock.get("candles") or [])
    if tech:
        # 화면의 52주 범위와 같은 값이 되도록 밸류에이션 소스의 52주 고/저를 우선한다
        tech["high52w"] = stock.get("high52w") or tech.get("high52w")
        tech["low52w"] = stock.get("low52w") or tech.get("low52w")

    item = {
        "symbol": sym,
        "name": target.get("name") or stock.get("name") or sym,
        "market": market,
        "currency": stock.get("currency") or fin.get("currency") or "USD",
        "exchange": stock.get("exchange") or "",
        "tags": list(target.get("tags") or []),
        "note": target.get("note") or "",
        "company": company,
        "news": news.get("items") or [],
        "newsSource": news_source_label(news.get("items") or []),
        "materials": build_materials(news.get("items") or []),
        "financials": fin,
        "financialLines": build_financial_lines(fin, stock.get("currency") or "USD"),
        "risks": build_risks(tech, fin, stock),
        "technical": {
            "price": tech.get("price"),
            "ma5": tech.get("ma5"),
            "ma20": tech.get("ma20"),
            "ma60": tech.get("ma60"),
            "rsi14": tech.get("rsi"),
            "high52w": tech.get("high52w") or stock.get("high52w"),
            "low52w": tech.get("low52w") or stock.get("low52w"),
        },
        "updatedAt": iso(kst_now()),
    }
    return item


def clean_item(item: dict) -> dict:
    """None·빈 문자열을 data JSON 에서 덜어 낸다 (화면은 '-' 로 표시)."""
    def walk(v):
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items() if x is not None and x != "" and walk(x) is not None}
        if isinstance(v, list):
            return [walk(x) for x in v if x is not None and x != ""]
        return v
    return walk(item)


def summarize(payload: dict) -> str:
    items = list((payload.get("items") or {}).values())
    lines = [f"  · 분석 {len(items)}종목 → public/data/analysis.json"]
    for it in items[:8]:
        risks = len(it.get("risks") or [])
        news = len(it.get("news") or [])
        lines.append(f"    - {it['symbol']:<10} {it.get('name'):<14} 뉴스 {news} · 리스크 {risks}")
    if len(items) > 8:
        lines.append(f"    … 외 {len(items)-8}종목")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="특정 심볼만 분석")
    ap.add_argument("--holdings", help="보유 심볼 목록 (콤마 구분) — 기본 HOLDINGS/ holdings.json")
    ap.add_argument("--static", action="store_true", help="네트워크 없이 저장된 일봉·기존 분석으로 재계산")
    ap.add_argument("--refresh-company", action="store_true", help="기존 회사 소개를 무시하고 위키·업종을 다시 조회")
    ap.add_argument("--no-write", action="store_true", help="파일을 쓰지 않고 결과만 출력(점검용)")
    args = ap.parse_args()

    index_payload = read_json(INDEX_FILE, {}) or {}
    watch_payload = read_json(WATCHLIST_FILE, {}) or {}
    quantum_payload = read_json(QUANTUM_FILE, {}) or {}
    holdings = None
    if args.holdings:
        holdings = [{"symbol": s.strip().upper(), "note": ""} for s in args.holdings.split(",") if s.strip()]

    targets = pick_targets(index_payload, watch_payload, holdings, only=args.only, quantum_payload=quantum_payload)
    prev_payload = read_json(ANALYSIS_FILE, {}) or {}
    prev_items = prev_payload.get("items") or {}
    crumb = "" if args.static else fs.yahoo_crumb()

    print(f"· 종목 분석 대상 {len(targets)}종목" + (" (static)" if args.static else ""))
    # --only 로 일부만 다시 만들 때는 나머지 종목의 기존 분석을 그대로 둔다
    items = {k: v for k, v in prev_items.items() if args.only and k not in {t["symbol"] for t in targets}}
    failed = []
    for i, target in enumerate(targets, 1):
        sym = target["symbol"]
        print(f"[{i}/{len(targets)}] {sym} {target.get('name') or ''}", end=" ")
        try:
            item = analyze_one(target, prev_items.get(sym), crumb, static=args.static,
                               write_missing=not args.no_write, refresh_company=args.refresh_company)
        except Exception as e:  # noqa: BLE001
            item = None
            print(f"✗ {e}", file=sys.stderr)
        if not item:
            failed.append(sym)
            # 이전 분석이 있으면 지우지 않는다 (일시적 네트워크 실패로 카드가 사라지지 않게)
            if sym in prev_items:
                items[sym] = prev_items[sym]
            continue
        items[sym] = clean_item(item)
        print(f"✓ 뉴스 {len(item['news'])} · 재무 {len(item['financialLines'])}줄 · 리스크 {len(item['risks'])}")
        if not args.static:
            time.sleep(0.35)

    if not items:
        print("분석 결과가 없습니다 — 기존 analysis.json 을 유지합니다.", file=sys.stderr)
        return 1

    now = iso(kst_now())
    payload = {
        "generatedAt": now,
        "updatedAt": now,
        "source": "네이버 증권 · 야후 파이낸스 · 위키백과 · 구글 뉴스 RSS (공개 데이터 자동 요약)",
        "disclaimer": "공개 데이터를 자동으로 정리한 참고 자료입니다. 투자 권유가 아니며, 판단 전 증권사 공시·시세를 확인하세요.",
        "rules": {
            "targets": "🔥 스윙 추천 + 한투 보유 + ⭐ 종수 관심종목 + ⚛️ 양자주 (코인 제외)",
            "company": "한국어 위키백과 우선, 없으면 업종·상장·시가총액 + 영문 위키 요약",
            "news": "국내=네이버 증권 뉴스, 미국=구글 뉴스 RSS(티커·회사명 포함 기사만)",
            "financials": "네이버 연간 재무(확정치) / 야후 파이낸스 TTM",
            "risks": "적자·고PER·고부채·RSI 70↑·이평선 역배열·52주 고점 대비 조정 등 데이터로 확인된 것만",
        },
        "count": len(items),
        "items": dict(sorted(items.items())),
    }
    if failed:
        payload["failed"] = failed

    if args.no_write:
        print(json.dumps(payload["items"], ensure_ascii=False, indent=2)[:2000])
        return 0

    write_json(ANALYSIS_FILE, payload)
    print(summarize(payload))
    if failed:
        print("  · 실패(이전 분석 유지): " + ", ".join(failed), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
