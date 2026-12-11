# 📈 주식·코인 분석 대시보드 (국내 · 미국 · 빗썸·업비트)

코스피·코스닥, 미국 주식, 그리고 **빗썸·업비트 원화(KRW) 마켓 코인**을 한 화면에서 보는 개인용 분석 웹앱입니다.
**서버 없이 정적 파일만으로 동작**하며, Firebase Hosting **무료 Spark 플랜**에 그대로 올릴 수 있습니다.

- 상단 탭으로 **주식** / **코인(빗썸·업비트)** 전환 (마지막으로 보던 탭·코인을 기억)
- 관심종목 추가/삭제 (localStorage 저장, Firestore로 확장 가능한 구조) — 첫 방문 시 기본 20종목(기본 5 + 양자 관련주 15), 기존 저장 목록에는 양자 15종목을 1회만 병합
- 한글 검색: 종목명·티커는 물론 `양자`·`아이온큐`·`리게티`·`디웨이브` 같은 키워드·별칭으로도 검색 (`config.js`의 `searchKeywords`·`searchAliases`)
- 캔들 차트 + 이동평균선(5·20·60) 토글, 일봉/주봉, 기간(3개월~2년)
- 거래량, RSI(14)
- 참고용 매수·매도 신호: 5·20 골든/데드크로스와 RSI(14) 반등·이탈 지점을 차트에 ▲매수 / ▼매도 마커로 표시(툴바 `신호` 토글, 기본 ON)하고, 종목 헤더에 종합 신호 배지(매수 우위/중립/매도 주의)와 관심종목 미니 상태 점 표시
- 밸류에이션: 현재가·등락률·시가총액·PER·PBR·EPS·BPS·52주 최고/최저·배당수익률
- **코인 탭**: 빗썸·업비트 원화 공통 상장 코인 중 **합산 거래대금 상위 80~100개 대형주**를 주식 탭과 같은 카드 목록으로(필터 전체/매수 우위/🔥 스윙, 정렬 **매수 타이밍순**/거래대금/등락률 — 매수 타이밍순은 스윙 추천·매수 우위 → 관망 → 매도 우위, 같은 묶음은 2년 승률·점수 높은 순), 코인별 **신호 점수·2년 신호 백테스트·스윙 추천(단기/중기)**, 두 거래소 24시간 거래대금, 52주 최고·최저, RSI, 이동평균선, **변동성 돌파 기준가(K=0.5)**, 같은 차트·신호 체계, 코인별 메모
- **⭐ 종수 관심종목 탭**: 사용자가 직접 고른 종목을 양자주 탭과 같은 기준으로 보여 주고, **검색해서 직접 넣고(× 로 빼고)** 폰·PC에 같이 저장합니다(구글 로그인 → 오라클 `auto-control`). **`💼 보유 종목`은 토스증권 계좌에서 산 종목(양자주 탭 6종목 제외)이 서버에서 자동으로 들어옵니다** — 2026-12-10 기준 `가온전선`(000500)·`RFHIC`(218410)·`에이비엘바이오`(298380)가 여기에 뜨고, 전량 매도하면 다음 조회부터 빠집니다. 카드에는 기존 지지선·스파크와 함께 **내 평단·수량·평가손익(수수료·세금 차감 후)** 줄과 `토스` 배지가 붙고, 상단에 토스 보유 합산 손익 바가 뜹니다. 두산에너빌리티는 2026-12-10 전량 매도로 `정찰병 1주` 보유 표시를 지웠고(지켜보는 종목으로 남김, 다시 토스에서 사면 자동으로 보유가 됨), 펩트론에 더해 2026-12-10부터 **미국 바이오 4종목**(`VRTX`·`GILD`·`LLY`·`CORT`)이 함께 들어가고, 그 카드에는 **추천 사유 한 줄**(예: `VRTX` "추천 1순위 · 안정형 눌림목", `CORT` "고위험 · 12/17 FDA 결정")이 표시됩니다. 보유/지켜보는 종목 섹션, 상태 배지, **1차 예상 저점(MA20)·2차 바닥(6개월 최저)**, MA5·MA20·RSI(14), **6개월 스파크라인**, 국내는 원·미국은 달러 표기, 카드 클릭 시 상세 차트 이동. 2026-12-10부터 카드를 **매수 타이밍 좋은 순**(buy → watch → wait → hot → avoid, 같으면 1차 예상 저점 가까운 순, 거리가 비슷하면 2년 저점 1달 승률 높은 순)으로 놓고, 카드마다 **2년 저점 타점 백테스트 한 줄**(`2년 저점 승률 · 1달 73% (+2.7%) · 2주 53% · 30회` — 2년 일봉에서 MA20 −2.5~+2.0%·60일선 위·RSI<60 신호 뒤 10·21거래일 성과)을 함께 보여 줍니다 (`scripts/watchlist.py` → `data/watchlist.json`). ⚛️ 양자주 탭 카드·정렬도 같은 기준입니다.
- 실시간 새로고침(R): 주식은 프록시 경유 Yahoo, 코인은 빗썸 공개 API를 브라우저에서 직접 조회 (코인 탭은 30초 자동 갱신 토글)
- 종목별 개인 분석 메모(자동 저장)
- **스윙 추천**: 단기(며칠~2주)·중기(2~4주)를 나눠 추천 종목을 목록 필터(`🔥 스윙`)와 카드 배지(🔥 단기 / 📈 중기)로 보여 주고, 상세 화면의 `스윙 관점 요약` 카드에 추천 이유·참고 매수 구간·이탈(손절) 기준선을 표시 (`scripts/swing.py`, `index.json`의 `swing`·`swingSkip`). 2026-12-08부터 국내 12·미국 10종목까지 넓혀 실전 표본을 쌓습니다.
- 다크/라이트 테마, 모바일·PC 반응형
- GitHub Actions가 하루 두 번 시세(주식+코인)를 갱신해 `public/data/`에 커밋 → 사이트는 항상 최근 데이터
- `assets/js/*.js`·`assets/css/*.css`는 7일 캐시되므로, 수정 후 배포할 때 `public/index.html`의 `?v=` 값을 올려 캐시를 깨야 합니다 (index.html은 no-cache)

---

## 1. 폴더 구조

```
stock-site/
├── public/                       # ← Firebase Hosting 배포 루트 (이 폴더만 올라갑니다)
│   ├── index.html                # 앱 본체 (한 페이지, 주식/코인 탭)
│   ├── 404.html
│   ├── assets/
│   │   ├── css/styles.css        # 디자인(테마 변수·반응형·탭·코인 목록)
│   │   ├── js/config.js          # ★ 배포 환경 설정(프록시·코인 설정·Firestore)
│   │   ├── js/utils.js           # 서식·지표 계산(MA, RSI, 주봉 집계, 변동성 돌파, 스파크라인)
│   │   ├── js/store.js           # 관심종목·메모 저장소(localStorage ↔ Firestore 어댑터)
│   │   ├── js/data.js            # 주식 데이터 로딩(번들 → 종목파일 → 실시간 프록시)
│   │   ├── js/coins.js           # 빗썸·업비트 코인 데이터(목록·상세·실시간 조회·검색)
│   │   ├── js/charts.js          # Lightweight Charts 래퍼(주식/코인 각 3패널)
│   │   ├── js/app.js             # 주식 탭 화면 조립·탭 전환·이벤트
│   │   ├── js/coinview.js        # 코인 탭 화면(목록·지표·차트·메모·자동 갱신)
│   │   └── favicon.svg
│   └── data/
│       ├── stocks.json           # 기본 관심종목 8종목 (첫 화면 즉시 표시)
│       ├── index.json            # 전체 99종목 요약 (검색·관심종목 이름/가격)
│       ├── catalog.json          # 검색 자동완성용 종목 사전(불러명 포함)
│       ├── coins.json            # 빗썸·업비트 공통 대형주 80~100개 요약(신호·백테스트·스윙·검색용 전체 목록)
│       ├── symbols.json          # ★ 지금 종목 목록(자동 관리 결과, defaults/universe/_auto)
│       ├── watchlist.json        # ⭐ 종수 관심종목 지지선 현황
│       ├── analysis.json         # 📋 종목 분석(무슨 회사·재료·재무·리스크) — 스윙·보유·관심종목만
│       ├── s/
│       │   └── AAPL.json …       # 종목별 상세(일봉 2년) — 선택할 때만 내려받음
│       └── c/
│           └── BTC.json …        # 코인별 상세(일봉 최대 760일, 선별 80~100개)
├── scripts/
│   ├── fetch_stocks.py           # 주식 시세 수집(파이썬 표준 라이브러리만 사용)
│   ├── fetch_coins.py            # 빗썸·업비트 통합 코인 선별·일봉·백테스트·스윙(표준 라이브러리만)
│   ├── curate.py                 # 종목 목록 규칙(상승 편입·하락 제외·안전장치)
│   ├── backtest.py               # 신호 백테스트(승률·평균·누적 수익률)
│   ├── swing.py                  # 스윙 추천(단기·중기 선별·매수 구간·손절선)
│   ├── watchlist.py              # ⭐ 종수 관심종목 지지선 데이터
│   ├── quantum.py                # ⚛️ 양자주 탭 데이터
│   ├── analyze_stocks.py         # 📋 종목 분석 카드(네이버·야후·위키·구글뉴스, 무료 소스만)
│   ├── symbols.json              # ★ 초기 시드 목록(첫 실행용)
│   └── appsscript-cors-proxy.gs  # 주식 실시간용 개인 CORS 프록시(Apps Script)
├── .github/workflows/
│   └── update-stocks.yml         # 평일 2회 주식+코인 데이터 갱신 + Firebase 배포
├── tests/
│   ├── curate_test.py            # 종목 목록 규칙 단위 테스트(네트워크 없음)
│   ├── backtest_test.py          # 신호 백테스트 단위 테스트
│   ├── swing_test.py             # 스윙 추천 단위 테스트(선별·상한·필드)
│   ├── ui_smoke_test.py          # 주식 탭 스모크 테스트
│   ├── coin_smoke_test.py        # 코인 탭 스모크 테스트
│   ├── analysis_smoke_test.py    # 📋 종목 분석 카드(스키마·4항목·뉴스 링크·390px) 테스트
│   └── ui-test.workflow.yml      # PR용 CI 정의(.github/workflows/ 로 옮기면 자동 실행)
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
`scripts/fetch_stocks.py`(주식 → 이어서 빗썸 코인)로 `public/data`를 갱신하고
커밋한 뒤 Firebase Hosting에 배포합니다.

- 저장소 **Settings → Actions → General → Workflow permissions** 를 *Read and write permissions* 로 바꿔야 커밋이 됩니다.
- 수동 실행: Actions 탭 → *시세 갱신 + Firebase Hosting 자동 배포* → **Run workflow**
  (코드만 바꾸었을 때도 이 실행이 배포까지 합니다)

### 4-2. 종목 추가/삭제 (자동 관리 + 직접 추가)

종목 목록(`public/data/symbols.json`)은 **매 갱신 때 자동으로 관리**됩니다(`scripts/curate.py`).
사이트의 신호 판정(`utils.js`의 `signalState`)과 같은 기준을 씁니다.

| 판정 | 조건 | 처리 |
|---|---|---|
| 상승 추세 | 5일선 > 20일선 정배열 **그리고** 현재가 > 60일선 **그리고** RSI(14) < 70 | 국내·미국 거래대금 상위 후보에서 자동 편입 |
| 하락 추세 | 5일선 < 20일선 역배열 **그리고** 현재가 < 60일선 | **예외 없이 제외**(양자주·기본 종목 포함) |
| 그 밖 | 중립·과열(RSI≥70)·판정 불가 | 이미 있으면 유지, 새로 넣지 않음 |

- 후보: 국내는 네이버 증권 시가총액 상위(코스피·코스닥 각 200) 중 거래대금 상위, 미국은 Yahoo 스크리너(거래량·상승률)+관심 종목. 최소 거래대금은 국내 100억원 / 미국 $30M입니다.
- 안전장치: ① 시세를 못 받은 종목은 지우지 않음 ② 목록이 30종목 밑으로 내려가지 않게 하락 종목 중 나은 순으로 채움 ③ 한 번에 30종목까지만 편입.
- 기본 묶음(`defaults`)도 함께 다시 고릅니다 — 살아남은 기존 기본 종목을 먼저 두고, 모자라면 상승 추세 → 시가총액 순으로 채웁니다.
- 실행 기록은 목록 파일의 `_auto`(편입·제외 목록과 사유)와 `data/index.json`의 `curation`에 남고, 사이트 하단에 “상승 추세 N종목 편입 · 하락 추세 M종목 제외”로 표시됩니다.

목록 파일은 두 가지입니다.

| 파일 | 역할 |
|---|---|
| `public/data/symbols.json` | **지금 목록**(자동 관리 결과). 워크플로가 `public/data` 와 함께 커밋·배포합니다. |
| `scripts/symbols.json` | 초기 시드. 위 파일이 없을 때(첫 실행·초기화)만 쓰입니다. |

직접 넣고 싶은 종목은 `public/data/symbols.json`의 `universe`에 넣으면 다음 갱신 때 추세 판정을 함께 받습니다
(하락 추세면 그 실행에서 다시 빠집니다 — 예외는 두지 않습니다).

```json
{
  "defaults": ["005930.KS", "AAPL"],          // 첫 화면에 미리 담기는 종목
  "universe": ["005930.KS", "005380.KS", "AAPL", "BRK-B"]
}
```

- 국내: `005930.KS`(코스피) / `247540.KQ`(코스닥) — 6자리 코드만 적어도 `.KS`로 조회
- 미국: `AAPL`, `NVDA`, `BRK-B`
- 수동 갱신: `python3 scripts/fetch_stocks.py --only 005380.KS`
- 목록은 그대로 두고 시세만: `--no-curate` · 계획만 확인: `--curate-dry-run`
- 목록을 시드 상태로 되돌리려면 `public/data/symbols.json`을 지우고 다시 실행

### 4-2-1. 신호 백테스트 (종목별 과거 신호 승률)

차트에 찍히는 매수(▲)·매도(▼) 신호를 그대로 따라 과거에 사고팔았다면 어땠는지를
종목마다 계산해 함께 저장합니다(`scripts/backtest.py`). 신호 규칙은 차트와 같은
`utils.js computeSignals`입니다.

- 매수: 5일선이 20일선 상향 돌파(골든크로스) **또는** RSI(14) 30 이하 → 30 위 회복
- 매도: 5일선이 20일선 하향 이탈(데드크로스) **또는** RSI(14) 70 이상 → 70 아래 이탈
- 같은 방향 신호는 5봉 안에서 중복으로 치지 않고, 신호 발생일 **종가**에 사고팔았습니다(수수료·세금 미반영).
- 매도 신호가 아직 없는 보유분은 완결 매매에 넣지 않고 `open`(진행 중)으로 따로 표시합니다.
- 3회 미만이면 `enough: false` → 사이트는 `표본 부족`으로 표시합니다.

저장 위치

| 필드 | 어디에 | 뜻 |
|---|---|---|
| `signalBacktest` | `data/s/{SYMBOL}.json`, `data/index.json`, `data/stocks.json` | 승률·평균·누적·최고·최저·평균 보유일·기간·진행 중 보유 등 전체 결과 |
| `signalTrades` / `signalWinRate` / `signalAvgReturn` / `signalTotalReturn` | `data/index.json` | 봇이 바로 읽는 평면 값 (완결 매매 수, 승률 %, 평균 수익률 %, 복리 누적 %) |
| `signalEnough` | `data/index.json` | 표본 3회 이상 여부 |

```json
"signalTrades": 15, "signalWinRate": 46.7, "signalAvgReturn": 1.42,
"signalTotalReturn": 20.95, "signalEnough": true,
"signalBacktest": { "trades": 15, "wins": 7, "losses": 8, "winRate": 46.7,
  "avgReturn": 1.42, "totalReturn": 20.95, "best": 18.33, "worst": -5.17,
  "avgDays": 15.1, "open": { "since": "2026-11-10", "return": -0.48 },
  "from": "2024-12-04", "to": "2026-12-03", "bars": 501 }
```

- 시세 갱신(`fetch_stocks.py`) 때마다 자동으로 다시 계산됩니다.
- 시세를 다시 받지 않고 저장된 일봉만으로 다시 계산: `python3 scripts/fetch_stocks.py --backtest-only`
  (index.json·종목 파일·기본 묶음이 함께 갱신되고, 발취 시각 `generatedAt` 은 그대로 두고 `backtestAt` 만 남깁니다)
- 사이트 종목 상세 맨 위 `신호 백테스트` 카드와 목록 카드의 `승률 N%` 칩으로 보입니다.

### 4-2-2. 스윙 추천 (단기 며칠~2주 / 중기 2~4주)

`scripts/swing.py`가 저장된 일봉·지표·신호 백테스트로 **스윙으로 볼 만한 종목**을 골라
`data/index.json`의 각 종목에 `swing`(추천) 또는 `swingSkip`(비추천 사유 한 줄)을 넣습니다.

| 공통 자격 | 조건 |
|---|---|
| 신호 | 매수 우위(점수 2 이상) · 현재가 60일선 위 · RSI(14) < 70 |
| 과거 성적 | 표본이 충분하면 신호 승률 30% 이상 **그리고** 누적 수익률 0% 초과 (한투 스윙 봇과 같은 기준) |
| 제외 | ETF(KODEX·TIGER·SCHD 등) |

| 유형 | 조건 | 손절(이탈) 기준선 |
|---|---|---|
| 🔥 단기 스윙 (며칠~2주) | 5일선 > 20일선 정배열 + 5일선 -1.5~+4% 눌림, 또는 20일 상승률 10%↑ & 5일선 +8% 이내 | 5일선 이탈(종가, -1.5% 버퍼) |
| 📈 중기 스윙 (2~4주) | 20일선 > 60일선 우상향 + 20일선 -2~+6% 지지, 또는 승률 50%↑ & 20일선 +8% 이내 상승 지속 | 20일선 이탈(종가, -3% 버퍼) |

- 5일선 아래로 내려와 20일선에 붙은 종목은 중기(20일선 지지)로 봅니다.
- 국내 **12종목**·미국 **10종목**까지(단기·중기 한 점수판에서 점수 순, 후보가 있으면 단기·중기 각 최소 1자리 보장). 나머지는 상한에서 밀리거나 자격 미달 사유를 한 줄로 남깁니다.
- 참고 매수 구간은 `entryLow`~`entryHigh`, 손절선은 `stop`, 손실 폭은 `riskPct`, 현재가가 구간 위쪽 끝(`entryHigh`)보다 얼마나 위/아래인지는 `aboveEntryPct`에 저장합니다(사이트는 구간 경계와 비교해 `구간 안/위/아래`로 표시).
- 시세 갱신과 `--backtest-only` 실행 때 자동으로 함께 계산됩니다(인터넷 없이 저장된 일봉만으로도).

```json
"swing": { "type": "short", "label": "단기 스윙", "period": "며칠~2주",
  "reason": "5일선 눌림 · 승률 50.0% · RSI 62",
  "entryLow": 158083, "entryHigh": 163672, "entryBasis": "5일선 부근 눌림 구간",
  "stop": 157285, "stopBasis": "5일선 이탈(종가)", "riskPct": 3.9, "aboveEntryPct": -3.8,
  "winRate": 50.0, "rsi": 62.0, "momentum20": 29.5, "score": 68.8 }
```

### 4-3. 코인 데이터 (빗썸·업비트 통합)

코인은 **빗썸과 업비트 원화 마켓에 모두 상장된 공통 코인**만 다룹니다. 그중에서

- 스테이블코인(USDT·USDC·USDe 등)과
- 투자유의·경보·거래주의 지정 코인(업비트 `market_event`, 빗썸 `/v1/market/virtual_asset_warning`)과
- 일봉이 90일 미만인 신규 코인

을 빼고, **두 거래소 합산 24시간 거래대금 상위 80~100개(기본 100개)**를 골라
`public/data/c/`에 2년 일봉과 지표·백테스트·스윙 추천을 저장합니다. 목록 밖 코인도 검색은 되고,
선택하면 브라우저가 빗썸 API에서 일봉을 바로 받아옵니다.

```bash
python3 scripts/fetch_coins.py                # 공통 대형주 100개 + 2년 일봉(최대 760일)
python3 scripts/fetch_coins.py --target 80    # 목표 개수 조정(기본 100)
python3 scripts/fetch_coins.py --only KRW-BTC KRW-ETH
```

- `public/data/coins.json` — 선별 코인 요약(신호 점수·`signalBacktest`·`swing`·`swingSkip`·빗썸/업비트 거래대금·스파크) + 검색용 전체 원화 마켓 목록
- `public/data/c/{SYMBOL}.json` — 코인별 2년 일봉·상세 지표·백테스트·스윙(파일당 약 45KB)
- 스윙 규칙은 `scripts/coin_swing.py` — 주식 `swing.py`와 같은 구조에 코인용으로 RSI 과열 75·손절 버퍼(5일선 -4%·20일선 -6%)를 넓혔습니다.
- 자동 갱신 주기·K값은 `config.js`의 `coinAutoRefreshMs`·`coinVolatilityK`에서 바꿉니다.

---

## 5. 실시간 시세(선택) — 프록시 설정

브라우저에서 Yahoo Finance를 직접 부르면 CORS로 막힙니다.
`public/assets/js/config.js`의 `proxyUrls`에 프록시를 넣으면 **실시간 새로고침(R)** 과
사전에 없는 종목 조회가 가능해집니다. 목록은 **병렬로 동시에** 시도되고, 6초 안에 성공한 응답을 씁니다.

> 코인 탭은 프록시가 필요 없습니다. 빗썸 공개 API(`api.bithumb.com`)가
> `access-control-allow-origin: *`을 보내 브라우저에서 직접 조회합니다.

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
- **코인 시세·일봉·52주 최고·저가**: 빗썸 공개 API (`market/all`, `ticker`, `candles/days`) + 업비트 공개 API (`market/all?is_details=true`, `ticker`)
- 차트: [TradingView Lightweight Charts™](https://www.tradingview.com/lightweight-charts/) (Apache 2.0)

알아 두실 점:

- 무료 API는 예고 없이 형식이 바뀌거나 호출이 제한될 수 있습니다. 실패하면 기존 데이터가 그대로 유지됩니다.
- 국내 종목의 PER/PBR은 네이버 증권 기준(최근 결산·추정)이며, 미국 종목은 Yahoo 기준이라
  회사 간 비교 시 기준 시점이 조금 다를 수 있습니다.
- 코인은 24시간 거래되므로 차트 마지막 봉은 오늘 진행 중인 봉일 수 있고, 원화 시세는 해외 거래소 시세와
  다를 수 있습니다. 거래대금 순위는 빗썸·업비트 원화 마켓 **합산** 기준입니다.
- 표시 시세는 지연될 수 있습니다. 실제 주문 전 증권사·거래소 공식 시세를 확인하세요.

---

## 8. 문제 해결

| 증상 | 확인할 것 |
|---|---|
| "데이터를 불러오지 못했습니다" | `file://`로 열지 말고 `python3 -m http.server` 등으로 실행 |
| 차트가 안 보임 | CDN(`cdn.jsdelivr.net`) 접근 차단 여부 확인 |
| 실시간 새로고침 실패 | 정상입니다(프록시 미설정). 5번 항목 참고 |
| 데이터가 "오래된 데이터"로 표시 | GitHub Actions 워크플로 실행 여부·권한(Read and write) 확인 |
| 종목을 추가했는데 "데이터가 없습니다" | `public/data/symbols.json`의 `universe`에 추가 후 갱신, 또는 프록시 설정 |
| Actions에서 커밋 실패(403) | Settings → Actions → General → Workflow permissions |

---

## 9. 개발 팁 / 테스트

종목 목록 규칙(상승 편입·하락 제외·후보 필터·안전장치)은 네트워크 없이 도는 단위 테스트로 확인합니다.

```bash
python tests/curate_test.py        # 38개 항목 (지표 일치, 추세 판정, 후보 필터, 계획·안전장치, symbols.json 쓰기/읽기)
python tests/backtest_test.py      # 12개 항목 (신호 규칙, 승률·평균·복리 계산, 표본 판정, index 요약 필드)
```

`tests/ui_smoke_test.py`는 주식 탭 항목(첫 화면, 차트 3패널 정렬, 기간·봉·MA 토글,
신호 배지·미니 점·차트 마커·신호 토글·신호 계산 로직·신호 백테스트 카드, 테마, 검색·추가, 없는 종목 안내, 메모 유지,
삭제/실행취소, 백업, 모바일 레이아웃, 콘솔 오류)을,
`tests/coin_smoke_test.py`는 코인 탭 78개 항목(데이터 선별·백테스트 필드, 카드 목록·필터·정렬, 카드 구성,
빗썸/업비트 거래대금·신호 백테스트·스윙 카드, 코인 차트 3패널·신호, 기간·봉·신호 토글, 코인 검색(업비트 별칭),
목록 밖 코인 조회, 새로고침·자동 갱신, 메모·상세 복원, 모바일 1열·목록↔상세, 콘솔 오류)을,
`tests/quantum_smoke_test.py`는 양자주 탭 30개 항목(탭 전환, 보유 6/추가 4 카드 분리, 보유 배지,
1차·2차 저점·MA·RSI·스파크, 상세 차트 이동, 360/390px 가로 오버플로 0)을,
`tests/watchlist_admin_smoke_test.py`는 ⭐ 관심종목 직접 검색·추가·빼기 21개 항목(로그인 전 안내, 서버 목록 반영,
검색 결과, + 추가, × 두 번 확인, 되돌리기, 390px 가로 오버플로 0)을,
`tests/watchlist_smoke_test.py`는 ⭐ 종수 관심종목 탭 101개 항목(데이터 파일 검사, 탭 순서, 보유·지켜보는 카드 분리,
원화 표기, 6개월 스파크라인, 상세 차트 이동, 새로고침 유지, 360/390px 탭 4개 한 줄·가로 오버플로 0)을,
`tests/watchlist_toss_smoke_test.py`는 토스 보유 자동 편입 24개 항목(보유 4장·`토스` 배지·내 평단/수량/평가손익·
보유 카드 × 없음·합산 손익 바·시장 필터·상세 이동·390px)을 실제 Chromium으로 확인합니다.
(선택 사항 — playwright 필요)

```bash
pip install playwright && python -m playwright install chromium
python tests/ui_smoke_test.py      # 스크린샷: tests/screenshots/
python tests/coin_smoke_test.py
python tests/quantum_smoke_test.py # 스크린샷: screenshots/ (보고용)
python tests/watchlist_smoke_test.py
python tests/watchlist_toss_smoke_test.py   # 토스 보유 자동 편입 (서버 응답은 가짜로 주입)
python tests/holdings_smoke_test.py # 한투 보유 최상단·배지·보유 필터 (서버 응답은 테스트 주입)
python tests/typography_check.py   # 폰 390px 전 탭 글자 크기·가로 넘침 + 데스크톱 회귀
```

PR을 올리면 GitHub Actions가 두 테스트를 자동으로 돌리려면 `tests/ui-test.workflow.yml`을
`.github/workflows/ui-test.yml` 로 옮기세요. (Pickle의 GitHub 연결에는 workflow 파일 쓰기 권한이 없어
이번에는 `tests/` 에 두었습니다. GitHub 웹에서 직접 추가해도 됩니다.)

데이터만 다시 받고 싶을 때: `python3 scripts/fetch_stocks.py --only 005930.KS AAPL`

### 9-1. ⚛️ 양자주 탭 데이터

`scripts/quantum.py` 가 `data/quantum.json` 을 만듭니다. `fetch_stocks.py` 가 시세 수집을 마친 뒤
자동으로 호출하므로, 워크플로가 도는 평일 16:10·07:10(KST)마다 함께 갱신됩니다.

```bash
python3 scripts/quantum.py            # 시세를 새로 받아 quantum.json 갱신 (data/s/*.json 도 채움)
python3 scripts/quantum.py --static   # 저장된 일봉만으로 다시 계산(네트워크 없음)
python3 tests/quantum_smoke_test.py   # 양자주 탭 화면 테스트 (스크린샷: screenshots/)
```

- 종목 목록·보유 여부는 `scripts/quantum.py` 의 `UNIVERSE` 에서 고칩니다 (`holding: true/false`, `note: "정찰병"`).
- 목록 자동 관리(`curate.py`)가 하락 추세로 `index.json` 에서 빼도 양자주 탭에는 항상 남습니다.
  목록에 없는 종목은 상세 화면용 `data/s/{SYMBOL}.json` 도 이 스크립트가 만들어 둡니다.

### 9-2. ⭐ 종수 관심종목 탭 데이터

`scripts/watchlist.py` 가 `data/watchlist.json` 을 만듭니다. `fetch_stocks.py` 가 양자주 탭 다음에
자동으로 호출하므로 정기 갱신(평일 16:10·07:10 KST)마다 함께 갱신됩니다.

```bash
python3 scripts/watchlist.py            # 시세를 새로 받아 watchlist.json 갱신 (data/s/*.json 도 채움)
python3 scripts/watchlist.py --static   # 저장된 일봉만으로 다시 계산(네트워크 없음)
python3 tests/watchlist_smoke_test.py        # 관심종목 탭 화면 테스트 (스크린샷: screenshots/)
python3 tests/watchlist_admin_smoke_test.py  # 검색·추가·빼기 UI (서버 응답은 가짜로 주입)
```

- 종목 목록은 `scripts/watchlist.py` 의 `UNIVERSE` 에서 고칩니다.
  한 줄 추가하면 다음 갱신부터 탭에 카드가 하나 늘어납니다 (`note: "테마 메모"`, `pick: "추천 사유 한 줄"`).
  **`holding` 은 여기서 정하지 않습니다(항상 false)** — 보유는 오라클 `auto-control` 이 토스 계좌를 읽어 표시하고,
  전량 매도하면 자동으로 빠집니다(아래 9-2 참고).
- `pick` 은 카드의 **추천 사유 한 줄**(예: `GILD` "12/23 FDA 모멘텀 · 배당")로, 없으면 그 줄을 그리지 않습니다.
- **직접 넣고 빼기 (2026-12-10)**: 탭 위 검색창에서 한글 이름·6자리 코드·미국 티커로 찾아 `+ 추가`,
  카드 오른쪽 `×`(두 번 눌러 확인)로 뺍니다. 구글 로그인(`jungjs1981@gmail.com`) 상태에서만 저장되고,
  로그인하지 않으면 기본 12종목을 읽기 전용으로 보여 주며 누를 때 로그인을 안내합니다.
  - 화면: `public/assets/js/watchlist-admin.js` (`watchlist.js` 가 그리는 카드에 `×` 를 붙이고, 로그인하면 서버 목록으로 다시 그립니다)
  - 서버(오라클 `129.203.185.156` `/opt/auto-control`):
    `GET /api/watchlist` · `GET /api/watchlist-search?q=` · `POST /api/watchlist/add` · `POST /api/watchlist/remove`
    (모두 Firebase ID 토큰 + `jungjs1981@gmail.com` 검증, 저장 파일 `state/custom_watchlist.json`)
  - `state/custom_watchlist.json` = `added`(직접 넣은 종목) · `removed`(기본 목록에서 뺀 심볼) · `cache`(계산한 지표).
    기본 목록은 배포된 `data/watchlist.json` 을 읽어(5분 캐시) 합치므로, `UNIVERSE` 를 고쳐 푸시해도 그대로 이어집니다.
  - 지표는 `scripts/quantum.py`·`watchlist.py` 와 같은 규칙(MA5/20/60, RSI14, 1차 예상 저점 MA20, 2차 바닥 6개월 최저,
    상태 배지, 6개월 스파크라인, 2년 저점 승률)을 서버가 Yahoo 일봉(2년)으로 계산합니다.
  - **💼 토스 보유 자동 편입 (2026-12-10)**: `watchlist_store.py` 가 `TossHoldings.snapshot()` 을 읽어
    보유 종목(양자주 탭 6종목 `IONQ·RGTI·QUBT·QTEX·ARQQ·LAES` 제외)을 `💼 보유 종목`에 합칩니다.
    이미 목록에 있는 종목은 카드 하나만 남기고 `보유·토스` 배지 + 내 평단·수량·평가손익을 붙이며,
    없는 종목은 같은 카드 모양(지지선·스파크·2년 승률)으로 새로 만듭니다. 토스 심볼(`218410`)은 네이버 자동완성으로
    `218410.KQ` 처럼 맞춰 `state["tossSymbols"]` 에, 지표는 `state["tossCache"]`(10분)에 둡니다.
    전량 매도하면 다음 조회부터 빠지고, 로그인하지 않은 화면(정적 `data/watchlist.json`)에는 나오지 않습니다.
    토스 API 가 실패하면 기존 목록을 그대로 보여 줍니다(`payload.toss.available = false`).
    - 테스트: 사이트 `tests/watchlist_toss_smoke_test.py` 24개, 서버 `tests/test_watchlist.py` 의 `TossMergeTests` 11개.
  - 테스트: `tests/watchlist_admin_smoke_test.py` (로그인 전후·검색·추가·빼기·되돌리기·390px),
    서버 `python3 -m unittest discover -s /opt/auto-control/tests` (전체 222개, `test_watchlist.py` 43개 포함)
  2026-12-10 추가한 미국 바이오 4종목은 `VRTX`(추천 1순위·안정형 눌림목)·`GILD`(12/23 FDA 모멘텀·배당)·
  `LLY`(비만약 대장주·눌림목)·`CORT`(고위험·12/17 FDA 결정)로 `group: "us"`(달러 표기)입니다.
- 카드 계산은 양자주 탭과 같은 함수(`quantum.compute_item`)를 써서 두 탭의 지지선 기준이 같고,
  스파크라인만 최근 6개월(약 126거래일)로 깁니다.

### 9-3. 💼 한투 보유 종목 (메인 주식 탭 최상단·보유 필터)

메인 `주식` 탭은 한투 스윙 봇 두 개가 지금 들고 있는 종목을 **항상 맨 위**에 `보유` 배지로 보여 주고,
`💼 보유` 필터로 그것만 모아 볼 수 있습니다. 값은 봇 장부를 읽기만 하므로 주문과 무관합니다.

- 서버: 오라클 `auto-control` 의 `GET /api/kis-holdings` (Firebase ID 토큰 + `jungjs1981@gmail.com` 검증).
  `/opt/kis-signal-trader/state/book.json` · `/opt/kis-us-signal-trader/state/book.json` 의 `positions` 에서
  심볼·종목명·수량·평단·현재가·수익률을 돌려줍니다(파일 경로는 `CONTROL_KIS_BOOK`·`CONTROL_KIS_US_BOOK`).
- 화면: `assets/js/holdings.js` 가 `/auto` 와 같은 Firebase 세션을 이어 받아 60초마다 새로 읽고,
  `app.js` 가 목록·필터·정렬에 연결합니다. 로그인하지 않았으면 아무 요청도 보내지 않고 기존 화면 그대로이며,
  `💼 보유` 를 누르면 구글 로그인을 안내합니다. 보유 목록은 브라우저 저장소에 남기지 않습니다.
- 테스트: `python3 tests/holdings_smoke_test.py` (서버 응답은 테스트 주입, 실제 계정·API는 쓰지 않음)

### 9-4. 📱 모바일 글자 크기 (2026-12-09)

폰에서 글자가 작아 안 보인다는 요청으로, 모바일(≤860px) 글자를 네이버 앱 날씨·코스피 카드 수준으로 올렸습니다.
기준은 **주요 숫자·종목명 18~20px, 보조(등락률·평단·필터·탭·버튼) 13~15px, 작은 배지 11.5~12.5px** 입니다.

| 자리 | 데스크톱 | 폰(≤560px) |
| --- | --- | --- |
| 목록 카드 종목명 / 현재가 | 13.5px / 16px | 18.5px / 21px |
| 목록 카드 등락률 / 평단 줄 | 12px / 10.5px | 14.5px / 13px |
| 상세 종목명 / 현재가 | 25px / 30px | 24px / 29px |
| 상세 지표 이름 / 값 | 11px / 16px | 13px / 20px |
| 필터·정렬·탭·툴 버튼 | 11.5~13px | 13~13.5px |
| 배지(보유·시장·신호·스윙) | 9.5~11.5px | 11.5~12.5px |
| `/auto` 봇 이름 / 상태 배지 | 15px / 10.5px | 17px / 12px |
| `/auto` 토스 예정가 / 단계 | 11px / 11.5px | 14.5px / 13.5px |

- 스타일은 `assets/css/styles.css`·`auto.css` 끝의 `📱 모바일 가독성` 블록에 모아 두었습니다(861px 이상은 기존 그대로).
- 글자가 커져 2열 카드가 좁아지므로 **≤560px 는 1열**, 561~860px 는 2열, 861px 이상은 기존 다열입니다.
- 토스 예정가처럼 소수 4자리 가격(`$31.0775`)이 긴 값은 예정가를 아랫줄 전체 폭으로 내려 잘리지 않게 했고,
  이 때문에 토스 카드가 조금 높아져 5번째 종목은 살짝 스크롤해야 보입니다.
- 차트 축 글자도 폰에서 12px(가격축 폭 88px)로 키웠습니다(`assets/js/charts.js`).
- 검사: `python3 tests/typography_check.py` — 390px 전 탭의 실제 `getComputedStyle().fontSize`, 가로 넘침 0,
  1440px 데스크톱이 예전 크기·다열 그대로인지까지 확인합니다.

### 9-5. 📋 종목 분석 카드 (스윙 추천 · 한투 보유 · ⭐ 관심종목 · ⚛️ 양자주)

종목 상세의 **📋 종목 분석** 카드가 **무슨 회사 / 최근 재료·이슈 / 실적·재무 / 주의할 리스크** 네 항목과
최근 뉴스 링크를 보여 줍니다. 코인은 대상이 아니고, 아래 네 묶음을 분석합니다.

- **대상**: `index.json` 의 `swing` 추천 전체 + `watchlist.json` 종목 + 한투 보유 종목
  (`scripts/analyze_stocks.py` 의 `HOLDINGS`, 또는 `public/data/holdings.json` 의 `{"symbols": [...]}`)
  + `quantum.json` 의 **⚛️ 양자주 14종목**. 어느 탭에서 카드를 눌러도 같은 상세 화면·같은 분석 카드가 뜨고,
  카드 우측 상단 태그로 `⭐ 관심종목`·`⚛️ 양자주`·`💼 보유`·`🔥 단기 스윙` 중 어디서 온 종목인지 보입니다.
- **소스**(전부 무료·공개, 유료 LLM 없음)
  - 회사 소개: 한국어 위키백과(없으면 영어 위키/야후 파이낸스 사업 요약)
  - 뉴스: 국내=네이버 증권 종목 뉴스(회사명이 제목·본문에 있는 기사만) + 구글 뉴스 RSS,
    미국=구글 뉴스 RSS(티커·회사명이 제목에 있는 기사만)
  - 재무: 국내=네이버 증권 연간 재무(확정치), 미국=야후 파이낸스 TTM
  - 리스크: 적자·고PER(35배↑)·고부채(200%↑)·RSI 70↑/30↓·5/20/60일선 역배열·52주 고점 대비 -20% 이하 등
    **조회된 데이터에서 확인되는 것만** 적고, 없으면 "두드러지는 경고 신호 없음" 한 줄을 둡니다.
- **글자 크기**(2026-12-10): 본문을 카드의 숫자(현재가·지표) 수준으로 키웠습니다 — 폰(≤860px) 본문 **18px**·
  목록/뉴스 16.5~17px·출처 14px, 데스크톱 본문 **16px**·목록 16px·뉴스 15.5px, 줄간격 1.55~1.62.
- **원칙**: 조회되지 않은 수치는 채우지 않고 줄을 빼거나 `-` 로 둡니다. `analysis.json` 과 항목별
  `updatedAt` 에 만든 시각을 남깁니다(화면 카드 우측 상단).

```bash
python3 scripts/analyze_stocks.py              # 전체 분석 갱신 (네트워크)
python3 scripts/analyze_stocks.py --only WMB 034020.KS
python3 scripts/analyze_stocks.py --static      # 저장된 일봉·기존 분석만으로 리스크 재계산
python3 tests/analysis_smoke_test.py            # 스키마 + 390px 화면(4항목·뉴스 링크·글자 크기)
```

- `scripts/fetch_stocks.py` 가 관심종목 갱신 뒤 `analyze_stocks.py` 를 자동 호출하므로,
  기존 워크플로(평일 16:10·07:10 KST)의 `git add public/data` 커밋·배포에 `analysis.json` 이 함께 실립니다.
  워크플로 파일(`.github/workflows/`)은 건드리지 않습니다.
- 보유 종목이 바뀌면 `scripts/analyze_stocks.py` 의 `HOLDINGS` 목록(심볼·메모·`tag`: `holding`=보유 / `recent`=최근 보유)만
  고치면 됩니다. `public/data/holdings.json` 에 `{"symbols": ["WMB", "011200.KS"]}` 를 두면 그 목록이 우선합니다.
- `firebase.json` 에 `data/analysis.json` 5분 캐시 헤더를 추가했습니다. 프런트(JS/CSS)를 고치면 `?v=` 값을 올립니다.

### 9-6. 💼 코인 보유 종목 (코인 탭 최상단·보유 필터)

코인 탭도 주식 탭과 같은 방식으로, 빗썸·업비트 스윙 봇이 지금 들고 있는 코인을 **항상 맨 위**에
`보유` 배지와 거래소·평단으로 보여 주고, `💼 보유 N` 필터로 그것만 모아 봅니다.

- 서버: 오라클 `auto-control` 의 `GET /api/coin-holdings` (Firebase ID 토큰 + `jungjs1981@gmail.com` 검증).
  `/opt/bithumb-trader/bot/state/book.json` · `/opt/upbit-trader/bot/state/book.json` 의 `positions` 를 읽고,
  `book.json` 이 없으면 같은 봇의 `swing_state.json` 으로 자동 대체합니다(경로는 `CONTROL_BITHUMB_BOOK`·
  `CONTROL_BITHUMB_STATE`·`CONTROL_UPBIT_*`). 빗썸 AI 봇(`/opt/bithumb-ai-tracker/state/trader_state.json`)은
  보유가 있을 때만 참고용으로 함께 실립니다.
- 응답 항목: `symbol`·`market`(사이트와 같은 `KRW-BTC`)·`name`·`exchange_label`(빗썸/업비트)·`qty`·
  `entry_price`·`last_price`·`return_pct`·`strategy`(단기/중기)·`bot_label`·`entry_time`.
  한 거래소 장부를 못 읽어도 다른 쪽은 그대로 돌려주고 `errors`·`books` 에 남깁니다.
- 화면: `assets/js/holdings.js` 의 `window.CoinHoldings` 가 60초마다 다시 읽고,
  `coinview.js` 가 목록(최상단 고정·`보유` 배지·`빗썸/업비트 평단` 줄)·`💼 보유` 필터·상세 맨 위
  `💼 보유 중` 카드(거래소·수량·평단·단기/중기·수익률)에 연결합니다. 로그인하지 않았거나 불러오지 못하면
  아무것도 표시하지 않고 기존 화면 그대로이며, `💼 보유` 를 누르면 구글 로그인을 안내합니다.
- 코인 목록(`coins.json`)에 없는 보유 코인도 `목록 밖` 표시로 맨 위에 나옵니다.
- 테스트: `python3 tests/coin_holdings_smoke_test.py` (서버 응답은 테스트 주입, 실제 계정·API는 쓰지 않음),
  서버는 `/opt/auto-control` 에서 `python3 -m unittest discover -s tests` (`test_coin_holdings.py`).

### 9-7. 💼 양자주 탭 내 보유 (토스증권 평단·평가손익, 2026-12-09)

⚛️ 양자주 탭은 로그인한 브라우저에서 **토스증권 실보유**의 평단·수량·평가손익을 카드에 붙여 보여 줍니다
(`quantum.json` 의 보유 표시는 스크립트 설정이고, 이 값은 계좌 실보유입니다).

- 서버: 오라클 `auto-control` 의 `GET /api/toss-holdings` (Firebase ID 토큰 + `jungjs1981@gmail.com` 검증).
  토스 Open API `/api/v1/holdings` 를 봇(`/opt/toss-trailing-bot`)과 같은 설정·같은 토큰 파일로 한 번만 조회하고,
  45초 메모리 캐시 · 실패 시 마지막 성공 응답(1시간) · 그것도 없으면 빈 목록으로 답합니다.
- 화면: `assets/js/holdings.js` 의 `window.TossHoldings` (60초마다 갱신, `?refresh=1` 로 즉시 갱신)
  - 양자주 카드: **내 평단 · 보유 수량 · 평가손익(금액·수익률)** — 수수료·세금 차감 후(`amountAfterCost`·`rateAfterCost`).
    수익은 상승색(빨강), 손실은 하락색(파랑), 숫자는 `tabular-nums`.
  - 탭 상단 요약 바(`#qTossBar`): 보유 양자주 합산 평가손익(달러)과 수익률, 원화 환산(서버가 주는 Yahoo USD/KRW 환율, 30분 캐시).
  - 종목 상세(`#stock=SYMBOL`): `#tossHoldCard` — 수량·내 평단·평가금액·평가손익·수익률·오늘 손익.
    `034020.KS` 같은 국내 표기는 토스의 `034020` 과 같은 종목으로 묶습니다.
- 비로그인·오류 시에는 아무것도 그리지 않고 기존 화면 그대로이며, 보유 목록은 브라우저 저장소에 남기지 않습니다.
- 토스에만 있고 `quantum.json` 에 없는 종목(예: 두산에너빌리티)은 양자주 탭에 나타나지 않습니다(종목 상세에서만 보입니다).
- 확인: `python3 tests/quantum_holdings_smoke_test.py` (모의 응답 주입, 48개 검사 — 평단·수량·수익률·색·상세 카드·390px 넘침 0),
  서버는 `test_toss_holdings.py` 17개.

### 9-8. ⚙️ /auto 전체 봇 세부 수치 설정 (2026-12-10)

`/auto` 의 **⚙️ 전체 봇 세부 수치 설정** 묶음(봇 목록 아래 접이식)에서 6개 봇이 쓰는 전략 수치를
폰에서 직접 바꿉니다 — "딱 손절선만 말고 수정 가능한 수치는 전체적으로" 요청으로 만들었습니다.

- 묶음을 펼치면 봇 카드가 순서대로: 🇰🇷 한투 국내 스윙 · 🇺🇸 한투 미국 스윙 · 📱 토스 · 🤖 빗썸 AI ·
  🪙 빗썸 코인 스윙 · 🪙 업비트 코인 스윙 (24·24·11·12·11·11 = 합계 93개 항목).
- 봇을 펼치면 묶음별 항목 — 항목마다 **한글 이름 · 안전 범위 · 단위(%·원·$·개·점·일·시간·초)** 와
  한 줄 설명이 붙습니다.
  - 한투: 매수 지정가 할인·미체결 취소 / 최대 종목 수·합산 종목 수·종목당 최대·최소 금액·재진입 대기 /
    단기·중기(손절·트레일링 시작·하락폭·본전 무장·보호선·최대 보유일) / 진입 필터(최소 종합점수·신호 승률·당일 급등·진입 여유)
  - 토스: 직접 산 종목(손절·본전 무장·본전 보호선·트레일링 시작·트레일링 하락폭) / 봇 관리 종목(비상 손절·추세 이탈 확인) / **양자주 자동 재매수(켜기·끄기 스위치·1회 재매수 비율)** / 저점 반등 자동매수(반등 기준·상한 제한)
  - 빗썸 AI: 1건 매수·하루 건수·하루 매수·손실 한도·손절 N회 중단 / 청산(손절·트레일링·본전·보유·재진입) / 급등 제외
  - 코인 스윙: 종목당 금액·최대 종목 수·진입 여유·급등 제외·재진입 대기 / 단기·중기(손절·트레일링·본전·보유시간)
- 저장은 봇별 **저장** 버튼 → `POST /api/bot-configs`(Firebase 인증). 서버가 항목·범위를 검사하고
  `.env` 의 해당 줄만 원자 교체(`.env.bak-botconfig` 백업). 봇이 **실행 중**이면 확인을 한 번 받고
  재시작해 바로 반영, 꺼져 있으면 다음 기동 때 반영됩니다(`applied`·`message`).
- 손절처럼 늘 음수인 값은 양수로 넣어도 잃는 크기로 맞추고(4.5 → -4.5), `.env` 에는 봇이 비교하는
  **양수 비율(0.045)** 로만 씁니다. 반대로 오르는 값(트레일링·본전·필터)은 음수로 넣어도 크기로 저장합니다.
- **안드로이드 숫자 키보드에는 `-` 키가 없습니다**(2026-12-10 제보 — 손절 칸을 못 고침). 그래서
  음수 범위 칸(`min < 0` — 손절·비상 손절·매수 지정가 할인·오프셋)은 ① 숫자 키패드(`type="text"` +
  `inputmode="decimal"`, `-`·`.`·전각 `−` 허용) ② 입력칸 안 작은 **`±` 버튼** ③ 음수 전용 칸
  (`max <= 0`)은 **양수로 쳐도 포커스 아웃·저장 때 부호를 -로 맞춤**(`8` → `-8`, `4.5` → `-4.5`, `0` 은 그대로)
  으로 처리합니다. 그 정규화된 값으로 범위를 검사하므로 예전처럼 "안내된 범위를 벗어났습니다"로 막히지 않고,
  저장 본문에는 `-8` 이 그대로 실립니다. 범위를 넘는 크기(손절에 `20`)는 정규화 후에도 막고, 그때 토스트에
  범위를 같이 보여 줍니다.
- 코인 스윙 손절·트레일링·본전·보유시간은 원래 `bot/swing_core.py` 상수였는데, `bot/.env`
  (`SWING_SHORT_STOP_PCT` 등)로 덮어쓸 수 있게 연결했습니다(값이 없으면 예전 기본값 그대로).
- 켜기/끄기 항목(`kind="bool"`)은 숫자 칸 대신 **미끄럼 스위치**로 그립니다 — 끄면 회색·왼쪽, 켜면 강조색·오른쪽,
  옆에 `켜짐`/`꺼짐`을 글로 같이 써서 색만으로 판단하지 않게 했습니다. 지금은 📱 토스 → **양자주 자동 재매수** →
  `자동 재매수`(`TOSS_REBOUND_ENABLED`, `.env` `true`/`false`) 하나이고, 저장하면 참·거짓이 그대로
  `POST /api/bot-configs` 본문에 실립니다. 옆의 `1회 재매수 비율`(`TOSS_REENTRY_STAGE_RATIO`, 5% ~ 50%)
  은 A(바닥 반등)·B(20선 돌파) 각각 매도 회수금의 이 비율만큼 다시 사는 값입니다.
- 10초 자동 갱신이 입력 중인 칸을 지우지 않도록, 설정 칸에 커서가 있으면 다시 그리지 않습니다.
- 기존 `매수 지정가 설정`·`손절 설정` 카드 칸은 이 묶음으로 합쳤습니다(같은 값을 두 곳에서 고치지 않게).
  서버의 `GET/POST /api/kis-order-config` · `/api/kis-stop-config` 는 하위 호환으로 그대로 남겨 두었습니다.
- 검사: `python3 tests/auto_mobile_check.py`(95개 — 묶음 접힘·6개 봇·24/11/12개 항목·값·범위·단위·저장 본문·
  범위 밖 차단·손절 칸 `±`·양수→음수 정규화·자동 재매수 스위치 켜기/끄기 저장·직접 매수 트레일링 카드·360/390 넘침 0), `python3 tests/typography_check.py`(129개),
  `python3 tests/ui_smoke_test.py`(149개 — `auto.js` 부호 정규화·캐시 버전 포함), `pytest`(104개), 서버 `/opt/auto-control` 전체 230개(신규 `test_bot_configs.py` 23개 포함).

### 9-9. 토스 직접 매수 종목 = 한투식 수익률 트레일링 (2026-12-10)

토스 앱에서 **직접 산 종목**(`state.json`의 `manual_symbols` — 지금은 `218410` RFHIC · `298380` 에이비엘바이오 ·
`000500` 가온전선)은 이평선(MA10·MA15·일봉 MA20) 매도 감시를 **전혀 타지 않고**, 한투 스윙 봇과 같은
**평단 대비 수익률 트레일링**만 씁니다. 봇이 관리하는 양자주(`IONQ`·`RGTI`·`QTEX` 등)는 기존 이평선 3단계 그대로입니다.

- 손절: 평단 -8% 도달 → 남은 정수주 전량 시장가.
- 본전 보호: 고점 수익률 +2% 도달로 무장 → 수익률이 +0.6% 이하로 내려오면 전량 매도.
- 트레일링 익절: 고점 수익률 +3% 도달로 무장 → 고점 대비 -1.5% 밀리면 전량 매도.
- 고점(`manual_peak_price`)·무장 여부는 `state.json`에 남기고, **추가 매수로 평단이 바뀌면 새 평단 기준으로 다시**
  계산합니다(평단이 올라 고점 수익률이 문턱 아래가 되면 무장 해제). 팔고(0주) 다시 사면 예전 고점을 버립니다.
- 정규장에서만 판정하고, 1주 미만 소수점·정찰병(`TOSS_KEEP_SHARES`)·매도 잠금/바닥 보호선은 그대로 존중합니다.
- 5개 값은 `/auto` ⚙️ 전체 봇 세부 수치 설정 → 📱 토스 → **직접 산 종목 (수익률 트레일링)** 에서 폰으로 바꿉니다
  (`TOSS_MANUAL_STOP_PCT` · `..._BREAKEVEN_ARM_PCT` · `..._BREAKEVEN_FLOOR_PCT` · `..._TRAILING_START_PCT` ·
  `..._TRAILING_DROP_PCT`). 예전 `TOSS_MANUAL_SELL_MIN_PROFIT_PCT` 는 하위 호환으로 `.env` 에만 남겼습니다.
- `/auto` 토스 종목 탭에서 직접 매수 종목은 보라색 **직접 매수 트레일링** 카드로 나오고, 1·2·3차 이평선 대신
  **손절 · 본전 보호 · 트레일링** 세 줄(발동가·현재가 대비 거리·발동 시 "시장가 전량")을 보여 줍니다.
- 검사: 봇 `pytest` 245개(직접 매수 트레일링 36개), 서버 `test_toss_positions.py` 18개(직접 매수 카드 6개).

### 9-10. ⚛️ /auto 토스 탭 — 양자주 저점 반등 매수 설정 (2026-12-11)

`/auto` → **📱 토스** 탭 아래 **⚛️ 양자주 저점 반등 매수** 섹션에서 봇의 1회 저점 반등 매수를
종목별로 폰에서 고칩니다. 목록은 늘 **7종목** — `IONQ` 아이온큐 · `RGTI` 리게티 컴퓨팅 ·
`ARQQ` 아킷 퀀텀 · `QUBT` 퀀텀 컴퓨팅 · `LAES` 실SQ · `QTEX` 큐트렉스 퀀텀 · **`QNT` 퀀티넘**(2026-12-11 추가, 기본 미설정).

- 카드마다 한글명·티커, 현재가·등락률, 상태 배지(`대기 중` / `최저가 추적 중` / `매수 완료` / `꺼짐` / `미설정`),
  **목표 저점($)**·**매수 금액($)** 입력, **저장** · **설정 지우기** · **다시 대기**(터치·최저가 기록이 있을 때) 버튼.
- **7종목 카드 모두에 켜기/끄기 스위치**(2026-12-11 사용자 요청) — 끄면 봇 감시에서만 빠지고
  입력해 둔 목표 저점·매수 금액은 `.env`(`TOSS_DIP_BUY_TARGETS`)에 그대로 남아 다시 켜면 그대로 돌아옵니다
  (꺼진 목록은 `TOSS_DIP_BUY_PAUSED`). 목표·금액이 없는 종목은 스위치가 꺼져 있고, 켜면
  "먼저 목표 저점과 매수 금액을 입력해 주세요" 안내가 뜹니다. 주문 접수·확인 중인 종목은 스위치가 잠깁니다.
- 봇의 동작 — 정규장에서 현재가가 목표 저점 이하로 닿으면 최저가를 추적하고,
  최저가 +3% 반등 & 목표가 +6% 이내일 때 정해진 금액만큼 **지정가 매수**(현재는 반등 확인가 **-1%** 눌림), 주문이 접수되면 잠금.
  지정가가 **300초** 넘게 미체결이면 주문을 취소하고 5분 뒤 다시 반등을 봅니다(부분 체결은 그 수량만 반영하고 잠금).
- 그 네 값은 `/auto` → **⚙️ 전체 봇 세부 수치 설정** → **📱 토스** → **저점 반등 자동매수** 에서 폰으로 바꿉니다 —
  `반등 매수 기준`(3%) · `상한 초과 제한`(6%) · `저점 매수 지정가 오프셋`(-5% ~ +0.5%, 음수=눌림·+0.5%=즉시 체결) · `미체결 취소`(60~1800초).
  카드 아래 안내에도 현재 `지정가 -1% · 미체결 300초 취소`가 함께 보입니다.
- 저장은 오라클 `auto-control` 의 `POST /api/toss/dip-buy/<심볼>` 이 `.env` 의 `TOSS_DIP_BUY_TARGETS`
  (`종목:목표저점:매수금액`) 줄만 원자 교체합니다. 봇이 실행 중이면 **잠시 멈췄다 다시 켜서** 바로 반영하고,
  꺼져 있으면 다음 기동 때 반영됩니다(화면 문구로 어느 쪽인지 알려 줍니다).
- **목표가를 바꾸면** 이미 `touched` 였던 종목은 터치·최저가를 지워 새 목표가로 다시 봅니다.
  1회 매수가 끝난(잠금) 종목은 목표만 바뀌고, 다시 사려면 **다시 대기**를 누릅니다.
- 값이 없던 종목(예: `QNT`)은 **미설정**으로 뜨고 아무 주문도 하지 않습니다 — 목표가·금액을 넣고 저장하면 그때부터 동작합니다.
- 모바일: 390px·360px 가로 넘침 0, 종목명 18px·현재가 21px·배지·안내 13.5px·입력칸 18px·저장 버튼 15.5px.
- 검사: `python3 tests/auto_mobile_check.py`(134개 — 7카드·켜기/끄기 스위치 7개·끄면 목표보존·퀀티넘 미설정·저장 POST 본문·0 입력 차단·저점 지정가 오프셋 -1·넘침 0),
  `python3 tests/typography_check.py`(138개), 서버 `test_dip_buy_config.py` 35개 · `test_dip_buy_api.py` 10개,
  봇 `tests/test_dip_buy_qnt.py` 6개(퀀티넘 터치→반등→체결→3단계 감시, 다시 대기 뒤 재무장).

---

## 10. 라이선스

앱 코드는 자유롭게 사용하실 수 있습니다(MIT). 데이터는 각 제공처(Yahoo Finance, 네이버 증권)의
이용 약관을 따르며, 개인용·비상업적 사용을 전제로 합니다.
