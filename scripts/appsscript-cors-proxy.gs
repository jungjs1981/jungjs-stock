/**
 * stock-cors-proxy - 개인용 CORS 프록시 (Google Apps Script 웹 앱)
 * 허용한 호스트의 JSON만 그대로 돌려줍니다. (Yahoo Finance / 네이버 증권)
 * 사용: https://script.google.com/macros/s/<배포ID>/exec?url=<encodeURIComponent(원본URL)>
 */

var ALLOWED_PREFIXES = [
  'https://query1.finance.yahoo.com/',
  'https://m.stock.naver.com/',
  'https://api.stock.naver.com/'
];

function doGet(e) {
  var params = (e && e.parameter) || {};
  var url = params.url;
  if (!url) {
    return jsonOut({ error: 'url 파라미터가 필요합니다.' });
  }
  url = String(url);
  if (!isAllowed(url)) {
    return jsonOut({ error: '허용되지 않은 URL입니다.', url: url });
  }
  try {
    var res = UrlFetchApp.fetch(url, {
      muteHttpExceptions: true,
      followRedirects: true,
      headers: { 'User-Agent': 'Mozilla/5.0' }
    });
    var code = res.getResponseCode();
    var body = res.getContentText();
    if (code !== 200) {
      return jsonOut({ error: 'upstream HTTP ' + code, body: body.slice(0, 300) });
    }
    return ContentService.createTextOutput(body)
      .setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return jsonOut({ error: 'fetch 실패: ' + String(err) });
  }
}

function isAllowed(url) {
  for (var i = 0; i < ALLOWED_PREFIXES.length; i++) {
    if (url.indexOf(ALLOWED_PREFIXES[i]) === 0) return true;
  }
  return false;
}

function jsonOut(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
