#!/usr/bin/env python3
"""
라이브 /auto 390px 확인 — 토스 '양자주 자동 재매수' 스위치 (2026-12-10)

라이브 페이지(https://jungjs-stock.web.app/auto)를 390px 로 열되, 구글 로그인과
제어 API 만 테스트 대역으로 바꿔 **배포된 auto.js / auto.css 그대로**를 확인한다.

  · Firebase 모듈 → jungjs1981@gmail.com 로그인 대역
  · /api/bots, /api/toss/positions, /api/bot-configs → tests/fixtures 목업
    (auto-bot-configs 는 tests/fixtures/auto-bot-configs.json 이 있으면 그것, 없으면 .sample)

실행:
    python3 scripts/live_auto_rebound_shot.py
결과: screenshots/180-live-auto-390-toss-rebound.png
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
    page.route("**/api/bot-configs**", lambda r: r.fulfill(
        status=200, content_type="application/json", headers=CORS,
        body=json.dumps(CONFIGS if r.request.method == "GET" else {"ok": True}, ensure_ascii=False)))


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
        page.wait_for_timeout(1200)

        served_js = page.evaluate(
            "() => { const s = Array.from(document.scripts).map((x) => x.src).find((u) => u.includes('auto.js'));"
            " return s || ''; }")
        check("라이브 auto.js 캐시 버전 20261210-8", "20261210-8" in served_js, served_js)

        fold = page.locator("#configFold")
        fold.locator("summary").first.click()
        page.wait_for_timeout(800)
        toss = page.locator('#configList .cfg-bot[data-id="toss"]')
        toss.locator("summary").click()
        page.wait_for_timeout(800)

        sw = toss.locator("#cfg-toss-TOSS_REBOUND_ENABLED")
        ratio = toss.locator("#cfg-toss-TOSS_REENTRY_STAGE_RATIO")
        check("라이브 화면에 자동 재매수 스위치", sw.count() == 1)
        check("라이브 스위치 기본 꺼짐", sw.count() == 1 and not sw.is_checked())
        check("라이브 스위치 role=switch", sw.get_attribute("role") == "switch")
        check("라이브 1회 재매수 비율 50%", ratio.input_value() == "50", ratio.input_value())
        title = page.evaluate(
            "() => { const el = document.getElementById('cfg-toss-TOSS_REBOUND_ENABLED');"
            " return el && el.closest('.cfg-group') ? el.closest('.cfg-group').querySelector('h4').textContent : ''; }")
        check("라이브 묶음 이름 '양자주 자동 재매수'", title == "양자주 자동 재매수", title)
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check("라이브 390px 가로 넘침 0", overflow == 0, str(overflow))

        sw.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        shot = os.path.join(SHOTS, "180-live-auto-390-toss-rebound.png")
        page.screenshot(path=shot, full_page=False)
        print(f"  · 스크린샷 {shot}")

        sw.click()
        page.wait_for_timeout(300)
        on_text = page.evaluate(
            "() => { const el = document.getElementById('cfg-toss-TOSS_REBOUND_ENABLED');"
            " return el && el.parentElement ? el.parentElement.textContent.trim() : ''; }")
        check("라이브 스위치 켜면 켜짐", sw.is_checked() and on_text == "켜짐", on_text)
        page.screenshot(path=os.path.join(SHOTS, "180b-live-auto-390-toss-rebound-on.png"))

        check("콘솔 오류 없음", not errors, "; ".join(errors[:2]))
        browser.close()

    failed = [name for name, ok, _ in checks if not ok]
    print(f"\n결과: {len(checks) - len(failed)}/{len(checks)} 통과")
    if failed:
        print("실패:", " · ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
