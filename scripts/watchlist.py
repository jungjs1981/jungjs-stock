#!/usr/bin/env python3
"""⭐ 종수 관심종목 탭 데이터 (public/data/watchlist.json)

사용자가 직접 고른 관심종목(펩트론·미국 바이오 4종목 +
2026-12-10 추가한 미국 3테마 6종목 — 방산·우주 / AI 전력 / 사이버보안)의 '저점·지지선 현황'을 계산한다.
계산 규칙과 화면에 쓰는 값은 ⚛️ 양자주 탭(scripts/quantum.py)과 완전히 같다.

  · 현재가·전일대비 등락률·최근 종가(스파크라인 — 최근 6개월)
  · 이동평균 MA5·MA20·MA60, RSI(14)
  · 1차 예상 저점(단기): MA20 — 20일선을 밑돌면 직전 20일 저점(low20)을 함께 적는다
  · 2차 바닥: 최근 6개월 최저점(low6m)
  · 현재가 → 각 지지선까지 거리(%)
  · 상태 배지: RSI 과매도 / RSI 30 돌파 반등 / 1차 예상 저점 근접(±3%) /
              20일선 위 숨고르기 / 하락 추세(대기) 등

[보유 종목은 이 파일이 정하지 않는다]
  여기 UNIVERSE 의 holding 은 항상 False 로 둔다. 토스증권 계좌에서 산 종목은
  오라클 auto-control 의 관심종목 API( watchlist_store.py )가 토스 보유를 읽어
  '💼 보유 종목'에 자동으로 넣고, 전량 매도하면 다음 조회부터 빠진다.
  (양자주 탭 6종목 — IONQ·RGTI·QUBT·QTEX·ARQQ·LAES — 은 양자주 탭에 있어 제외된다.)

[종목 추가·수정 방법]
  아래 UNIVERSE 목록에 한 줄만 더하거나 고치면 된다. 저장소에 푸시하면 다음 정기
  갱신(scripts/fetch_stocks.py → 이 모듈)부터 탭에 반영된다.
    {"symbol": "종목코드.KS|.KQ", "nameKo": "한글 이름", "holding": False,
     "note": "카드에 붙일 짧은 메모(선택)", "pick": "추천 사유 한 줄(선택)", "group": "kr"|"us"}
  국내 종목은 코드 끝에 .KS(코스피)·.KQ(코스닥)를 붙이고 group 을 "kr" 로 두면
  원화(예: '49,550원') 표기로 나온다.

fetch_stocks.py 가 시세 수집을 마친 뒤 quantum.collect() 다음에 이 모듈의 collect() 를
불러 watchlist.json 을 다시 쓰고, 자동 관리 목록(index.json)에 없는 종목은 상세 화면용
data/s/{SYMBOL}.json 도 함께 만들어 둔다.

  python scripts/watchlist.py            # watchlist.json 만 다시 생성(네트워크 사용)
  python scripts/watchlist.py --static   # 저장된 data/s/*.json 일봉만으로 재계산
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import quantum  # noqa: E402  (같은 폴더의 양자주 탭 모듈 — 계산·저장 규칙을 그대로 쓴다)
import curate  # noqa: E402

ROOT = os.path.dirname(HERE)
DATA_DIR = os.path.join(ROOT, "public", "data")
SYMBOL_DIR = os.path.join(DATA_DIR, "s")
WATCHLIST_FILE = os.path.join(DATA_DIR, "watchlist.json")
KST = quantum.KST

GUIDE = "양자주 탭과 같은 기준 — 20일선 지지 후 5일선 회복 · RSI 30 탈출 때 분할 진입 참고"
SPARK_POINTS = 126  # 6개월 ≈ 126 거래일

# 이 순서가 화면 카드 순서다. holding 은 모두 False — 보유는 토스 계좌에서 자동으로 온다
# (오라클 auto-control watchlist_store.py 가 토스 보유를 읽어 holding=True 로 표시한다).
UNIVERSE = [
    # ── 국내 ────────────────────────────────────────────────────────────
    # 두산에너빌리티 — 2026-12-10 전량 매도(정찰병 1주 정리). 그래도 지켜보는 종목으로는 남긴다.
    #   다시 토스에서 사면 서버가 보유로 표시하고, 여기서는 아무것도 하지 않는다.
    {"symbol": "034020.KS", "nameKo": "두산에너빌리티", "holding": False, "group": "kr"},
    {"symbol": "087010.KQ", "nameKo": "펩트론", "holding": False, "group": "kr"},
    # ── 미국 바이오 (2026-12-10 추천한 4종목) ─────────────────────────
    #   pick = 카드에 한 줄로 보이는 추천 사유 (없으면 그 줄을 그리지 않는다)
    {"symbol": "VRTX", "nameKo": "버텍스 파마슈티컬스", "holding": False, "note": "미국 바이오",
     "pick": "추천 1순위 · 안정형 눌림목", "group": "us"},
    {"symbol": "GILD", "nameKo": "길리어드 사이언스", "holding": False, "note": "미국 바이오",
     "pick": "12/23 FDA 모멘텀 · 배당", "group": "us"},
    {"symbol": "LLY", "nameKo": "일라이 릴리", "holding": False, "note": "미국 바이오",
     "pick": "비만약 대장주 · 눌림목", "group": "us"},
    {"symbol": "CORT", "nameKo": "코셉트 테라퓨틱스", "holding": False, "note": "미국 바이오",
     "pick": "고위험 · 12/17 FDA 결정", "group": "us"},
    # ── 미국 방산·우주 (2026-12-10 사용자 요청 — 테마 1) ────────────────
    {"symbol": "KTOS", "nameKo": "크라토스 디펜스", "holding": False, "note": "방산·우주",
     "pick": "무인기·방산 · 20일선 돌파", "group": "us"},
    {"symbol": "RKLB", "nameKo": "로켓랩", "holding": False, "note": "방산·우주",
     "pick": "우주 발사체 대장 · 추세 양호", "group": "us"},
    # ── 미국 AI 전력 (테마 2) ───────────────────────────────────────────
    {"symbol": "VST", "nameKo": "비스트라 에너지", "holding": False, "note": "AI 전력",
     "pick": "원전·전력 인프라 · 바자법 수혜", "group": "us"},
    {"symbol": "ETN", "nameKo": "이튼", "holding": False, "note": "AI 전력",
     "pick": "전력망 장비 핵심 · 눌림목", "group": "us"},
    # ── 미국 사이버보안 (테마 3) ────────────────────────────────────────
    {"symbol": "PANW", "nameKo": "팔로알토 네트웍스", "holding": False, "note": "사이버보안",
     "pick": "사이버보안 대장 · 기관 수급", "group": "us"},
    {"symbol": "CRWD", "nameKo": "크라우드스트라이크", "holding": False, "note": "사이버보안",
     "pick": "엔드포인트 보안 · AI/양자 보안 수혜", "group": "us"},
]


# --------------------------------------------------------------------------- #
# 한 종목 계산 — quantum.compute_item 을 그대로 쓰고 스파크만 6개월로 늘린다
# --------------------------------------------------------------------------- #
def compute_item(meta: dict, stock: dict) -> dict:
    item = quantum.compute_item(meta, stock)
    candles = stock.get("candles") or []
    spark6 = curate.spark_closes(candles, SPARK_POINTS)
    if spark6:
        item["spark"] = spark6
        item["sparkPoints"] = len(spark6)
    item["sparkDays"] = SPARK_POINTS
    if meta.get("pick"):
        item["pick"] = meta["pick"]        # 추천 사유 한 줄 (카드에 표시)
    return item


def _symbol_file(symbol: str) -> str:
    return os.path.join(SYMBOL_DIR, quantum.curate_slug(symbol) + ".json")


# --------------------------------------------------------------------------- #
# 수집
# --------------------------------------------------------------------------- #
def collect(universe=None, symbols=None, write_details: bool = True, prefetched: dict | None = None) -> dict | None:
    """관심종목 시세를 받아 public/data/watchlist.json 을 다시 쓴다.

    universe:  이번 수집에서 이미 상세 파일을 만든 종목 집합(있으면 그 파일은 건드리지 않는다)
    prefetched: 이미 받아 둔 종목 데이터(sym -> stock) — 같은 종목을 두 번 받지 않는다
    symbols:   특정 종목만 (테스트용)
    """
    import fetch_stocks as fs  # 같은 폴더 모듈 (네트워크·시세 파서 재사용)

    targets = [m for m in UNIVERSE if not symbols or m["symbol"] in symbols]
    if not targets:
        return None

    old = quantum.read_json(WATCHLIST_FILE, {}) or {}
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
                if write_details and sym not in universe:
                    detail = dict(stock)
                    detail["name"] = meta["nameKo"]
                    detail["nameKo"] = meta["nameKo"]
                    fs.write_json(path, detail)
            except Exception as e:  # noqa: BLE001
                print(f"  · 관심종목 {sym} 실패: {e}", file=sys.stderr)
                stock = quantum.read_json(path, None)
                if not stock or not stock.get("candles"):
                    if sym in old_items:
                        items.append(old_items[sym])
                        continue
                    failed.append(sym)
                    continue

        try:
            item = compute_item(meta, stock)
        except Exception as e:  # noqa: BLE001
            print(f"  · 관심종목 {sym} 계산 실패: {e}", file=sys.stderr)
            if sym in old_items:
                items.append(old_items[sym])
            failed.append(sym)
            continue

        if sym in old_items and not item.get("updatedAt"):
            item["updatedAt"] = old_items[sym].get("updatedAt")
        items.append(item)
        print(f"  · 관심종목 {sym} {meta['nameKo']} {item['price']} ({item['status']['label']})")

    if not items:
        print("  · 관심종목 데이터 없음 — 기존 파일 유지", file=sys.stderr)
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
        "summary": quantum.summarize(items),
        "items": items,
    }
    if failed:
        payload["failed"] = failed
    quantum.write_json(WATCHLIST_FILE, payload)
    return payload


def collect_static() -> dict | None:
    """네트워크 없이 저장된 data/s/*.json 일봉으로 watchlist.json 만 다시 계산한다."""
    old = quantum.read_json(WATCHLIST_FILE, {}) or {}
    items: list[dict] = []
    for meta in UNIVERSE:
        stock = quantum.read_json(_symbol_file(meta["symbol"]), None)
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
        "summary": quantum.summarize(items),
        "items": items,
    }
    quantum.write_json(WATCHLIST_FILE, payload)
    return payload


def summary_text(payload: dict | None) -> str:
    if not payload:
        return "  · 관심종목 데이터 없음"
    s = payload.get("summary") or {}
    return (
        f"  · public/data/watchlist.json ({payload.get('count')}종목 — 보유 {s.get('holdingCount')} · "
        f"관찰 {s.get('extraCount')} · 진입 참고 {s.get('buyCount')})"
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
    print("관심종목 데이터 갱신 완료")
    print(summary_text(payload))
    return 0 if payload else 1


if __name__ == "__main__":
    sys.exit(main())
