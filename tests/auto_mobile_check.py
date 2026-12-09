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
ORDER = load_fixture("order-config")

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


def order_stub_response(body: dict, current: dict) -> dict:
    """POST /api/kis-order-config 대역 — 서버처럼 값만 바꿔 최신 상태를 돌려준다."""
    bot_id = body.get("bot")
    bot = next((b for b in current["bots"] if b["id"] == bot_id), None)
    if bot is None:
        return {"ok": False, "code": "unknown_bot", "message": "없는 봇입니다."}
    if "offset_pct" in body:
        pct = float(body["offset_pct"])
        bot["offset_pct"] = pct
        bot["offset_text"] = (f"{pct:.2f}").rstrip("0").rstrip(".") or "0"
        bot["offset_label"] = "현재가" if abs(pct) < 1e-9 else f"{pct:+.1f}%".replace("+-", "-")
    if "timeout_sec" in body:
        bot["timeout_sec"] = int(body["timeout_sec"])
        bot["timeout_min"] = bot["timeout_sec"] / 60
        bot["timeout_text"] = f"{bot['timeout_sec'] // 60}분"
    if "limit_enabled" in body:
        bot["limit_enabled"] = bool(body["limit_enabled"])
        bot["mode"] = "limit" if bot["limit_enabled"] else "market"
    pct = float(bot["offset_pct"])
    if bot["mode"] == "market":
        bot["summary"] = "매수 시장가 · 지정가 없음"
    elif abs(pct) < 1e-9:
        bot["summary"] = f"현재가 지정가 · {bot['timeout_text']} 미체결 취소"
    else:
        bot["summary"] = f"현재가 {bot['offset_label']} 지정가 · {bot['timeout_text']} 미체결 취소"
    return {"ok": True, "bot": bot, "applied": "next_start",
            "message": "저장했습니다. 봇은 지금 꺼져 있어 다음 기동(장 시작 타이머) 때 반영됩니다."}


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

    def order_handler(route):
        request = route.request
        payload = json.loads(request.post_data) if request.post_data else {}
        data = order_stub_response(payload, ORDER) if request.method == "POST" else ORDER
        ORDER_SAVES.append(payload)
        route.fulfill(status=200, content_type="application/json", headers=CORS,
                      body=json.dumps(data, ensure_ascii=False))

    page.route("**/api/kis-order-config", order_handler)


ACTIVE = [b for b in BOTS["bots"] if b["enabled"]]
STOPPED = [b for b in BOTS["bots"] if not b["enabled"]]
TOSS_SYMBOLS = [p["name"] for p in TOSS["positions"]]
ORDER_SAVES: list[dict] = []      # /api/kis-order-config POST 로 실제 보낸 본문(테스트 확인용)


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
        if not shots_only:
            check("토스 탭 가로 스크롤 없음(390)", no_h_overflow(page))
            # 2026-12-09 글자 크기 확대(이름 17px·예정가 14.5px·등락률 아랫줄)로 카드가 조금 높아져
            # 5번째 종목은 살짝 스크롤해야 보인다. 4종목 이상을 첫 화면 기준으로 둔다.
            check("토스 종목 4종목 이상 첫 화면에", toss_names_in_first >= len(TOSS_SYMBOLS) - 1,
                  f"{toss_names_in_first}/{len(TOSS_SYMBOLS)}")
            check("토스 카드 표는 기본 접힘", open_tables == 0, str(open_tables))
            check("토스 1·2·3차 예정가 15칸 노출", strip_cells == 3 * len(TOSS_SYMBOLS), str(strip_cells))
        shoot(page, "62-auto-mobile-390-toss-top.png")
        shoot(page, "63-auto-mobile-390-toss-full.png", full=True)
        toss_h = page.evaluate("document.documentElement.scrollHeight")
        print(f"  · 토스 페이지 높이 {toss_h}px")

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

        # ── 매수 지정가 설정 (한투 국내·미국 스윙) ──────────────────
        kr = page.locator('#botGrid .bot-card[data-id="kis-swing"]')
        us = page.locator('#botGrid .bot-card[data-id="kis-us"]')
        kr_line = kr.locator('.order-line-value')
        us_line = us.locator('.order-line-value')
        if not shots_only:
            check("국내 스윙 카드에 매수 지정가 한 줄",
                  kr_line.count() == 1 and "지정가" in (kr_line.first.text_content() or ""),
                  kr_line.first.text_content() if kr_line.count() else "없음")
            check("미국 스윙 카드에 매수 지정가 한 줄",
                  us_line.count() == 1 and "지정가" in (us_line.first.text_content() or ""),
                  us_line.first.text_content() if us_line.count() else "없음")
            check("다른 봇 카드에는 지정가 줄 없음",
                  page.locator('#botGrid .bot-card[data-id="toss"] .order-line').count() == 0)
        kr.locator('.bot-more').click()
        page.wait_for_timeout(300)
        pct_value = kr.locator('.order-pct').input_value()
        time_value = kr.locator('.order-time').input_value()
        kr_seg = kr.locator('.order-seg-btn').count()
        if not shots_only:
            check("국내 카드 지정가 입력값 -0.2", pct_value == "-0.2", pct_value)
            check("국내 카드 미체결 취소 10분", time_value == "10", time_value)
            check("국내 카드에 지정가/시장가 전환 2개", kr_seg == 2, str(kr_seg))
            check("국내 카드 '매수 지정가 설정' 제목",
                  kr.locator('.order-head h3').count() == 1)
        us.locator('.bot-more').click()
        page.wait_for_timeout(300)
        if not shots_only:
            check("미국 카드에는 지정가/시장가 전환 없음", us.locator('.order-seg-btn').count() == 0)
            check("미국 카드 지정가 입력값 -0.2", us.locator('.order-pct').input_value() == "-0.2")
        # 프리셋 → 저장 → 서버에 보낸 본문·화면 갱신
        kr.locator('.order-preset[data-pct="-0.3"]').click()
        if not shots_only:
            check("프리셋 -0.3 클릭 → 입력값 -0.3", kr.locator('.order-pct').input_value() == "-0.3")
        ORDER_SAVES.clear()
        kr.locator('.order-save').click()
        page.wait_for_timeout(900)
        saves = [s for s in ORDER_SAVES if s.get("bot") == "kis-swing"]
        if not shots_only:
            check("저장 → POST 본문(봇·지정가·초)",
                  bool(saves) and saves[-1].get("offset_pct") == -0.3
                  and saves[-1].get("timeout_sec") == 600
                  and saves[-1].get("limit_enabled") is True,
                  json.dumps(saves[-1:], ensure_ascii=False))
            after = page.locator('#botGrid .bot-card[data-id="kis-swing"] .order-line-value')
            check("저장 뒤 카드 한 줄이 -0.3%% 로 갱신",
                  after.count() == 1 and "-0.3%" in (after.first.text_content() or ""),
                  after.first.text_content() if after.count() else "없음")
            check("지정가 설정 펼침 · 가로 스크롤 없음(390)", no_h_overflow(page))
        shoot(page, "66c-auto-mobile-390-order-config.png")
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(250)
        if not shots_only:
            check("지정가 설정 가로 스크롤 없음(360)", no_h_overflow(page))
        shoot(page, "66d-auto-mobile-360-order-config.png")
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        page.locator('.bot-card[data-id="kis-swing"] .bot-more').first.click()
        page.locator('.bot-card[data-id="kis-us"] .bot-more').first.click()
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
