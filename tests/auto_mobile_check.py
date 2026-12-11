#!/usr/bin/env python3
"""
/auto 자동매매 관리 페이지 — 모바일 레이아웃 검사 + 스크린샷 (개발용)

실제 public/ 을 띄우되, 로그인(Firebase)과 제어 API 만 테스트용 대역으로 바꿔
실제 렌더링 경로(auto.js/auto.css)로 화면을 그린다.

  · Firebase 모듈(firebase-app.js / firebase-auth.js) → jungjs1981@gmail.com 로그인 대역
  · /api/bots, /api/toss/positions → tests/fixtures/auto-*.json
    (실제 서버 응답을 그대로 저장한 로컬 목업. 없으면 auto-*.sample.json 사용)
    실제 응답 파일은 .gitignore 로 저장소에 올리지 않는다.

준비:
    pip install playwright
    python -m playwright install chromium

실행:
    python tests/auto_mobile_check.py            # 검사 + 스크린샷
    python tests/auto_mobile_check.py --shots-only
결과 스크린샷: screenshots/60-auto-*
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import sys
import threading

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

# 샌드박스 환경에서 chromium 이 요구하는 라이브러리(libnspr4 등)가 시스템이 아닌
# 작업폴더에 받아져 있으면 그것을 찾도록 한다. (보통 CI·일반 PC에서는 no-op)
for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu", "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.path.dirname(HERE), "public")
SHOTS = os.path.join(os.path.dirname(HERE), "screenshots")
FIXTURES = os.path.join(HERE, "fixtures")


def load_fixture(name: str) -> dict:
    """auto-<name>.json(실제 응답을 저장한 로컬 목업) → 없으면 .sample.json.

    실제 응답 파일은 .gitignore 로 저장소에 올리지 않는다(보유 종목·규칙이 들어 있다).
    """
    real = os.path.join(FIXTURES, f"auto-{name}.json")
    sample = os.path.join(FIXTURES, f"auto-{name}.sample.json")
    path = real if os.path.exists(real) else sample
    print(f"  · 목업: {os.path.basename(path)}")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


BOTS = load_fixture("bots")
TOSS = load_fixture("toss")
CONFIGS = load_fixture("bot-configs")
KIS = load_fixture("kis-stage")
DIP = load_fixture("dip-buy")

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


FIREBASE_APP_STUB = """
export function initializeApp(config) { return { config }; }
export function getApps() { return []; }
"""

FIREBASE_AUTH_STUB = """
const USER = {
  email: 'jungjs1981@gmail.com',
  displayName: '정종수',
  getIdToken: async function () { return 'test-token'; },
};
export function getAuth(app) { return { app: app, currentUser: null, __stub: true }; }
export class GoogleAuthProvider { setCustomParameters() {} }
export function onAuthStateChanged(auth, cb) {
  auth.currentUser = USER;
  setTimeout(function () { cb(USER); }, 10);
  return function () {};
}
export function signInWithPopup() { return Promise.resolve(); }
export function signOut() { return Promise.resolve(); }
export function setPersistence() { return Promise.resolve(); }
export const browserLocalPersistence = {};
"""

CORS = {
    # 로그인 대역 + 로컬 서버(http://127.0.0.1)에서 부르므로 모든 출처 허용(테스트 전용)
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Authorization, Content-Type",
    "Cache-Control": "no-store",
}


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass


def configs_stub_response(body: dict, current: dict) -> dict:
    """POST /api/bot-configs 대역 — 서버처럼 값만 바꿔 최신 상태를 돌려준다."""
    bot_id = body.get("bot")
    bot = next((b for b in current["bots"] if b["id"] == bot_id), None)
    if bot is None:
        return {"ok": False, "code": "unknown_bot", "message": "없는 봇입니다."}
    values = body.get("values") or {}
    fields = {f["key"]: f for g in bot["groups"] for f in g["fields"]}
    for key, raw in values.items():
        f = fields.get(key)
        if f is None:
            return {"ok": False, "code": "unknown_field", "message": f"바꿀 수 없는 항목입니다. ({key})"}
        value = float(raw)
        kind = f["kind"]
        if kind == "bool":
            value = 1.0 if value >= 0.5 else 0.0
        elif kind in ("pct_frac_neg", "pct_num_neg"):
            value = -abs(value)
        elif kind in ("pct_frac_pos", "pct_num_pos"):
            value = abs(value)
        if value < f["min"] or value > f["max"]:
            return {"ok": False, "code": "out_of_range",
                    "message": f"{f['label']} 값은 {f['min']} ~ {f['max']} 사이에서 정할 수 있습니다."}
        f["value"] = value
        if kind == "bool":
            f["text"] = "켜짐" if value >= 0.5 else "꺼짐"
        else:
            f["text"] = (f"{value:.2f}".rstrip("0").rstrip(".") or "0") if kind.startswith(("pct_",)) \
                else str(int(round(value)))
        f["missing"] = False
    return {
        "ok": True, "bot": bot, "applied": "next_start",
        "changed": {k: float(v) for k, v in values.items()},
        "message": "저장했습니다. 지금은 봇이 꺼져 있어 다음 기동 때 반영됩니다.",
    }


def stub_routes(page) -> None:
    page.route("**/firebasejs/**/firebase-app.js", lambda r: r.fulfill(
        status=200, content_type="text/javascript", body=FIREBASE_APP_STUB))
    page.route("**/firebasejs/**/firebase-auth.js", lambda r: r.fulfill(
        status=200, content_type="text/javascript", body=FIREBASE_AUTH_STUB))
    page.route("**/api/bots", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS,
        body=json.dumps(BOTS, ensure_ascii=False)))
    page.route("**/api/bots/*/toggle", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS, body=json.dumps({"ok": True})))
    page.route("**/api/toss/positions", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS,
        body=json.dumps(TOSS, ensure_ascii=False)))
    page.route("**/api/kis-holdings", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS,
        body=json.dumps(KIS, ensure_ascii=False)))

    def configs_handler(route):
        request = route.request
        payload = json.loads(request.post_data) if request.post_data else {}
        data = configs_stub_response(payload, CONFIGS) if request.method == "POST" else CONFIGS
        if request.method == "POST":
            CONFIGS_SAVES.append(payload)
        route.fulfill(status=200, content_type="application/json", headers=CORS,
                      body=json.dumps(data, ensure_ascii=False))

    page.route("**/api/bot-configs", configs_handler)

    def dip_handler(route):
        """/api/toss/dip-buy — 조회는 목업, POST 는 저장된 값을 그대로 돌려준다(테스트 확인용)."""
        request = route.request
        payload = json.loads(request.post_data) if request.post_data else {}
        if request.method == "POST":
            symbol = request.url.rstrip("/").rsplit("/", 1)[-1]
            DIP_SAVES.append({"symbol": symbol, "body": payload})
            item = next((i for i in DIP["items"] if i["symbol"] == symbol), None)
            if item is None:
                route.fulfill(status=404, content_type="application/json", headers=CORS,
                              body=json.dumps({"ok": False, "code": "unknown_symbol",
                                               "message": "없는 종목입니다."}, ensure_ascii=False))
                return
            if payload.get("reset"):
                item.update({"state": "waiting", "state_label": "대기 중", "low_price": None,
                             "low_text": "", "touched": False, "can_reset": False})
                message = "다시 대기로 되돌렸습니다."
            elif "paused" in payload or "enabled" in payload:
                if not item.get("in_targets"):
                    route.fulfill(status=400, content_type="application/json", headers=CORS,
                                  body=json.dumps({"ok": False, "code": "need_target",
                                                   "message": "먼저 목표 저점과 매수 금액을 입력해 주세요."},
                                                  ensure_ascii=False))
                    return
                want = bool(payload.get("paused", not payload.get("enabled")))
                item.update({"paused": want, "active": not want,
                             "state_label": "꺼짐" if want
                             else DIP_STATE_LABELS.get(item.get("state"), "대기 중")})
                message = "저점 매수를 껐습니다." if want else "저점 매수를 다시 켰습니다."
            elif float(payload.get("target_price") or 0) == 0:
                item.update({"enabled": False, "in_targets": False, "active": False,
                             "target_price": None,
                             "budget": None, "target_text": "", "budget_text": "",
                             "state": "unset", "state_label": "미설정", "can_reset": False})
                message = "저점 매수를 해제했습니다."
            else:
                target = float(payload["target_price"])
                budget = float(payload["budget"])
                item.update({"enabled": True, "in_targets": True, "paused": False, "active": True,
                             "target_price": target, "budget": budget, "target_text": str(target),
                             "budget_text": str(int(budget)), "state": "waiting",
                             "state_label": "대기 중",
                             "message": f"{item['name']} 저장"})
                message = f"{item['name']} 목표 저점 저장했습니다."
            route.fulfill(status=200, content_type="application/json", headers=CORS,
                          body=json.dumps({"ok": True, "symbol": symbol, "item": item,
                                           "applied": "restarted", "changed": payload,
                                           "notes": [], "message": message}, ensure_ascii=False))
            return
        route.fulfill(status=200, content_type="application/json", headers=CORS,
                      body=json.dumps(DIP, ensure_ascii=False))

    page.route("**/api/toss/dip-buy**", dip_handler)


ACTIVE = [b for b in BOTS["bots"] if b["enabled"]]
STOPPED = [b for b in BOTS["bots"] if not b["enabled"]]
TOSS_SYMBOLS = [p["name"] for p in TOSS["positions"]]
DIP_STATE_LABELS = {"waiting": "대기 중", "touched": "최저가 추적 중",
                    "completed": "매수 완료"}
CONFIGS_SAVES: list[dict] = []    # /api/bot-configs POST 로 실제 보낸 본문(테스트 확인용)
DIP_SAVES: list[dict] = []        # /api/toss/dip-buy POST 로 실제 보낸 본문(테스트 확인용)


def family_of(bot_id: str) -> int:
    """표시 순서 계열 — 한투(0) → 코인(1) → 토스(2)."""
    if bot_id.startswith("kis"):
        return 0
    if bot_id.startswith(("bithumb", "upbit")):
        return 1
    return 2


def expected_order(bots) -> list[str]:
    """서버 순서와 무관하게 계열별로 묶인 순서(같은 계열 안에서는 서버 순서 유지)."""
    return [b["id"] for b in sorted(bots, key=lambda b: family_of(b["id"]))]


def rendered_ids(page, grid: str) -> list[str]:
    return page.evaluate(
        "(sel) => Array.from(document.querySelectorAll(sel + ' .bot-card')).map((c) => c.dataset.id)", grid)


def visible_in_first_screen(page, text: str) -> bool:
    """첫 화면(스크롤 없이) 안에 그 텍스트가 보이는지."""
    return page.evaluate("""(text) => {
      const vh = window.innerHeight;
      const hit = Array.from(document.querySelectorAll('body *')).find((el) => {
        if (el.children.length) return false;
        const t = (el.textContent || '').trim();
        if (t !== text) return false;
        const box = el.getBoundingClientRect();
        return box.width > 0 && box.height > 0 && box.top >= 0 && box.bottom <= vh + 1;
      });
      return Boolean(hit);
    }""", text)


def no_h_overflow(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1


def shoot(page, name: str, full: bool = False) -> str:
    path = os.path.join(SHOTS, name)
    page.screenshot(path=path, full_page=full)
    return path


def confirm_if_open(page, timeout_ms: int = 2500) -> bool:
    """확인 대화상자가 늦게 떠도(봇 실행 중 확인) 기다렸다가 OK 를 누른다."""
    waited = 0
    while waited < timeout_ms:
        if page.locator("#confirmDialog").is_visible():
            page.locator("#confirmOk").click()
            page.wait_for_timeout(600)
            return True
        page.wait_for_timeout(100)
        waited += 100
    return False


def run(p, shots_only: bool) -> int:
    os.makedirs(SHOTS, exist_ok=True)
    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}/auto.html"
    errors: list[str] = []

    browser = p.chromium.launch(args=["--no-sandbox"])
    try:
        # ── 모바일 390×844 (아이폰 12~14 폭) ────────────────────────
        ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                  device_scale_factor=2, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and "firebase" not in m.text.lower() else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        stub_routes(page)
        page.goto(base, wait_until="domcontentloaded")
        page.wait_for_selector(".bot-card", timeout=8000)
        page.wait_for_timeout(400)

        names = page.evaluate("Array.from(document.querySelectorAll('.bot-card h2')).map((h) => h.textContent.trim())")
        if shots_only:
            print("  봇 카드:", names)
        else:
            check("로그인 대역 → 대시보드 표시", page.locator("#board").is_visible())
            check("봇 카드 8개 렌더", len(names) == 8, json.dumps(names, ensure_ascii=False))
            active_ids = rendered_ids(page, "#botGrid")
            check("켜진 봇 순서: 한투(국내→미국) → 빗썸 AI → 토스",
                  active_ids == expected_order(ACTIVE), json.dumps(active_ids))
            kis_active = [i for i, b in enumerate(active_ids) if b.startswith("kis")]
            check("켜진 한투 봇이 나란히",
                  bool(kis_active) and kis_active == list(range(kis_active[0], kis_active[-1] + 1)),
                  json.dumps(active_ids))
            if "kis-swing" in active_ids and "kis-us" in active_ids:
                check("한투 국내 스윙 → 한투 미국 스윙 순서",
                      active_ids.index("kis-swing") + 1 == active_ids.index("kis-us"),
                      json.dumps(active_ids))
            check("가로 스크롤 없음(390)", no_h_overflow(page))
            for bot in ACTIVE:
                ok = visible_in_first_screen(page, bot["name"])
                check(f"첫 화면에 활성 봇 '{bot['name']}'", ok)
            switches_first = page.evaluate("""() => {
              const vh = window.innerHeight;
              return Array.from(document.querySelectorAll('.bot-card .switch')).filter((s) => {
                const b = s.getBoundingClientRect();
                return b.width > 0 && b.bottom <= vh + 1;
              }).length;
            }""")
            check("첫 화면에 보이는 스위치 4개 이상", switches_first >= 4, str(switches_first))
            check("첫 화면에 '전체 중지' 버튼", visible_in_first_screen(page, "전체 중지"))
            check("첫 화면에 요약(실행/장외)", page.evaluate("""() => {
              const el = document.getElementById('summaryLine');
              const b = el.getBoundingClientRect();
              return b.top >= 0 && b.bottom <= window.innerHeight + 1;
            }"""))

        shoot(page, "60-auto-mobile-390-top.png")
        shoot(page, "61-auto-mobile-390-full.png", full=True)
        page_h = page.evaluate("document.documentElement.scrollHeight")
        cards_fold = page.evaluate("""() => {
          const vh = window.innerHeight;
          return Array.from(document.querySelectorAll('#botGrid .bot-card')).filter((c) => {
            const r = c.getBoundingClientRect();
            return r.top < vh && r.bottom > 0;
          }).length;
        }""")
        print(f"  · 봇 페이지 높이 {page_h}px (첫 화면 높이 844px) · 첫 화면 활성 봇 카드 {cards_fold}개")

        # ── 토스 종목 탭 ─────────────────────────────────────────
        page.locator("#tabToss").click()
        page.wait_for_selector(".toss-card", timeout=8000)
        page.wait_for_timeout(500)
        toss_names_in_first = sum(1 for s in TOSS_SYMBOLS if visible_in_first_screen(page, s))
        # 상세 펼침 전에는 3단계 표가 접혀 있는지
        open_tables = page.evaluate(
            "Array.from(document.querySelectorAll('.toss-card table')).filter((t) => t.offsetParent !== null).length")
        strip_cells = page.evaluate(
            "Array.from(document.querySelectorAll('.toss-card .ts-cell')).filter((c) => c.offsetParent !== null).length")
        manual_cards = page.locator(".toss-card.is-manual")
        manual_tags = page.evaluate(
            "Array.from(document.querySelectorAll('.toss-card.is-manual .toss-tag')).map((t) => t.textContent)")
        manual_foot = page.evaluate(
            "(document.querySelector('.toss-card.is-manual .toss-foot') || {}).textContent || ''")
        manual_cells = page.evaluate(
            "Array.from(document.querySelectorAll('.toss-card.is-manual .ts-label')).map((t) => t.textContent)")
        manual_summary = page.evaluate(
            "(document.querySelector('#tossSummary') || {}).textContent || ''")
        if not shots_only:
            check("토스 탭 가로 스크롤 없음(390)", no_h_overflow(page))
            # 2026-12-09 글자 크기 확대(이름 17px·예정가 14.5px·등락률 아랫줄)로 카드가 조금 높아져
            # 카드 한 장이 더 늘어(직접 매수 카드) 첫 화면에는 3종목 이상만 보인다.
            check("토스 종목 3종목 이상 첫 화면에", toss_names_in_first >= 3,
                  f"{toss_names_in_first}/{len(TOSS_SYMBOLS)}")
            check("토스 카드 표는 기본 접힘", open_tables == 0, str(open_tables))
            check("토스 예정가 칸 = 종목당 3칸", strip_cells == 3 * len(TOSS_SYMBOLS), str(strip_cells))
            # 직접 매수 종목 카드 — 이평선 단계 대신 손절·본전 보호·트레일링 3줄
            # 직접 매수 종목 수는 계좌에 따라 달라진다(사용자가 앱에서 사면 늘어난다) — 1장 이상이면 된다
            check("직접 매수 카드 1개 이상", manual_cards.count() >= 1, str(manual_cards.count()))
            check("직접 매수 태그", "직접 매수 트레일링" in " ".join(manual_tags),
                  json.dumps(manual_tags, ensure_ascii=False))
            check("직접 매수 카드마다 기준선 3줄",
                  manual_cells == ["손절", "본전 보호", "트레일링"] * manual_cards.count(),
                  json.dumps(manual_cells, ensure_ascii=False))
            check("직접 매수 카드 평단 표시", "평단" in manual_foot, manual_foot[:60])
            check("직접 매수 카드 한 줄 설명", "매도 감시선이 바로 바뀝니다" in page.evaluate(
                "(document.querySelector('.toss-card.is-manual .toss-note') || {}).textContent || ''")
                and "개장 유예" in page.evaluate(
                "(document.querySelector('.toss-card.is-manual .toss-note') || {}).textContent || ''"),
                page.evaluate("(document.querySelector('.toss-card.is-manual .toss-note') || {}).textContent || ''"))
            check("직접 매수 종목은 합계에서 안내", "직접 매수" in manual_summary and "% 트레일링" in manual_summary,
                  manual_summary[:80])
        shoot(page, "62-auto-mobile-390-toss-top.png")
        shoot(page, "63-auto-mobile-390-toss-full.png", full=True)
        # 직접 매수 카드 상세 펼치기 — 표에 손절·본전·트레일링 3줄, 발동 시 '시장가 전량'
        if manual_cards.count():
            manual_cards.first.locator(".toss-more").click()
            page.wait_for_timeout(300)
            rows = page.evaluate(
                "Array.from(document.querySelectorAll('.toss-card.is-manual.is-open .toss-tiers tbody tr'))"
                ".map((tr) => tr.textContent)")
            if not shots_only:
                check("직접 매수 상세 3줄", len(rows) == 3, str(len(rows)))
                check("직접 매수 발동은 시장가 전량", all("시장가 전량" in r for r in rows),
                      json.dumps(rows, ensure_ascii=False)[:120])
            shoot(page, "62b-auto-mobile-390-toss-manual-open.png")
            manual_cards.first.locator(".toss-more").click()
            page.wait_for_timeout(200)
        toss_h = page.evaluate("document.documentElement.scrollHeight")
        print(f"  · 토스 페이지 높이 {toss_h}px")

        # ── ⚛️ 양자주 저점 반등 매수 (📱 토스 탭 안, 2026-12-11) ──────
        page.locator("#dipSection").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        dip_symbols = page.evaluate(
            "Array.from(document.querySelectorAll('#dipGrid .dip-card')).map((c) => c.dataset.symbol)")
        qnt = page.locator('#dipGrid .dip-card[data-symbol="QNT"]')
        if not shots_only:
            check("저점 매수 카드 7종목", dip_symbols == ["IONQ", "RGTI", "ARQQ", "QUBT", "LAES",
                                                    "QTEX", "QNT"],
                  json.dumps(dip_symbols))
            dip_lead = page.evaluate("(document.getElementById('dipLead') || {}).textContent || ''")
            check("저점 섹션 맨 위 안내(스위치를 끄면 감시만 쉼)",
                  page.locator("#dipLead").is_visible() and "스위치를 끄면" in dip_lead
                  and "지워지지 않고" in dip_lead and "감시만 쉽" in dip_lead, dip_lead[:120])
            check("퀀티넘 카드 기본 미설정",
                  qnt.locator(".dip-badge").text_content() == "미설정",
                  qnt.locator(".dip-badge").text_content())
            check("퀀티넘 목표·금액 입력칸 비어 있음",
                  qnt.locator(".dip-target").input_value() == ""
                  and qnt.locator(".dip-budget").input_value() == "")
            check("퀀티넘 현재가 표시", "$50.04" in qnt.locator(".dip-price strong").text_content(),
                  qnt.locator(".dip-price strong").text_content())
            check("최저가 추적 카드에 다시 대기 버튼",
                  page.locator('#dipGrid .dip-card[data-symbol="RGTI"] .dip-reset').count() == 1)
            check("저점 매수 가로 스크롤 없음(390)", no_h_overflow(page))
        shoot(page, "64-auto-mobile-390-dip.png")

        # 저장 — 목표·금액을 넣고 저장하면 서버로 그 값이 그대로 간다
        DIP_SAVES.clear()
        qnt.locator(".dip-target").fill("44.5")
        qnt.locator(".dip-budget").fill("300")
        qnt.locator(".dip-save").click()
        page.wait_for_timeout(400)
        if page.locator("#confirmDialog").is_visible():
            page.locator("#confirmOk").click()
            page.wait_for_timeout(1000)
        saved = [s for s in DIP_SAVES if s["symbol"] == "QNT"]
        if not shots_only:
            check("퀀티넘 저장 → POST target 44.5 · budget 300",
                  bool(saved) and saved[-1]["body"].get("target_price") == 44.5
                  and saved[-1]["body"].get("budget") == 300,
                  json.dumps(saved[-1] if saved else None, ensure_ascii=False))
            check("저장 뒤 카드 상태 '대기 중'", qnt.locator(".dip-badge").text_content() == "대기 중",
                  qnt.locator(".dip-badge").text_content())
        shoot(page, "64b-auto-mobile-390-dip-saved.png")

        # 켜기/끄기 스위치 — 7종목 카드 모두 (2026-12-11 #25099)
        DIP_SAVES.clear()
        switches = page.evaluate(
            "Array.from(document.querySelectorAll('#dipGrid .dip-card .dip-switch input'))"
            ".map((el) => ({sym: el.closest('.dip-card').dataset.symbol, on: el.checked}))")
        if not shots_only:
            check("저점 카드 7개 모두 켜기/끄기 스위치", len(switches) == 7, json.dumps(switches))
            check("IONQ 스위치 켜짐", next((s["on"] for s in switches if s["sym"] == "IONQ"), None) is True)
            # 목표·금액을 저장하면 그 종목은 곷바로 켜진다(서버 active) — 카드 스위치도 켜짐
            check("QNT 스위치 켜짐(저장하면 켜지는 종목)",
                  next((s["on"] for s in switches if s["sym"] == "QNT"), None) is True)
        #   미설정 종목을 켜면 저장 없이 안내만 — 입력칸이 비었을 때
        DIP_SAVES.clear()
        qubt = page.locator('#dipGrid .dip-card[data-symbol="QUBT"]')
        qubt.locator(".dip-switch input").click()
        page.wait_for_timeout(450)
        if not shots_only:
            check("미설정 종목 켜기 → 저장 없이 안내",
                  not DIP_SAVES and not qubt.locator(".dip-switch input").is_checked(),
                  json.dumps(DIP_SAVES, ensure_ascii=False))
            # 카드 안 강조 안내 + 빈 칸 포카스 (2026-12-11)
            alert_box = qubt.locator(".dip-alert")
            check("빈 칸으로 켜면 카드 안에 안내 문구",
                  alert_box.is_visible()
                  and alert_box.text_content().strip()
                  == "목표 저점($)과 매수 금액($)을 먼저 입력한 뒤 저장하거나 켜 주세요.",
                  alert_box.text_content() if alert_box.count() else "안내 없음")
            check("안내와 함께 빈 목표 칸에 포카스",
                  page.evaluate("document.activeElement && document.activeElement.classList.contains('dip-target')")
                  and page.evaluate(
                      "document.activeElement && document.activeElement.closest('.dip-card').dataset.symbol") == "QUBT")
            check("안내 글자 크기 14px", page.evaluate(
                "parseFloat(getComputedStyle(document.querySelector('#dipGrid .dip-card[data-symbol=\"QUBT\"] .dip-alert')).fontSize)") >= 13.9)
        shoot(page, "64d-auto-mobile-390-dip-need-input.png")

        #   값을 넣으면 안내가 사라지고, 스위치 하나로 '저장 + 켜짐'
        DIP_SAVES.clear()
        qubt.locator(".dip-target").fill("5.5")
        page.wait_for_timeout(200)
        if not shots_only:
            check("칸을 고치면 강조 안내 사라짐", not qubt.locator(".dip-alert").is_visible())
        qubt.locator(".dip-budget").fill("200")
        qubt.locator(".dip-switch input").click()
        page.wait_for_timeout(300)
        confirm_if_open(page)
        page.wait_for_timeout(900)
        qubt_saved = [s for s in DIP_SAVES if s["symbol"] == "QUBT"]
        if not shots_only:
            check("숫자 넣고 스위치 → POST target 5.5 · budget 200",
                  bool(qubt_saved) and qubt_saved[-1]["body"].get("target_price") == 5.5
                  and qubt_saved[-1]["body"].get("budget") == 200,
                  json.dumps(qubt_saved[-1] if qubt_saved else None, ensure_ascii=False))
            check("스위치 저장 뒤 켜짐(대기 중)",
                  qubt.locator(".dip-switch input").is_checked()
                  and qubt.locator(".dip-switch .cfg-switch-text").text_content() == "켜짐"
                  and qubt.locator(".dip-badge").text_content() == "대기 중",
                  qubt.locator(".dip-badge").text_content())
            check("스위치 저장 뒤 카드 안 안내 남지 않음", not qubt.locator(".dip-alert").is_visible())
        shoot(page, "64e-auto-mobile-390-dip-switch-save.png")
        #   RGTI 끄기 → POST paused true, 목표·금액 보존
        DIP_SAVES.clear()
        rgti = page.locator('#dipGrid .dip-card[data-symbol="RGTI"]')
        rgti_target_before = rgti.locator(".dip-target").input_value()
        rgti.locator(".dip-switch input").click()
        confirm_if_open(page)
        page.wait_for_timeout(600)
        rgti_off = [s for s in DIP_SAVES if s["symbol"] == "RGTI"]
        if not shots_only:
            check("켜기/끄기 → POST paused true",
                  bool(rgti_off) and rgti_off[-1]["body"].get("paused") is True,
                  json.dumps(rgti_off[-1] if rgti_off else None, ensure_ascii=False))
            check("끈 뒤 배지 '꺼짐'", rgti.locator(".dip-badge").text_content() == "꺼짐",
                  rgti.locator(".dip-badge").text_content())
            check("끈 뒤에도 목표·금액 보존",
                  rgti.locator(".dip-target").input_value() == rgti_target_before
                  and rgti_target_before not in ("", None), rgti_target_before)
        #   다시 켜기 → POST paused false, 저장해 둔 상태로 복귀
        DIP_SAVES.clear()
        rgti.locator(".dip-switch input").click()
        confirm_if_open(page)
        page.wait_for_timeout(600)
        rgti_on = [s for s in DIP_SAVES if s["symbol"] == "RGTI"]
        if not shots_only:
            check("다시 켜기 → POST paused false",
                  bool(rgti_on) and rgti_on[-1]["body"].get("paused") is False,
                  json.dumps(rgti_on[-1] if rgti_on else None, ensure_ascii=False))
            check("켠 뒤 배지 '최저가 추적 중'", rgti.locator(".dip-badge").text_content() == "최저가 추적 중",
                  rgti.locator(".dip-badge").text_content())
        shoot(page, "64c-auto-mobile-390-dip-switch.png")

        # 잘못된 값(0)은 저장하지 않고 안내만
        DIP_SAVES.clear()
        qnt.locator(".dip-target").fill("0")
        qnt.locator(".dip-save").click()
        page.wait_for_timeout(300)
        if not shots_only:
            check("목표 저점 0은 저장하지 않음", not DIP_SAVES, json.dumps(DIP_SAVES, ensure_ascii=False))

        # 해제(끄기) — 확인 뒤 target_price 0 으로 보낸다
        DIP_SAVES.clear()
        ionq_off = page.locator('#dipGrid .dip-card[data-symbol="IONQ"] .dip-off')
        ionq_off.click()
        page.wait_for_timeout(400)
        if page.locator("#confirmDialog").is_visible():
            page.locator("#confirmOk").click()
            page.wait_for_timeout(900)
        off = [s for s in DIP_SAVES if s["symbol"] == "IONQ"]
        if not shots_only:
            check("해제 → POST target_price 0",
                  bool(off) and off[-1]["body"].get("target_price") == 0,
                  json.dumps(off[-1] if off else None, ensure_ascii=False))

        # ── 360px (갤럭시 소형) ─────────────────────────────────
        page.set_viewport_size({"width": 360, "height": 780})
        page.locator("#tabBots").click()
        page.wait_for_timeout(300)
        if not shots_only:
            check("가로 스크롤 없음(360)", no_h_overflow(page))
        shoot(page, "65-auto-mobile-360-top.png")

        # ── 규칙 펼치기 ──────────────────────────────────────────
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        first_active = page.locator(".bot-card").first
        first_active.locator(".bot-more").first.click()
        page.wait_for_timeout(250)
        rules_visible = page.evaluate("""() => {
          const card = document.querySelector('.bot-card');
          const body = card.querySelector('.bot-body');
          return Boolean(card.classList.contains('is-open') && body && !body.hidden
            && card.querySelectorAll('.bot-rules li').length > 0 && body.offsetParent !== null);
        }""")
        if not shots_only:
            check("규칙 펼치기 동작", rules_visible)
            check("펼쳐도 가로 스크롤 없음", no_h_overflow(page))
        shoot(page, "66-auto-mobile-390-rules-open.png")
        page.locator(".bot-more").first.click()
        page.wait_for_timeout(150)

        # ── ⚙️ 전체 봇 세부 수치 설정 ───────────────────────────────
        fold = page.locator('#configFold')
        if not shots_only:
            check("설정 묶음 기본 접힘", fold.count() == 1 and not fold.evaluate("(d) => d.open"))
            check("설정 묶음 제목", "전체 봇 세부 수치 설정" in (fold.locator('summary').first.text_content() or ""))
        shoot(page, "66e-auto-mobile-390-config-folded.png")
        fold.locator('summary').first.click()
        page.wait_for_timeout(500)
        cfg_ids = page.evaluate(
            "Array.from(document.querySelectorAll('#configList .cfg-bot')).map((d) => d.dataset.id)")
        if not shots_only:
            check("설정 묶음 펼치면 6개 봇", cfg_ids == ["kis-swing", "kis-us", "toss",
                                                        "bithumb-ai", "bithumb-swing", "upbit-swing"],
                  json.dumps(cfg_ids))
            check("설정 묶음 가로 스크롤 없음(390)", no_h_overflow(page))
        # 한투 국내 — 24개 항목 펼쳐서 값·범위·단위 확인
        cfg_kr = page.locator('#configList .cfg-bot[data-id="kis-swing"]')
        cfg_kr.locator('summary').click()
        page.wait_for_timeout(400)
        if not shots_only:
            check("한투 국내 항목 29개", cfg_kr.locator('.cfg-input-el').count() == 29,
                  str(cfg_kr.locator('.cfg-input-el').count()))
            check("손절 입력값 -4.5",
                  cfg_kr.locator('#cfg-kis-swing-SHORT_STOP_LOSS_PCT').input_value() == "-4.5",
                  cfg_kr.locator('#cfg-kis-swing-SHORT_STOP_LOSS_PCT').input_value())
            check("중기 손절 -7",
                  cfg_kr.locator('#cfg-kis-swing-MID_STOP_LOSS_PCT').input_value() == "-7")
            check("종목당 최대 금액 250000",
                  cfg_kr.locator('#cfg-kis-swing-MAX_POSITION_KRW').input_value() == "250000")
            check("최소 종합점수 45",
                  cfg_kr.locator('#cfg-kis-swing-MIN_COMPOSITE_SCORE').input_value() == "45")
            check("단위 표시(원·%·점)",
                  cfg_kr.locator('.cfg-unit').all_text_contents().count("원") > 0
                  and "%" in cfg_kr.locator('.cfg-unit').all_text_contents()
                  and "점" in cfg_kr.locator('.cfg-unit').all_text_contents())
            kr_ranges = cfg_kr.locator('.cfg-range').all_text_contents()
            check("안전 범위 안내", any("-15% ~ -1%" in r for r in kr_ranges), json.dumps(kr_ranges[:3], ensure_ascii=False))
            check("항목 이름이 한글", cfg_kr.locator('.cfg-name').first.text_content() == "매수 지정가 할인",
                  cfg_kr.locator('.cfg-name').first.text_content())
            check("항목 설명(안내 문구) 있음", cfg_kr.locator('.cfg-note').count() > 5,
                  str(cfg_kr.locator('.cfg-note').count()))
            # 개장 유예 · 분할/ATR 트레일링 (2026-12-11 신규)
            check("한투 국내 개장 유예 30분",
                  cfg_kr.locator('#cfg-kis-swing-OPEN_GRACE_MINUTES').input_value() == "30",
                  cfg_kr.locator('#cfg-kis-swing-OPEN_GRACE_MINUTES').input_value())
            check("한투 국내 분할 트레일링 스위치 켜짐",
                  cfg_kr.locator('#cfg-kis-swing-SPLIT_TRAILING_ENABLED').is_checked())
            check("한투 국내 2차 ATR 폭 2.5 / 4",
                  cfg_kr.locator('#cfg-kis-swing-ATR_DROP_MIN_PCT').input_value() == "2.5"
                  and cfg_kr.locator('#cfg-kis-swing-ATR_DROP_MAX_PCT').input_value() == "4",
                  f"{cfg_kr.locator('#cfg-kis-swing-ATR_DROP_MIN_PCT').input_value()}"
                  f"/{cfg_kr.locator('#cfg-kis-swing-ATR_DROP_MAX_PCT').input_value()}")
            check("한투 국내 ATR 기간 14일",
                  cfg_kr.locator('#cfg-kis-swing-ATR_PERIOD').input_value() == "14")
            grace_title = page.evaluate(
                "() => { const el = document.getElementById('cfg-kis-swing-OPEN_GRACE_MINUTES');"
                " return el && el.closest('.cfg-group') ? el.closest('.cfg-group').querySelector('h4').textContent : ''; }")
            check("개장 유예 묶음 이름", grace_title == "개장 유예 · 분할 트레일링", grace_title)
            grace_range = page.evaluate(
                "() => { const el = document.getElementById('cfg-kis-swing-OPEN_GRACE_MINUTES');"
                " return el && el.closest('.cfg-field') ? el.closest('.cfg-field').querySelector('.cfg-range').textContent : ''; }")
            check("개장 유예 범위 0 ~ 60분", "0 ~ 60분" in (grace_range or ""), grace_range)
            check("설정 펼침 가로 스크롤 없음(390)", no_h_overflow(page))
        cfg_kr.locator('#cfg-kis-swing-OPEN_GRACE_MINUTES').scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shoot(page, "66f2-auto-mobile-390-config-grace.png")
        cfg_kr.scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shoot(page, "66f-auto-mobile-390-config-kis.png")
        # 저장 → POST 본문
        CONFIGS_SAVES.clear()
        cfg_kr.locator('#cfg-kis-swing-SHORT_STOP_LOSS_PCT').fill('-6')
        cfg_kr.locator('.cfg-save').click()
        page.wait_for_timeout(1000)
        saved = [s for s in CONFIGS_SAVES if s.get("bot") == "kis-swing"]
        if not shots_only:
            check("저장 → POST 본문에 29개 값", bool(saved) and len(saved[-1].get("values", {})) == 29,
                  json.dumps(list(saved[-1].get("values", {}).items())[:2], ensure_ascii=False) if saved else "없음")
            check("저장 본문 손절 -6", bool(saved) and saved[-1]["values"].get("SHORT_STOP_LOSS_PCT") == -6)
            check("저장 본문 종목당 금액 250000",
                  bool(saved) and saved[-1]["values"].get("MAX_POSITION_KRW") == 250000)
            after_val = page.locator('#cfg-kis-swing-SHORT_STOP_LOSS_PCT').input_value()
            check("저장 뒤 입력값 -6 로 갱신", after_val == "-6", after_val)
        # 범위 밖은 저장 전에 막는다
        CONFIGS_SAVES.clear()
        cfg_kr2 = page.locator('#configList .cfg-bot[data-id="kis-swing"]')
        cfg_kr2.locator('#cfg-kis-swing-MAX_POSITIONS').fill('99')
        cfg_kr2.locator('.cfg-save').click()
        page.wait_for_timeout(400)
        if not shots_only:
            check("범위 밖 값은 저장하지 않음", not CONFIGS_SAVES)
            cfg_kr2.locator('#cfg-kis-swing-MAX_POSITIONS').fill('4')

        # ── 안드로이드 회귀: 숫자 키패드에 − 키가 없어도 손절 칸을 고칠 수 있다 ──
        # (2026-12-10 제보 — − 입력 불가 + 양수로 넣으면 '범위를 벗어났습니다'로 저장 막힘)
        stop_in = cfg_kr2.locator('#cfg-kis-swing-SHORT_STOP_LOSS_PCT')
        if not shots_only:
            neg_count = cfg_kr2.locator('.cfg-sign').count()
            check("음수 범위 칸에 ± 버튼", neg_count == 3, str(neg_count))
            check("손절 칸 ± 버튼이 입력칸 안",
                  cfg_kr2.locator('.cfg-input .cfg-sign').count() == 3,
                  str(cfg_kr2.locator('.cfg-input .cfg-sign').count()))
            check("양수 전용 칸에는 ± 버튼 없음",
                  cfg_kr2.locator('#cfg-kis-swing-MAX_POSITIONS').locator('xpath=..')
                  .locator('.cfg-sign').count() == 0)
            check("손절 입력칸은 −·. 받는 숫자 키패드(text/decimal)",
                  (stop_in.get_attribute("type") or "") == "text"
                  and (stop_in.get_attribute("inputmode") or "") == "decimal",
                  f"{stop_in.get_attribute('type')}/{stop_in.get_attribute('inputmode')}")
            check("양수 전용 칸은 number 유지",
                  (cfg_kr2.locator('#cfg-kis-swing-MAX_POSITIONS').get_attribute("type") or "") == "number")

        # 1) 포커스 아웃 때 부호 정규화 — 손절 칸에 8 → -8
        stop_in.fill('8')
        cfg_kr2.locator('.cfg-name').first.click()
        page.wait_for_timeout(250)
        if not shots_only:
            blurred = stop_in.input_value()
            check("손절 칸 양수 8 → 포커스 아웃 시 -8", blurred == "-8", blurred)
        # 2) 저장할 때 부호 정규화 + 정상 저장 (실제 서버도 4.5 → -4.5 로 받는다)
        CONFIGS_SAVES.clear()
        stop_in.fill('8')
        cfg_kr2.locator('.cfg-save').click()
        page.wait_for_timeout(1000)
        saved_neg = [s for s in CONFIGS_SAVES if s.get("bot") == "kis-swing"]
        if not shots_only:
            check("양수 8 저장 시 손절 -8 로 저장",
                  bool(saved_neg) and saved_neg[-1]["values"].get("SHORT_STOP_LOSS_PCT") == -8,
                  json.dumps(saved_neg[-1]["values"].get("SHORT_STOP_LOSS_PCT") if saved_neg else None))
            check("저장 뒤 입력값 -8 로 갱신", stop_in.input_value() == "-8", stop_in.input_value())
        # 3) 소수점도 그대로 — 4.5 → -4.5
        CONFIGS_SAVES.clear()
        stop_in.fill('4.5')
        cfg_kr2.locator('.cfg-save').click()
        page.wait_for_timeout(1000)
        saved_frac = [s for s in CONFIGS_SAVES if s.get("bot") == "kis-swing"]
        if not shots_only:
            check("양수 4.5 저장 시 손절 -4.5 로 저장",
                  bool(saved_frac) and saved_frac[-1]["values"].get("SHORT_STOP_LOSS_PCT") == -4.5,
                  json.dumps(saved_frac[-1]["values"].get("SHORT_STOP_LOSS_PCT") if saved_frac else None))
        # 4) 0 은 0 그대로 (매수 지정가 할인 0 = 현재가 매수)
        off_in = cfg_kr2.locator('#cfg-kis-swing-BUY_ORDER_OFFSET_PCT')
        off_in.fill('0')
        cfg_kr2.locator('.cfg-name').first.click()
        page.wait_for_timeout(250)
        if not shots_only:
            check("0 은 부호 그대로 0", off_in.input_value() == "0", off_in.input_value())
        off_in.fill('-2')
        page.wait_for_timeout(150)
        # 5) ± 버튼 — 부호를 바꾼다 (음수·양수가 섞인 칸: 한투 미국 매수 지정가 오프셋 -3% ~ 1%)
        cfg_us = page.locator('#configList .cfg-bot[data-id="kis-us"]')
        cfg_us.locator('summary').click()
        page.wait_for_timeout(400)
        us_off = cfg_us.locator('#cfg-kis-us-US_BUY_ORDER_OFFSET_PCT')
        us_off.fill('0.5')
        cfg_us.locator('.cfg-name').first.click()
        page.wait_for_timeout(200)
        if not shots_only:
            check("섞인 범위 칸은 양수 그대로(0.5)", us_off.input_value() == "0.5", us_off.input_value())
        us_off.locator('xpath=..').locator('.cfg-sign').click()
        page.wait_for_timeout(250)
        if not shots_only:
            check("± 버튼으로 부호 바꾸기(0.5 → -0.5)", us_off.input_value() == "-0.5", us_off.input_value())
            check("± 뒤에도 가로 스크롤 없음(390)", no_h_overflow(page))
        us_off.fill('-2')
        cfg_us.locator('summary').click()
        page.wait_for_timeout(200)
        # 6) 범위 밖 양수는 여전히 막는다(손절 20 → -20 은 범위 밖)
        CONFIGS_SAVES.clear()
        stop_in.fill('20')
        cfg_kr2.locator('.cfg-save').click()
        page.wait_for_timeout(400)
        if not shots_only:
            check("범위 밖 양수는 정규화 후에도 막힘", not CONFIGS_SAVES)
        stop_in.fill('-4.5')
        page.wait_for_timeout(150)
        # 다른 봇도 펼쳐 확인 (토스·빗썸 AI)
        cfg_toss = page.locator('#configList .cfg-bot[data-id="toss"]')
        cfg_toss.locator('summary').click()
        cfg_ai = page.locator('#configList .cfg-bot[data-id="bithumb-ai"]')
        cfg_ai.locator('summary').click()
        page.wait_for_timeout(400)
        if not shots_only:
            check("토스 항목 18개", cfg_toss.locator('.cfg-input-el').count() == 18,
                  str(cfg_toss.locator('.cfg-input-el').count()))
            # 코인 스윙 '매수 주문' — 지정가 할인·미체결 취소 (2026-12-11)
            cfg_coin = page.locator('#configList .cfg-bot[data-id="bithumb-swing"]')
            cfg_coin.locator('summary').click()
            page.wait_for_timeout(400)
            coin_offset = cfg_coin.locator('#cfg-bithumb-swing-SWING_BUY_ORDER_OFFSET_PCT')
            coin_timeout = cfg_coin.locator('#cfg-bithumb-swing-SWING_BUY_LIMIT_TIMEOUT_SEC')
            check("코인 매수 지정가 -2", coin_offset.count() == 1 and coin_offset.input_value() == "-2",
                  coin_offset.input_value() if coin_offset.count() else "없음")
            check("코인 미체결 취소 300초",
                  coin_timeout.count() == 1 and coin_timeout.input_value() == "300",
                  coin_timeout.input_value() if coin_timeout.count() else "없음")
            check("코인 매수 주문 묶음 이름", page.evaluate(
                "() => { const el = document.getElementById('cfg-bithumb-swing-SWING_BUY_ORDER_OFFSET_PCT');"
                " return el && el.closest('.cfg-group') ? el.closest('.cfg-group').querySelector('h4').textContent : ''; }") == "매수 주문")
            check("코인 매수 지정가 범위 -10% ~ 0%", page.evaluate(
                "() => { const el = document.getElementById('cfg-bithumb-swing-SWING_BUY_ORDER_OFFSET_PCT');"
                " return el && el.closest('.cfg-field') ? el.closest('.cfg-field').querySelector('.cfg-range').textContent : ''; }").endswith("-10% ~ 0%"))
            cfg_coin.locator('#cfg-bithumb-swing-SWING_BUY_ORDER_OFFSET_PCT').scroll_into_view_if_needed()
            page.wait_for_timeout(200)
            shoot(page, "66j-auto-mobile-390-config-coin-buy.png")
            cfg_coin.locator('summary').click()
            page.wait_for_timeout(200)
            check("토스 비상 손절 -15",
                  cfg_toss.locator('#cfg-toss-TOSS_EMERGENCY_STOP_PCT').input_value() == "-15")
            check("토스 직접 매수 손절 -8",
                  cfg_toss.locator('#cfg-toss-TOSS_MANUAL_STOP_PCT').input_value() == "-8")
            check("토스 본전 무장 2",
                  cfg_toss.locator('#cfg-toss-TOSS_MANUAL_BREAKEVEN_ARM_PCT').input_value() == "2")
            check("토스 본전 보호선 0.6",
                  cfg_toss.locator('#cfg-toss-TOSS_MANUAL_BREAKEVEN_FLOOR_PCT').input_value() == "0.6")
            check("토스 트레일링 시작 3",
                  cfg_toss.locator('#cfg-toss-TOSS_MANUAL_TRAILING_START_PCT').input_value() == "3")
            check("토스 트레일링 하락폭 1.5",
                  cfg_toss.locator('#cfg-toss-TOSS_MANUAL_TRAILING_DROP_PCT').input_value() == "1.5")
            # 저점 반등 자동매수 — 지정가 오프셋·미체결 취소 (2026-12-11)
            offset_in = cfg_toss.locator('#cfg-toss-TOSS_DIP_BUY_LIMIT_OFFSET_PCT')
            timeout_in = cfg_toss.locator('#cfg-toss-TOSS_DIP_BUY_LIMIT_TIMEOUT_SEC')
            check("토스 저점 지정가 오프셋 -1",
                  offset_in.count() == 1 and offset_in.input_value() == "-1",
                  offset_in.input_value() if offset_in.count() else "없음")
            check("토스 저점 미체결 취소 300초",
                  timeout_in.count() == 1 and timeout_in.input_value() == "300",
                  timeout_in.input_value() if timeout_in.count() else "없음")
            check("토스 저점 지정가 범위 -5% ~ 0.5%", page.evaluate(
                "() => { const el = document.getElementById('cfg-toss-TOSS_DIP_BUY_LIMIT_OFFSET_PCT');"
                " return el && el.closest('.cfg-field') ? el.closest('.cfg-field').querySelector('.cfg-range').textContent : ''; }").endswith("-5% ~ 0.5%"))
            # 양자주 자동 재매수 — 켜기/끄기 스위치 + 1회 비율 (2026-12-10 밤)
            sw = cfg_toss.locator('#cfg-toss-TOSS_REBOUND_ENABLED')
            ratio_in = cfg_toss.locator('#cfg-toss-TOSS_REENTRY_STAGE_RATIO')
            check("토스 자동 재매수 스위치 있음", sw.count() == 1)
            check("토스 자동 재매수 기본 꺼짐", sw.count() == 1 and not sw.is_checked())
            check("토스 스위치 role=switch", sw.get_attribute('role') == 'switch')
            check("토스 재매수 비율 50", ratio_in.input_value() == "50", ratio_in.input_value())
            ratio_range = page.evaluate(
                "() => { const el = document.getElementById('cfg-toss-TOSS_REENTRY_STAGE_RATIO');"
                " return el && el.closest('.cfg-field') ? el.closest('.cfg-field').querySelector('.cfg-range').textContent : ''; }")
            check("토스 재매수 범위 5% ~ 50%", "5% ~ 50%" in (ratio_range or ""), ratio_range)
            rebound_title = page.evaluate(
                "() => { const el = document.getElementById('cfg-toss-TOSS_REBOUND_ENABLED');"
                " return el && el.closest('.cfg-group') ? el.closest('.cfg-group').querySelector('h4').textContent : ''; }")
            check("토스 재매수 묶음 이름", rebound_title == "양자주 자동 재매수", rebound_title)
            check("빗썸 AI 1건 매수 5500",
                  cfg_ai.locator('#cfg-bithumb-ai-AI_TRADE_AMOUNT_KRW').input_value() == "5500")
            check("빗썸 AI 손절 -2",
                  cfg_ai.locator('#cfg-bithumb-ai-AI_STOP_LOSS_PCT').input_value() == "-2")
            check("설정 펼침 가로 스크롤 없음(390) 2", no_h_overflow(page))
        # 스위치를 켜고 저장하면 참(true)이 그대로 POST 본문에 실린다
        sw_text = page.evaluate(
            "() => { const el = document.getElementById('cfg-toss-TOSS_REBOUND_ENABLED');"
            " return el && el.parentElement ? el.parentElement.textContent.trim() : ''; }")
        if not shots_only:
            check("스위치 끄면 '꺼짐' 표시", sw_text == "꺼짐", sw_text)
        cfg_toss.scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shoot(page, "66i-auto-mobile-390-config-toss-rebound.png")
        CONFIGS_SAVES.clear()
        sw_save = cfg_toss.locator('#cfg-toss-TOSS_REBOUND_ENABLED')
        sw_save.click()
        page.wait_for_timeout(250)
        sw_text_on = page.evaluate(
            "() => { const el = document.getElementById('cfg-toss-TOSS_REBOUND_ENABLED');"
            " return el && el.parentElement ? el.parentElement.textContent.trim() : ''; }")
        if not shots_only:
            check("스위치 켜면 켜짐 표시", sw_save.is_checked() and sw_text_on == "켜짐", sw_text_on)
            check("스위치 켜도 가로 스크롤 없음(390)", no_h_overflow(page))
        cfg_toss.locator('.cfg-save').click()
        page.wait_for_timeout(900)
        saved_sw = [s for s in CONFIGS_SAVES if s.get("bot") == "toss"]
        if not shots_only:
            check("스위치 저장 → POST 에 true",
                  bool(saved_sw) and saved_sw[-1]["values"].get("TOSS_REBOUND_ENABLED") is True,
                  json.dumps(saved_sw[-1]["values"].get("TOSS_REBOUND_ENABLED") if saved_sw else None))
            check("스위치 저장 → 재매수 비율 50",
                  bool(saved_sw) and saved_sw[-1]["values"].get("TOSS_REENTRY_STAGE_RATIO") == 50)
            check("저장 뒤에도 스위치 켜짐", sw_save.is_checked())
        # 다시 끄고 저장 (다음 검사에 영향 없게)
        CONFIGS_SAVES.clear()
        sw2 = cfg_toss.locator('#cfg-toss-TOSS_REBOUND_ENABLED')
        sw2.click()
        page.wait_for_timeout(200)
        if sw2.is_checked():
            # 10초 주기 갱신이 사이에 다시 그려 스위치가 되돌아간 경우 한 번 더 끈다
            sw2.click()
            page.wait_for_timeout(200)
        cfg_toss.locator('.cfg-save').click()
        page.wait_for_timeout(900)
        saved_off = [s for s in CONFIGS_SAVES if s.get("bot") == "toss"]
        if not shots_only:
            check("스위치 끄고 저장 → POST 에 false",
                  bool(saved_off) and saved_off[-1]["values"].get("TOSS_REBOUND_ENABLED") is False,
                  json.dumps(saved_off[-1]["values"].get("TOSS_REBOUND_ENABLED") if saved_off else None))
        cfg_ai.scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shoot(page, "66g-auto-mobile-390-config-ai.png")
        # 360px
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(300)
        if not shots_only:
            check("설정 가로 스크롤 없음(360)", no_h_overflow(page))
        shoot(page, "66h-auto-mobile-360-config.png")
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        # 접어서 원래 화면으로
        cfg_ai.locator('summary').click()
        cfg_toss.locator('summary').click()
        cfg_kr2.locator('summary').click()
        page.wait_for_timeout(200)
        fold.locator('summary').first.click()
        page.wait_for_timeout(300)

        # ── 한투 종목 탭 — 1차(절반)/2차(ATR) 분할 상태 (2026-12-11) ──
        page.locator("#tabKis").click()
        page.wait_for_selector(".kis-card", timeout=8000)
        page.wait_for_timeout(500)
        stage_tags = page.evaluate(
            "Array.from(document.querySelectorAll('.kis-card .kis-tag.is-stage'))"
            ".map((t) => t.textContent.trim())")
        if not shots_only:
            check("한투 종목 카드 2개", page.locator(".kis-card").count() == 2,
                  str(page.locator(".kis-card").count()))
            check("2차 ATR 기준 태그 1개",
                  len(stage_tags) == 1 and "1차(절반) 완료" in stage_tags[0]
                  and "2차 고점 -3.12%" in stage_tags[0],
                  json.dumps(stage_tags, ensure_ascii=False))
            check("2차 기준가(₩51,405) 함께 표시",
                  bool(stage_tags) and "51,405" in stage_tags[0],
                  stage_tags[0] if stage_tags else "")
            check("한투 탭 가로 스크롤 없음(390)", no_h_overflow(page))
        shoot(page, "64b-auto-mobile-390-kis-stage.png")
        # 규칙 수정을 펼치면 개장 유예·분할 트레일링 안내가 보인다
        kis_cards = page.locator(".kis-card")
        us_card = kis_cards.nth(1)          # 1차 전(절반 익절 전) 미국 종목
        us_card.locator(".kis-edit").click()
        page.wait_for_timeout(300)
        lead_text = " ".join(kis_cards.nth(1).locator(".kis-lead").all_text_contents())
        if not shots_only:
            check("한투 카드 규칙 안내에 개장 30분 유예", "개장 30분 유예" in lead_text, lead_text[:120])
            check("1차 전이면 절반 익절 안내", "1차 절반만" in lead_text, lead_text[:160])
            kis_note = page.evaluate(
                "Array.from(document.querySelectorAll('.kis-card .kis-card-note')).map((p) => p.textContent)")
            check("한투 카드마다 한 줄 설명(손절 %·보유 기간·2차 ATR)",
                  len(kis_note) == 2 and all("2차 ATR 트레일링" in t and "보유" in t for t in kis_note),
                  json.dumps(kis_note, ensure_ascii=False)[:180])
            check("규칙 펼쳐도 가로 스크롤 없음(390)", no_h_overflow(page))
        shoot(page, "64c-auto-mobile-390-kis-stage-open.png")
        kis_cards.nth(1).locator(".kis-edit").click()
        page.wait_for_timeout(200)
        page.locator("#tabBots").click()
        page.wait_for_timeout(200)

        # ── 꺼진 봇 접힘/펼침 ────────────────────────────────────
        stopped = page.locator("#stoppedWrap")
        if not shots_only:
            check("꺼진 봇 묶음 접힘", stopped.count() == 1 and not stopped.evaluate("(d) => d.open"))
            shown_stopped = page.locator("#stoppedGrid .bot-card:visible").count()
            check("접힌 상태에서 꺼진 봇 카드 숨김", shown_stopped == 0, str(shown_stopped))
        stopped.locator("summary").click()
        page.wait_for_timeout(250)
        if not shots_only:
            shown_stopped = page.locator("#stoppedGrid .bot-card:visible").count()
            check("펼치면 꺼진 봇 카드 4개", shown_stopped == len(STOPPED), str(shown_stopped))
            stopped_ids = rendered_ids(page, "#stoppedGrid")
            check("꺼진 봇 순서: 한투(스캘핑) → 빗썸·업비트 → 자녀계좌",
                  stopped_ids == expected_order(STOPPED), json.dumps(stopped_ids))
            check("펼친 뒤 가로 스크롤 없음", no_h_overflow(page))
        page.locator("#stoppedWrap").scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shoot(page, "67-auto-mobile-390-stopped-open.png")

        # ── 꺼진 봇 켜기: 확인 대화상자 → 취소하면 그대로 ──────────
        stopped_card = page.locator("#stoppedGrid .bot-card").first
        stopped_card.locator(".switch").click()
        page.wait_for_timeout(400)
        dialog_open = page.evaluate("document.getElementById('confirmDialog').open")
        if not shots_only:
            check("꺼진 봇 스위치 → 켜기 확인 대화상자", dialog_open)
            check("스위치 클릭이 규칙 펼침을 건드리지 않음", page.evaluate(
                "!document.querySelector('#stoppedGrid .bot-card').classList.contains('is-open')"))
        page.locator("#confirmDialog button[value=cancel]").click()
        page.wait_for_timeout(300)
        if not shots_only:
            check("취소하면 꺼진 봇 그대로",
                  page.locator("#stoppedGrid .bot-card").count() == len(STOPPED))
        ctx.close()

        # ── 데스크톱 회귀 ───────────────────────────────────────
        dctx = browser.new_context(viewport={"width": 1280, "height": 900})
        dpage = dctx.new_page()
        dpage.on("pageerror", lambda e: errors.append(f"pageerror(desktop): {e}"))
        stub_routes(dpage)
        dpage.goto(base, wait_until="domcontentloaded")
        dpage.wait_for_selector(".bot-card", timeout=8000)
        dpage.wait_for_timeout(400)
        if not shots_only:
            check("데스크톱 가로 스크롤 없음", no_h_overflow(dpage))
            check("데스크톱 봇 카드 8개", dpage.locator(".bot-card").count() == 8)
        shoot(dpage, "68-auto-desktop-1280.png")
        dctx.close()
    finally:
        browser.close()
        httpd.shutdown()

    if not shots_only:
        check("콘솔 오류 없음", len(errors) == 0, "; ".join(errors[:3]))
        passed = sum(1 for _, ok, _ in checks if ok)
        print(f"\n결과: {passed}/{len(checks)} 통과")
        failed = [c for c in checks if not c[1]]
        if failed:
            print("실패 항목:")
            for name, _, detail in failed:
                print(f"  - {name} ({detail})")
            return 1
    return 0


def main() -> int:
    shots_only = "--shots-only" in sys.argv
    with sync_playwright() as p:
        return run(p, shots_only)


if __name__ == "__main__":
    sys.exit(main())
