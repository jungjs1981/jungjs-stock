#!/usr/bin/env python3
"""
라이브 /auto 390px 확인 — ⚛️ 양자주 저점 매수 '숫자 넣고 스위치만' 동작 (2026-12-11)

라이브 페이지(https://jungjs-stock.web.app/auto)를 390px 로 열되, 구글 로그인과
제어 API 만 테스트 대역으로 바꿔 **배포된 auto.js / auto.css 그대로**를 확인한다.
POST 도 브라우저 안에서 가로채므로 실제 서버 설정은 바뀌지 않는다.

  · Firebase 모듈 → jungjs1981@gmail.com 로그인 대역
  · /api/* → tests/fixtures 목업 (auto-*.json 이 있으면 그것, 없으면 .sample)

실행:
    python3 scripts/live_auto_dip_switch_shot.py
결과: screenshots/181-live-auto-390-dip-*.png
"""
from __future__ import annotations

import json
import os
import sys

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    print("playwright가 필요합니다: pip install playwright && python -m playwright install chromium")
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
SHOTS = os.path.join(ROOT, "screenshots")
LIVE = "https://jungjs-stock.web.app/auto"

for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu",
                "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(HERE, _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")


def load_fixture(name: str) -> dict:
    real = os.path.join(FIXTURES, f"auto-{name}.json")
    path = real if os.path.exists(real) else os.path.join(FIXTURES, f"auto-{name}.sample.json")
    print(f"  · 목업: {os.path.basename(path)}")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


BOTS = load_fixture("bots")
TOSS = load_fixture("toss")
CONFIGS = load_fixture("bot-configs")
KIS = load_fixture("kis-stage")
DIP = load_fixture("dip-buy")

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
  Promise.resolve().then(() => cb(USER));
  return () => {};
}
export function signInWithPopup() { return Promise.resolve({ user: USER }); }
export function signOut() { return Promise.resolve(); }
export function setPersistence() { return Promise.resolve(); }
export const browserLocalPersistence = 'local';
"""
CORS = {"Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Authorization, Content-Type",
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS"}

checks: list[tuple[str, bool, str]] = []
SAVES: list[dict] = []          # 브라우저 안에서 가로챈 dip-buy POST (서버로 나가지 않는다)


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail and not ok else ""))


def stub(page) -> None:
    page.route("**/firebasejs/**/firebase-app.js", lambda r: r.fulfill(
        status=200, content_type="text/javascript", body=FIREBASE_APP_STUB))
    page.route("**/firebasejs/**/firebase-auth.js", lambda r: r.fulfill(
        status=200, content_type="text/javascript", body=FIREBASE_AUTH_STUB))
    page.route("**/api/bots", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS,
        body=json.dumps(BOTS, ensure_ascii=False)))
    page.route("**/api/toss/positions", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS,
        body=json.dumps(TOSS, ensure_ascii=False)))
    page.route("**/api/kis-holdings", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS,
        body=json.dumps(KIS, ensure_ascii=False)))
    page.route("**/api/bot-configs**", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS,
        body=json.dumps(CONFIGS if r.request.method == "GET" else {"ok": True}, ensure_ascii=False)))

    def dip_handler(route):
        req = route.request
        if req.method == "POST":
            payload = json.loads(req.post_data) if req.post_data else {}
            SAVES.append({"url": req.url, "body": payload})
            symbol = req.url.rstrip("/").rsplit("/", 1)[-1]
            item = next((i for i in DIP["items"] if i["symbol"] == symbol), {})
            if payload.get("target_price") and payload.get("budget"):
                item.update({"enabled": True, "in_targets": True, "paused": False, "active": True,
                             "target_price": float(payload["target_price"]),
                             "budget": float(payload["budget"]),
                             "target_text": str(payload["target_price"]),
                             "budget_text": str(int(payload["budget"])),
                             "state": "waiting", "state_label": "대기 중"})
            route.fulfill(status=200, content_type="application/json", headers=CORS,
                          body=json.dumps({"ok": True, "symbol": symbol, "item": item,
                                           "changed": payload, "notes": [],
                                           "message": "저장했습니다."}, ensure_ascii=False))
            return
        route.fulfill(status=200, content_type="application/json", headers=CORS,
                      body=json.dumps(DIP, ensure_ascii=False))

    page.route("**/api/toss/dip-buy**", dip_handler)


def confirm_if_open(page, timeout_ms: int = 2500) -> bool:
    waited = 0
    while waited < timeout_ms:
        if page.locator("#confirmDialog").is_visible():
            page.locator("#confirmOk").click()
            page.wait_for_timeout(700)
            return True
        page.wait_for_timeout(100)
        waited += 100
    return False


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        stub(page)
        page.goto(LIVE, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector("#configFold", timeout=30000)
        page.wait_for_timeout(1500)

        served = page.evaluate(
            "() => { const s = Array.from(document.scripts).map((x) => x.src).find((u) => u.includes('auto.js'));"
            " return s || ''; }")
        check("라이브 auto.js 캐시 버전 20261211-7", "20261211-7" in served, served)

        # ── 토스 탭: 직접 매수 카드 한 줄 설명 ─────────────────────
        page.locator("#tabToss").click()
        page.wait_for_selector("#tossGrid .toss-card", timeout=20000)
        page.wait_for_timeout(800)
        toss_note = page.evaluate(
            "(document.querySelector('.toss-card.is-manual .toss-note') || {}).textContent || ''")
        check("라이브 직접 매수 카드 한 줄 설명", "매도 감시선이 바로 바뀝니다" in toss_note
              and "개장 유예" in toss_note, toss_note[:120])
        page.screenshot(path=os.path.join(SHOTS, "181-live-auto-390-toss-note.png"))

        # ── 저점 매수: 섹션 안내 + 빈 칸 스위치 안내 ─────────────────
        page.locator("#dipSection").scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        lead = page.evaluate("(document.getElementById('dipLead') || {}).textContent || ''")
        check("라이브 저점 섹션 안내 문구", "스위치를 끄면" in lead and "감시만 쉽니다" in lead,
              lead[:120])
        check("라이브 저점 섹션 안내 13.5px 이상", page.evaluate(
            "parseFloat(getComputedStyle(document.getElementById('dipLead')).fontSize)") >= 13.5)

        SAVES.clear()
        qubt = page.locator('#dipGrid .dip-card[data-symbol="QUBT"]')
        qubt.locator(".dip-switch input").click()
        page.wait_for_timeout(600)
        alert = qubt.locator(".dip-alert")
        check("라이브 빈 칸으로 켜면 저장 없이 카드 안 안내",
              not SAVES and not qubt.locator(".dip-switch input").is_checked(),
              json.dumps(SAVES, ensure_ascii=False))
        check("라이브 안내 문구", alert.is_visible() and alert.text_content().strip()
              == "목표 저점($)과 매수 금액($)을 먼저 입력한 뒤 저장하거나 켜 주세요.",
              alert.text_content() if alert.count() else "안내 없음")
        page.screenshot(path=os.path.join(SHOTS, "181b-live-auto-390-dip-need-input.png"))

        # ── 숫자 넣고 스위치만 → 저장 + 켜짐 (POST 는 브라우저에서만) ──
        qubt.locator(".dip-target").fill("5.5")
        page.wait_for_timeout(200)
        check("라이브 칸을 고치면 안내 사라짐", not alert.is_visible())
        qubt.locator(".dip-budget").fill("200")
        SAVES.clear()
        qubt.locator(".dip-switch input").click()
        page.wait_for_timeout(300)
        confirm_if_open(page)
        page.wait_for_timeout(900)
        body = SAVES[-1]["body"] if SAVES else {}
        check("라이브 스위치만 눌러도 저장 POST (target 5.5 · budget 200)",
              body.get("target_price") == 5.5 and body.get("budget") == 200,
              json.dumps(SAVES, ensure_ascii=False)[:180])
        check("라이브 저장 뒤 스위치 켜짐 · 배지 '대기 중'",
              qubt.locator(".dip-switch input").is_checked()
              and qubt.locator(".dip-badge").text_content() == "대기 중",
              qubt.locator(".dip-badge").text_content())
        page.screenshot(path=os.path.join(SHOTS, "181c-live-auto-390-dip-switch-saved.png"))

        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check("라이브 390px 가로 넘침 0", overflow <= 0, str(overflow))

        # ── 한투 탭: 카드 한 줄 설명 ───────────────────────────────
        page.locator("#tabKis").click()
        page.wait_for_selector(".kis-card", timeout=20000)
        page.wait_for_timeout(800)
        kis_note = page.evaluate(
            "Array.from(document.querySelectorAll('.kis-card-kis-card-note, .kis-card .kis-card-note'))"
            ".map((p) => p.textContent)")
        check("라이브 한투 카드 한 줄 설명", bool(kis_note) and all("2차 ATR 트레일링" in t for t in kis_note),
              json.dumps(kis_note, ensure_ascii=False)[:160])
        page.locator(".kis-card").first.screenshot(
            path=os.path.join(SHOTS, "181d-live-auto-390-kis-note.png"))

        check("콘솔 오류 없음", not errors, "; ".join(errors[:2]))
        browser.close()

    failed = [name for name, ok, _ in checks if not ok]
    print(f"\n결과: {len(checks) - len(failed)}/{len(checks)} 통과")
    if failed:
        print("실패:", " · ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
