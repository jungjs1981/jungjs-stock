# 📈 주식 분석 대시보드 (국내 · 미국)

코스피·코스닥과 미국 주식을 한 화면에서 보는 개인용 분석 웹앱입니다.
**서버 없이 정적 파일만으로 동작**하며, Firebase Hosting **무료 Spark 플랜**에 그대로 올릴 수 있습니다.

- 관심종목 추가/삭제 (localStorage 저장, Firestore로 확장 가능한 구조) — 첫 방문 시 기본 20종목(기본 5 + 양자 관련주 15), 기존 저장 목록에는 양자 15종목을 1회만 병합
- 한글 검색: 종목명·티커는 물론 `양자`·`아이온큐`·`리게티`·`디웨이브` 같은 키워드·별칭으로도 검색 (`config.js`의 `searchKeywords`·`searchAliases`)
- 캔들 차트 + 이동평균선(5·20·60) 토글, 일봉/주봉, 기간(3개월~2년)
- 거래량, RSI(14)
- 참고용 매수·매도 신호: 5·20 골든/데드크로스와 RSI(14) 반등·이탈 지점을 차트에 ▲매수 / ▼매도 마커로 표시(툴바 `신호` 토글, 기본 ON)하고, 종목 헤더에 종합 신호 배지(매수 우위/중립/매도 주의)와 관심종목 미니 상태 점 표시
- 밸류에이션: 현재가·등락률·시가총액·PER·PBR·EPS·BPS·52주 최고/최저·배당수익률
- 종목별 개인 분석 메모(자동 저장)
- 다크/라이트 테마, 모바일·PC 반응형
- GitHub Actions가 하루 두 번 시세를 갱신해 `public/data/`에 커밋 → 사이트는 항상 최근 데이터
- `assets/js/*.js`·`assets/css/*.css`는 7일 캐시되므로, 수정 후 배포할 때 `public/index.html`의 `?v=` 값을 올려 캐시를 깨야 합니다 (index.html은 no-cache)

---

## 1. 폴더 구조

```
stock-site/
├── public/                       # ← Firebase Hosting 배포 루트 (이 폴더만 올라갑니다)
│   ├── index.html                # 앱 본체 (한 페이지)
│   ├── 404.html
│   ├── assets/
│   │   ├── css/styles.css        # 디자인(테마 변수·반응형)
│   │   ├── js/config.js          # ★ 배포 환경 설정(프록시·Firestore)
│   │   ├── js/utils.js           # 서식·지표 계산(MA, RSI, 주봉 집계, 스파크라인)
│   │   ├── js/store.js           # 관심종목·메모 저장소(localStorage ↔ Firestore 어댑터)
│   │   ├── js/data.js            # 데이터 로딩(번들 → 종목파일 → 실시간 프록시)
│   │   ├── js/charts.js          # Lightweight Charts 래퍼(3패널 시간축 동기화)
│   │   ├── js/app.js             # 화면 조립·이벤트
│   │   └── favicon.svg
│   └── data/
│       ├── stocks.json           # 기본 관심종목 8종목 (첫 화면 즉시 표시)
│       ├── index.json            # 전체 99종목 요약 (검색·관심종목 이름/가격)
│       ├── catalog.json          # 검색 자동완성용 종목 사전(한글명 포함)
│       └── s/
│           └── AAPL.json …       # 종목별 상세(일봉 2년) — 선택할 때만 내려받음
├── scripts/
│   ├── fetch_stocks.py           # 시세 수집(파이썬 표준 라이브러리만 사용)
│   └── symbols.json              # ★ 갱신할 종목 목록(defaults / universe)
├── .github/workflows/
│   ├── update-stocks.yml         # 평일 2회 데이터 갱신 + 커밋
│   └── deploy-hosting.yml        # (선택) 수동 배포 워크플로
├── firebase.json                 # Hosting 설정(캐시 헤더 포함)
├── firestore.rules               # (선택) Firestore 보안 규칙
├── .firebaserc                   # ★ Firebase 프로젝트 ID
└── package.json                  # npm run dev / data / deploy 편의 스크립트
```

---

## 2. 로컬에서 실행

`index.html`을 파일로 바로 열면 브라우저 보안 정책(CORS) 때문에 JSON을 읽지 못합니다.
간단한 정적 서버로 열어 주세요.

```bash
cd stock-site
python3 -m http.server 8080 --directory public
# 브라우저에서 http://localhost:8080
```

npm을 쓰신다면 `npm run dev`도 같은 명령입니다.

---

## 3. Firebase Hosting 배포 (무료 Spark 플랜)

1. [Firebase 콘솔](https://console.firebase.google.com)에서 프로젝트를 만듭니다(결제 계정 불필요).
2. 프로젝트 ID를 `.firebaserc`에 넣습니다.

   ```json
   { "projects": { "default": "내-프로젝트-아이디" } }
   ```

3. Firebase CLI로 배포합니다.

   ```bash
   npm install -g firebase-tools
   firebase login
   firebase deploy --only hosting
   ```

4. `https://<프로젝트ID>.web.app` 에서 확인합니다.

Spark 플랜 무료 한도(2024년 기준): 저장 용량 10GB, 전송 360MB/일.
이 앱은 전체 데이터가 약 3.5MB이고, 방문할 때 필요한 종목 파일(약 40KB)만 내려받으므로 한도 안에서 충분히 동작합니다.

> GitHub Actions로 배포까지 자동화하려면 `.github/workflows/deploy-hosting.yml`을 쓰고,
> 저장소 Secrets에 `FIREBASE_SERVICE_ACCOUNT`(서비스 계정 JSON)를 등록하세요.

---

## 4. 데이터는 어떻게 최신으로 유지되나요?

3단계 하이브리드입니다.

| 순서 | 경로 | 설명 |
|---|---|---|
| ① | `data/stocks.json` (+ `data/s/*.json`) | GitHub Actions가 미리 받아 둔 시세. 프록시·인터넷 상태와 무관하게 항상 표시됨 |
| ② | `data/s/SYMBOL.json` | 관심종목에 없는 종목을 처음 열 때 같은 출처에서 즉시 로드 |
| ③ | 실시간 조회 | `config.js`의 프록시 목록을 통해 Yahoo Chart API 호출. 실패하면 ①②를 그대로 사용 |

### 4-1. 갱신 워크플로

`.github/workflows/update-stocks.yml`이 **평일 16:10 / 07:10(KST)** 에 실행되어
`public/data`를 갱신하고 커밋합니다.

- 저장소 **Settings → Actions → General → Workflow permissions** 를 *Read and write permissions* 로 바꿔야 커밋이 됩니다.
- 수동 실행: Actions 탭 → *주식 데이터 갱신* → **Run workflow**

### 4-2. 종목 추가/삭제

`scripts/symbols.json`의 `universe`에 종목을 넣으면 다음 갱신 때 `data/s/`에 파일이 생깁니다.

```json
{
  "defaults": ["005930.KS", "AAPL"],          // 첫 화면에 미리 담기는 종목
  "universe": ["005930.KS", "005380.KS", "AAPL", "BRK-B"]
}
```

- 국내: `005930.KS`(코스피) / `247540.KQ`(코스닥) — 6자리 코드만 적어도 `.KS`로 조회
- 미국: `AAPL`, `NVDA`, `BRK-B`
- 수동 갱신: `python3 scripts/fetch_stocks.py --only 005380.KS`

---

## 5. 실시간 시세(선택) — 프록시 설정

브라우저에서 Yahoo Finance를 직접 부르면 CORS로 막힙니다.
`public/assets/js/config.js`의 `proxyUrls`에 프록시를 넣으면 **실시간 새로고침(R)** 과
사전에 없는 종목 조회가 가능해집니다. 목록은 **병렬로 동시에** 시도되고, 6초 안에 성공한 응답을 씁니다.

무료 Cloudflare Worker 예시(권장):

```js
export default {
  async fetch(request) {
    const url = new URL(request.url).searchParams.get('url');
    if (!url || !url.startsWith('https://query1.finance.yahoo.com/')) {
      return new Response('forbidden', { status: 403 });
    }
    const res = await fetch(url, { headers: { 'User-Agent': 'Mozilla/5.0' } });
    return new Response(await res.text(), {
      headers: {
        'content-type': 'application/json; charset=utf-8',
        'access-control-allow-origin': '*',
        'cache-control': 'public, max-age=60',
      },
    });
  },
};
```

배포 후 주소를 `proxyUrls` 맨 앞에 넣습니다.

```js
proxyUrls: ['https://내-워커.workers.dev/?url={url}', ...],
```

프록시 없이도 앱은 완전히 동작합니다(내장 데이터 = 지연 시세).

---

## 6. 저장되는 데이터

모든 개인 데이터는 **브라우저(localStorage)** 에만 저장됩니다. 서버로 전송되지 않습니다.

| 키 | 내용 |
|---|---|
| `sajong.v1` | 관심종목, 종목별 메모, 화면 설정(기간·봉 주기·MA 토글·선택 종목) |
| `sajong.theme` | 다크/라이트 테마 |
| `jungjs_quantum_v1_merged` | 양자 15종목 1회 병합 플래그(`1`). 사용자가 지운 종목이 다시 붙지 않게 합니다 |

- 왼쪽 아래 **백업 내보내기 / 가져오기** 로 JSON 파일 백업·복원이 가능합니다(가져오기는 병합).
- 브라우저 저장소를 지우면 함께 사라지니, 중요한 메모는 가끔 백업하세요.

### Firestore 연동(선택)

여러 기기에서 관심종목·메모를 동기화하려면:

1. Firebase 콘솔 → Firestore Database 생성, Authentication → **익명 로그인** 사용 설정
2. `firestore.rules` 배포 (`firebase deploy --only firestore:rules`)
3. `config.js`의 `firebase.enabled`를 `true`로, `config` 값을 콘솔 값으로 채우기
4. `index.html`의 `</body>` 앞에 Firebase SDK(compat)를 추가

   ```html
   <script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js"></script>
   <script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-auth-compat.js"></script>
   <script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js"></script>
   ```

   (SDK 스크립트는 `config.js`보다 **앞에** 두세요.)

이렇게만 하면 `app.js`가 시작할 때 익명 로그인 후 `StoreAdapters.FirestoreAdapter`로
자동 전환합니다. 실패하면 조용히 localStorage로 돌아갑니다.
데이터 구조는 `users/{uid}`(관심종목·설정)와 `users/{uid}/memos/{symbol}`(메모)입니다.

---

## 7. 데이터 출처와 한계

- **시세·일봉**: Yahoo Finance Chart API (지연 시세)
- **국내 밸류에이션(PER·PBR·배당수익률·시가총액)**: 네이버 증권 모바일 API
- **미국 밸류에이션**: Yahoo Finance quoteSummary
- 차트: [TradingView Lightweight Charts™](https://www.tradingview.com/lightweight-charts/) (Apache 2.0)

알아 두실 점:

- 무료 API는 예고 없이 형식이 바뀌거나 호출이 제한될 수 있습니다. 실패하면 기존 데이터가 그대로 유지됩니다.
- 국내 종목의 PER/PBR은 네이버 증권 기준(최근 결산·추정)이며, 미국 종목은 Yahoo 기준이라
  회사 간 비교 시 기준 시점이 조금 다를 수 있습니다.
- 표시 시세는 지연될 수 있습니다. 실제 주문 전 증권사 공식 시세를 확인하세요.

---

## 8. 문제 해결

| 증상 | 확인할 것 |
|---|---|
| "데이터를 불러오지 못했습니다" | `file://`로 열지 말고 `python3 -m http.server` 등으로 실행 |
| 차트가 안 보임 | CDN(`cdn.jsdelivr.net`) 접근 차단 여부 확인 |
| 실시간 새로고침 실패 | 정상입니다(프록시 미설정). 5번 항목 참고 |
| 데이터가 "오래된 데이터"로 표시 | GitHub Actions 워크플로 실행 여부·권한(Read and write) 확인 |
| 종목을 추가했는데 "데이터가 없습니다" | `scripts/symbols.json`의 `universe`에 추가 후 갱신, 또는 프록시 설정 |
| Actions에서 커밋 실패(403) | Settings → Actions → General → Workflow permissions |

---

## 9. 개발 팁 / 테스트

`tests/ui_smoke_test.py`는 실제 Chromium으로 46개 항목(첫 화면, 차트 3패널 정렬, 기간·봉·MA 토글,
신호 배지·미니 점·차트 마커·신호 토글·신호 계산 로직, 테마, 검색·추가, 없는 종목 안내, 메모 유지,
삭제/실행취소, 백업, 모바일 레이아웃, 콘솔 오류)을 자동 확인합니다. (선택 사항 — playwright 필요)

```bash
pip install playwright && python -m playwright install chromium
python tests/ui_smoke_test.py      # 스크린샷: tests/screenshots/
```

데이터만 다시 받고 싶을 때: `python3 scripts/fetch_stocks.py --only 005930.KS AAPL`

---

## 10. 라이선스

앱 코드는 자유롭게 사용하실 수 있습니다(MIT). 데이터는 각 제공처(Yahoo Finance, 네이버 증권)의
이용 약관을 따르며, 개인용·비상업적 사용을 전제로 합니다.
