/* ==========================================================================
   config.js — 배포 환경 설정
   --------------------------------------------------------------------------
   이 파일만 고치면 실시간 시세 경로를 바꿀 수 있습니다.

   [실시간 시세가 필요할 때]
   브라우저에서 Yahoo Finance를 직접 부르면 CORS로 막힙니다. 아래 proxyUrls 중
   하나가 동작하면 '실시간 새로고침'이 가능합니다. 현재는 개인용 Google Apps
   Script 프록시(stock-cors-proxy 웹 앱)를 첫 번째로 사용합니다.
   (허용 호스트: query1.finance.yahoo.com, m.stock.naver.com, api.stock.naver.com)

   Cloudflare Worker 예시(무료):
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
   → 배포 후 주소를 proxyUrls[0]에 넣으세요. (예: https://my-proxy.workers.dev/?url=)

   프록시가 없어도 앱은 GitHub Actions가 갱신한 public/data/stocks.json 으로
   완전히 동작합니다(지연 시세).
   ========================================================================== */
window.APP_CONFIG = {
  /** 데이터 파일 경로 (GitHub Actions가 주기적으로 갱신) */
  dataUrl: 'data/stocks.json',  /** 전체 종목 요약 목록 (검색·관심종목 표시용, 차트 제외) */
  indexUrl: 'data/index.json',
  /** 종목별 상세 파일이 있는 폴더 (data/s/SYMBOL.json) */
  symbolDir: 'data/s/',
  /** 종목 검색용 카탈로그(오프라인 자동완성) */
  catalogUrl: 'data/catalog.json',

  /** 양자주 전용 탭 데이터 (scripts/quantum.py — 보유 6 + 관련주 4종목 지지선 현황) */
  quantumDataUrl: 'data/quantum.json',

  /** ⭐ 종수 관심종목 전용 탭 데이터 (scripts/watchlist.py — 직접 고른 종목 지지선 현황) */
  watchlistDataUrl: 'data/watchlist.json',

  /** 실시간 시세 조회용 프록시 ({url} 자리에 인코딩된 원본 URL이 들어갑니다) */
  proxyUrls: [
    // 개인용 Google Apps Script 프록시 (stock-cors-proxy 웹 앱) — Yahoo/네이버 JSON 전달
    'https://script.google.com/macros/s/AKfycbzvTu_4ubOY4-kqjX23moTPw4njqM8ZNSFSypWi1H8cERACIsV_wWfZ-yWFbAEYqWTN/exec?url={url}',
    'https://api.allorigins.win/raw?url={url}',
    'https://api.codetabs.com/v1/proxy?quest={url}',
  ],

  /** 프록시 없이 직접 호출도 시도할지 (Yahoo는 CORS 헤더를 보내지 않아 보통 실패합니다. 콘솔에 오류가 남습니다) */
  tryDirectFetch: false,
  /** 실시간 요청 타임아웃(ms) — 프록시들은 병렬로 동시에 시도합니다 */
  fetchTimeoutMs: 10000,
  /** 실시간 요청에 사용할 Yahoo 범위 */
  liveRange: '2y',

  /** 앱을 열 때 자동으로 실시간 시세를 시도할지 */
  autoRefreshOnLoad: false,

  /** 내장 데이터가 이 일수보다 오래되면 '오래된 데이터'로 표시 */
  staleDays: 4,

  /** 양자 관련주 15종목 (기본 관심종목에 포함되고, 한글 검색 '양자'에도 쓰입니다) */
  quantumSymbols: [
    'IONQ', 'RGTI', 'QBTS', 'QUBT', 'ARQQ', 'QTUM', 'IBM',
    '046970.KQ', '115500.KQ', '356680.KQ', '056360.KQ', '203650.KQ', '158430.KQ', '123010.KQ', '062970.KQ',
  ],

  /** 처음 방문했을 때 기본 관심종목 (기본 5 + 양자 15 = 20종목) */
  defaultWatchlist: [
    '005930.KS', '000660.KS', 'AAPL', 'NVDA', 'TSLA',
    'IONQ', 'RGTI', 'QBTS', 'QUBT', 'ARQQ', 'QTUM', 'IBM',
    '046970.KQ', '115500.KQ', '356680.KQ', '056360.KQ', '203650.KQ', '158430.KQ', '123010.KQ', '062970.KQ',
  ],

  /** 기존 관심종목(localStorage)에 양자 15종목을 1회만 병합하기 위한 플래그 키 */
  watchlistMigrationKey: 'jungjs_quantum_v1_merged',

  /** 종목 한글 별칭 — 검색어가 이 이름과 맞으면 해당 종목을 보여줍니다. */
  searchAliases: {
    IONQ: ['아이온큐', '아이온Q'],
    RGTI: ['리게티', '리게티컴퓨팅'],
    QBTS: ['디웨이브', '디웨이브퀀텀'],
    QUBT: ['퀀텀컴퓨팅', '퀀텀컴퓨팅인크'],
    ARQQ: ['아킷', '아킷퀀텀', '아르킷', '아르킷퀀텀'],
    QTEX: ['큐트렉스', 'Q트렉스', '큐텍스'],
    LAES: ['실SQ', '실스크', '실에스큐', 'SEALSQ'],
    HON: ['허니웰', '허니웰인터내셔널'],
    QTUM: ['디파이언스', '디파이언스퀀텀', '디파이언스 양자', '디파이언스 양자ETF', '양자ETF'],
    IBM: ['아이비엠'],
    '046970.KQ': ['우리로'],
    '115500.KQ': ['케이씨에스', 'KCS'],
    '356680.KQ': ['엑스게이트'],
    '056360.KQ': ['코위버'],
    '203650.KQ': ['드림시큐리티'],
    '158430.KQ': ['아톤'],
    '123010.KQ': ['엠에스디아이', 'MSDI'],
    '062970.KQ': ['한국첨단소재'],
    '017670.KS': ['에스케이텔레콤', 'SKT'],
    '030200.KS': ['케이티'],
    '034020.KS': ['두산에너빌', '두산에너빌리티', '두빌'],
    '087010.KQ': ['펩트론', '펩트론주식'],
    GOOGL: ['구글', '알파벳'],
  },

  /** 키워드 검색 — 검색어가 키와 같으면 연결된 종목을 모두 보여줍니다. */
  searchKeywords: {
    '양자': [
      'IONQ', 'RGTI', 'QBTS', 'QUBT', 'ARQQ', 'QTEX', 'LAES', 'HON', 'QTUM', 'IBM',
      '046970.KQ', '115500.KQ', '356680.KQ', '056360.KQ', '203650.KQ', '158430.KQ', '123010.KQ', '062970.KQ',
      '017670.KS', '030200.KS', 'GOOGL', 'MSFT',
    ],
    '양자주': [
      'IONQ', 'RGTI', 'QBTS', 'QUBT', 'ARQQ', 'QTEX', 'LAES', 'HON', 'QTUM', 'IBM',
      '046970.KQ', '115500.KQ', '356680.KQ', '056360.KQ', '203650.KQ', '158430.KQ', '123010.KQ', '062970.KQ',
      '017670.KS', '030200.KS', 'GOOGL', 'MSFT',
    ],
    '양자컴퓨터': ['IONQ', 'RGTI', 'QBTS', 'QUBT', 'ARQQ', 'QTEX', 'LAES', 'QTUM', 'IBM', 'HON', 'GOOGL', 'MSFT'],
    '양자암호': ['046970.KQ', '115500.KQ', '356680.KQ', '056360.KQ', '203650.KQ', '158430.KQ', '123010.KQ', '062970.KQ'],
    '양자보안': ['046970.KQ', '115500.KQ', '356680.KQ', '056360.KQ', '203650.KQ', '158430.KQ', '123010.KQ', '062970.KQ'],
    '관심종목': ['034020.KS', '087010.KQ'],
    '종수': ['034020.KS', '087010.KQ'],
  },

  /** 메모 자동 저장 지연(ms) */
  memoDebounceMs: 600,

  /* ------------------------------------------------------------------------
     자동매매 관리 페이지(/auto) — Firebase 로그인 잠금 + 오라클 제어 API
     · firebaseAuth: Firebase 웹 앱 설정 (Google 로그인)
     · ownerEmail: 이 계정만 페이지와 API를 쓸 수 있습니다
     · controlApiBase: 오라클 VM 제어 API (HTTPS, Cloudflare 터널 주소 — 터널 재시작 시 바뀔 수 있음)
     ------------------------------------------------------------------------ */
  firebaseAuth: {
    apiKey: 'AIzaSyCf1vFb3jd6czBeCG5zivZijqw8yPeTk4I',
    authDomain: 'jungjs-stock.firebaseapp.com',
    projectId: 'jungjs-stock',
  },
  ownerEmail: 'jungjs1981@gmail.com',
  controlApiBase: 'https://inventory-wisconsin-sudden-coleman.trycloudflare.com',

  /* ------------------------------------------------------------------------
     코인 탭 — 빗썸·업비트 원화 공통 대형주
     빗썸 공개 API는 CORS(access-control-allow-origin: *)를 허용하므로
     브라우저에서 직접 부를 수 있습니다. 정적 스냅샷은 GitHub Actions가
     scripts/fetch_coins.py 로 만들어 두고, 새로고침은 빗썸 API를 직접 조회합니다.
     ------------------------------------------------------------------------ */
  /** 선별 코인(80~100개) 요약 + 검색용 전체 원화 마켓 목록 (data/coins.json) */
  coinDataUrl: 'data/coins.json',
  /** 종목별 상세(일봉) 파일 폴더 (data/c/BTC.json) */
  coinDetailDir: 'data/c/',
  /** 빗썸 공개 API 베이스 */
  coinApi: 'https://api.bithumb.com/v1',
  /** 목록에 보여줄 코인 수 상한 (coins.json 의 선별 코인 전체가 기본값) */
  coinTopCount: 100,
  /** 코인 탭 자동 갱신 주기(ms) */
  coinAutoRefreshMs: 30000,
  /** 변동성 돌파 기준가 계수 K (래리 윌리엄스) */
  coinVolatilityK: 0.5,
  /** 처음 코인 탭을 열 때 선택할 코인 */
  coinDefaultMarket: 'KRW-BTC',
  /** 실시간 일봉을 받아올 최대 일수 (빗썸 일봉은 200개씩 이어 받는다) */
  coinLiveDays: 760,

  /* ------------------------------------------------------------------------
     Firestore 연동 (선택)
     Firebase 프로젝트를 만든 뒤 아래 값을 채우고 index.html 에 SDK를 추가하면
     여러 기기에서 관심종목/메모를 동기화할 수 있습니다. 자세한 절차는 README.md
     의 'Firestore 연동(선택)' 참고. 값을 비워 두면 localStorage만 사용합니다.
     ------------------------------------------------------------------------ */
  firebase: {
    enabled: false,
    config: {
      apiKey: '',
      authDomain: '',
      projectId: '',
      storageBucket: '',
      messagingSenderId: '',
      appId: '',
    },
  },
};
