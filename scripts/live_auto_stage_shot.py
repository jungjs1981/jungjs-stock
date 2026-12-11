#!/usr/bin/env python3
"""라이브(/auto) 390px 확인 — 배포된 HTML·CSS·JS 그대로, 로그인·API 만 대역.

  · 페이지와 정적 파일은 https://jungjs-stock.web.app 에서 실제로 받아 온다(배포 확인).
  · Firebase 로그인 모듈과 /api/* 응답만 tests/fixtures 목업으로 바꾼다
    (제어 서버는 실제 Firebase ID 토큰만 받으므로 이 스크립트는 화면만 검사한다).

사용:
    python scripts/live_auto_stage_shot.py
결과: screenshots/90-live-auto-390-*.png
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
SHOTS = os.path.join(ROOT, "screenshots")
LIVE = "https://jungjs-stock.web.app/auto.html"

for _libdir in ("../../.libs/usr/lib/x86_64-linux-gnu",
                "../../.local/browser-libs/root/usr/lib/x86_64-linux-gnu"):
    _p = os.path.abspath(os.path.join(HERE, _libdir))
    if os.path.exists(os.path.join(_p, "libnspr4.so")):
        os.environ["LD_LIBRARY_PATH"] = _p + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright  # noqa: E402


def load(name: str) -> dict:
    for suffix in (".json", ".sample.json"):
        path = os.path.join(FIXTURES, f"auto-{name}{suffix}")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
    raise SystemExit(f"목업 없음: auto-{name}")


APP_STUB = """export function initializeApp(c){return {config:c};}
export function getApps(){return [];}
"""
AUTH_STUB = """const USER={email:'jungjs1981@gmail.com',displayName:'정종수',
getIdToken:async function(){return 'test-token';}};
export function getAuth(a){return {app:a,currentUser:null,__stub:true};}
export class GoogleAuthProvider{setCustomParameters(){}}
export function onAuthStateChanged(a,cb){a.currentUser=USER;setTimeout(function(){cb(USER);},10);return function(){};}
export function signInWithPopup(){return Promise.resolve();}
export function signOut(){return Promise.resolve();}
export function setPersistence(){return Promise.resolve();}
export const browserLocalPersistence={};
"""
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Authorization, Content-Type"}


def json_route(data: dict):
    """목업 JSON 응답 handler — playwright 는 한 인자(route)만 주는 handler 를 받는다."""
    def handler(route):
        route.fulfill(status=200, content_type="application/json", headers=CORS,
                      body=json.dumps(data, ensure_ascii=False))
    return handler


def main() -> int:
    bots, toss, configs, kis = load("bots"), load("toss"), load("bot-configs"), load("kis-stage")
    os.makedirs(SHOTS, exist_ok=True)
    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                  device_scale_factor=2, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("console", lambda m: problems.append(f"console.error: {m.text}")
                if m.type == "error" and "firebase" not in m.text.lower() else None)
        page.route("**/firebasejs/**/firebase-app.js",
                   lambda r: r.fulfill(status=200, content_type="text/javascript", body=APP_STUB))
        page.route("**/firebasejs/**/firebase-auth.js",
                   lambda r: r.fulfill(status=200, content_type="text/javascript", body=AUTH_STUB))
        for name, data in (("bots", bots), ("toss/positions", toss), ("bot-configs", configs),
                           ("kis-holdings", kis)):
            page.route(f"**/api/{name}", json_route(data))
        page.route("**/api/bots/*/toggle", lambda r: r.fulfill(
            status=200, content_type="application/json", headers=CORS, body=json.dumps({"ok": True})))

        page.goto(LIVE, wait_until="domcontentloaded")
        page.wait_for_selector(".bot-card", timeout=20000)
        page.wait_for_timeout(600)
        total = page.evaluate("document.querySelector('#configCount').textContent")
        print("· 설정 항목 수:", total)
        page.locator("#configFold summary").first.click()
        page.wait_for_timeout(700)
        kr = page.locator('#configList .cfg-bot[data-id="kis-swing"]')
        kr.locator("summary").click()
        page.wait_for_timeout(500)
        print("· 한투 국내 항목 수:", kr.locator(".cfg-input-el").count())
        print("· 개장 유예 값:", kr.locator("#cfg-kis-swing-OPEN_GRACE_MINUTES").input_value())
        print("· 한투 매수 지정가 할인:", kr.locator("#cfg-kis-swing-BUY_ORDER_OFFSET_PCT").input_value())
        coin = page.locator('#configList .cfg-bot[data-id="bithumb-swing"]')
        coin.locator("summary").click()
        page.wait_for_timeout(400)
        print("· 코인 매수 지정가 할인:", coin.locator("#cfg-bithumb-swing-SWING_BUY_ORDER_OFFSET_PCT").input_value())
        print("· 코인 미체결 취소:", coin.locator("#cfg-bithumb-swing-SWING_BUY_LIMIT_TIMEOUT_SEC").input_value())
        coin.locator("#cfg-bithumb-swing-SWING_BUY_ORDER_OFFSET_PCT").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, "90-live-auto-390-config-coin-buy.png"))
        coin.locator("summary").click()
        page.wait_for_timeout(200)
        print("· ATR 최소/최대:", kr.locator("#cfg-kis-swing-ATR_DROP_MIN_PCT").input_value(), "/",
              kr.locator("#cfg-kis-swing-ATR_DROP_MAX_PCT").input_value())
        kr.locator("#cfg-kis-swing-OPEN_GRACE_MINUTES").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, "90-live-auto-390-config-grace.png"))

        page.locator("#tabKis").click()
        page.wait_for_selector(".kis-card", timeout=15000)
        page.wait_for_timeout(500)
        tags = page.evaluate("Array.from(document.querySelectorAll('.kis-tag.is-stage'))"
                            ".map((t) => t.textContent.trim())")
        print("· 2차 ATR 태그:", json.dumps(tags, ensure_ascii=False))
        page.screenshot(path=os.path.join(SHOTS, "90-live-auto-390-kis-stage.png"))
        ov = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        print("· 가로 넘침(px):", ov)
        if ov > 1:
            problems.append(f"가로 스크롤 {ov}px")
        browser.close()
    if problems:
        print("문제:", problems)
        return 1
    print("라이브 390px 확인 완료")
    return 0


if __name__ == "__main__":
    sys.exit(main())
