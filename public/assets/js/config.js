/* ==========================================================================
   config.js — 배포 환경 설정
   --------------------------------------------------------------------------
   이 파일만 고치면 실시간 시세 경로를 바꿀 수 있습니다.

   [실시간 시세가 필요할 때]
   브라우저에서 Yahoo Finance를 직접 부르면 CORS로 막힙니다. 아래 proxyUrls 중
   하나가 동작하면 '실시간 새로고침'이 가능합니다. 운영 환경에서는 직접 만든
   Cloudflare Worker(무료 플랜)를 proxyUrls 맨 앞에 두는 것을 권장합니다.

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
  dataUrl: 'data/stocks.json',
  /** 전체 종목 요약 목록 (검색·관심종목 표시용, 차트 제외) */
  indexUrl: 'data/index.json',
  /** 종목별 상세 파일이 있는 폴더 (data/s/SYMBOL.json) */
  symbolDir: 'data/s/',
  /** 종목 검색용 카탈로그(오프라인 자동완성) */
  catalogUrl: 'data/catalog.json',

  /** 실시간 시세 조회용 프록시 ({url} 자리에 인코딩된 원본 URL이 들어갑니다) */
  proxyUrls: [
    // 'https://<내 워커>.workers.dev/?url={url}',
    'https://api.allorigins.win/raw?url={url}',
    'https://api.codetabs.com/v1/proxy?quest={url}',
  ],

  /** 프록시 없이 직접 호출도 시도할지 (Yahoo는 CORS 헤더를 보내지 않아 보통 실패합니다. 콘솔에 오류가 남습니다) */
  tryDirectFetch: false,
  /** 실시간 요청 타임아웃(ms) — 프록시들은 병렬로 동시에 시도합니다 */
  fetchTimeoutMs: 6000,
  /** 실시간 요청에 사용할 Yahoo 범위 */
  liveRange: '2y',

  /** 앱을 열 때 자동으로 실시간 시세를 시도할지 */
  autoRefreshOnLoad: false,

  /** 내장 데이터가 이 일수보다 오래되면 '오래된 데이터'로 표시 */
  staleDays: 4,

  /** 처음 방문했을 때 기본 관심종목 */
  defaultWatchlist: ['005930.KS', '000660.KS', 'AAPL', 'NVDA', 'TSLA'],

  /** 메모 자동 저장 지연(ms) */
  memoDebounceMs: 600,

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
