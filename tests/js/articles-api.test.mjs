// GNS-20261103-f71：GET /api/weeks 與 /api/tags 要算到每一篇文章。PostgREST 單次回傳有上限，超過的列不報錯就讀不到。
// import 的是真正出貨的 Worker，走它的 default.fetch；換掉的只有對外的 fetch（假的 PostgREST），不打網路。
import test from 'node:test';
import assert from 'node:assert/strict';
import worker from '../../workers/api/src/index.js';

const ENV = { SUPABASE_URL: 'https://supabase.test', SUPABASE_SERVICE_ROLE_KEY: 'fake-not-a-real-key' };
const realFetch = globalThis.fetch;
test.afterEach(() => { globalThis.fetch = realFetch; });

const reply = (body, status = 200) => new Response(JSON.stringify(body), { status });
const HIGH = { importance: '高' };

/** articles 的一列：只有這兩個端點用到的欄位，加上排序用的 id。 */
function article(id, week_id, over = {}) {
  return { id, week_id, content_type: 'traffic', analysis: { importance: '中' }, ...over };
}

/** 假的 PostgREST：每次最多回 cap 列、照 order 排；order 分不出先後的列，第偶數次讀取時順序倒過來；failAt 是第幾次讀取回 503。 */
// arriving 是第一次讀取之後才寫進來的一列。
function fakeArticles(rows, { cap = 1000, failAt = null, arriving = null } = {}) {
  const reads = [], offsets = new Set();
  globalThis.fetch = async input => {
    const url = new URL(input);
    reads.push(url);
    if (arriving && reads.length === 2) rows = [...rows, arriving];
    if (url.origin + url.pathname !== ENV.SUPABASE_URL + '/rest/v1/articles') return reply({ message: 'no such table' }, 404);
    if (reads.length === failAt) return reply({ message: 'upstream down' }, 503);
    const q = url.searchParams;
    const type = q.get('content_type');
    const keys = (q.get('order') || '').split(',').filter(Boolean).map(k => k.split('.'));
    const byOrder = (a, b) => {
      for (const [col, dir] of keys) if (a[col] !== b[col]) return (a[col] < b[col] ? -1 : 1) * (dir === 'desc' ? -1 : 1);
      return 0;
    };
    let out = rows.filter(r => !type || type === 'eq.' + r.content_type);
    if (reads.length % 2 === 0) out.reverse();
    out.sort(byOrder);
    const offset = Number(q.get('offset') || 0);
    // 同一個 offset 讀第二次＝頁碼沒有前進：丟錯讓測試紅，不然逐頁讀的迴圈會卡死。
    if (offsets.has(offset)) throw new Error('offset=' + offset + ' 讀了兩次');
    offsets.add(offset);
    const limit = Math.min(Number(q.get('limit') || cap), cap);
    const cols = (q.get('select') || '*').split(',');
    const pick = r => (cols[0] === '*' ? r : Object.fromEntries(cols.map(c => [c, r[c]])));
    return reply(out.slice(offset, offset + limit).map(pick));
  };
  return reads;
}

const getFrom = (path, query = '?content_type=traffic') => worker.fetch(new Request('https://api.test/api/' + path + query), ENV);
const get = query => getFrom('weeks', query);

/** 正常回應的清單；先斷言狀態碼，失敗時紅的是狀態碼，不是讀錯誤物件的欄位。 */
async function getWeeks(query) {
  const res = await get(query);
  assert.equal(res.status, 200);
  return res.json();
}

test('每週一列：篇數、重要度是高的篇數，新的週在前，別的網域讀得到', async () => {
  fakeArticles([
    article(1, '2026-W44'), article(2, '2026-W45', { analysis: HIGH }), article(3, '2026-W43', { analysis: null }),
    article(4, '2026-W45'), article(5, '2026-W43', { analysis: HIGH }), article(6, '2026-W43', { analysis: HIGH }),
  ]);
  const res = await get();
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('Access-Control-Allow-Origin'), '*');
  assert.deepEqual(await res.json(), [
    { week_id: '2026-W45', article_count: 2, high_count: 1 },
    { week_id: '2026-W44', article_count: 1, high_count: 0 },
    { week_id: '2026-W43', article_count: 3, high_count: 2 },
  ]);
});

/** total 列分成每週 perWeek 列；每週 id 最小的 highPerWeek 列是高。回傳列與照定義直接算出來的預期清單。 */
function manyWeeks(total, perWeek, highPerWeek) {
  const week = i => '2026-W' + String(10 + Math.floor(i / perWeek)).padStart(2, '0');
  const rows = Array.from({ length: total }, (_, i) => article(i + 1, week(i), i % perWeek < highPerWeek ? { analysis: HIGH } : {}));
  const expected = [];
  for (let start = 0; start < total; start += perWeek) {
    const size = Math.min(perWeek, total - start);
    expected.unshift({ week_id: week(start), article_count: size, high_count: Math.min(highPerWeek, size) });
  }
  return { rows, expected };
}

// cap 400：伺服器的單次上限比 1000 小時，回來的每一頁都「短」，不能把短頁當成最後一頁。
// 每週 115 列，頁的邊界落在一週的中間：那一週的列分在兩頁，只照週排序時兩頁各自的順序不保證一樣。
for (const [total, cap] of [[2300, 1000], [1000, 1000], [1001, 1000], [900, 400]]) {
  test('列出每一週：' + total + ' 列、單次最多回 ' + cap + ' 列時，每週的篇數與高的篇數都對', async () => {
    const { rows, expected } = manyWeeks(total, 115, 10);
    fakeArticles(rows, { cap });
    const weeks = await getWeeks();
    assert.equal(weeks.reduce((sum, w) => sum + w.article_count, 0), total);
    assert.deepEqual(weeks, expected);
  });
}

test('content_type 的篩選每一頁都帶著：別的類別的文章不算進來', async () => {
  const rows = Array.from({ length: 9 }, (_, i) => article(i + 1, '2026-W4' + (i % 3), { content_type: i % 2 ? 'ffxiv' : 'traffic' }));
  const reads = fakeArticles(rows, { cap: 2 });
  assert.deepEqual(await getWeeks('?content_type=ffxiv'), [
    { week_id: '2026-W42', article_count: 1, high_count: 0 },
    { week_id: '2026-W41', article_count: 2, high_count: 0 },
    { week_id: '2026-W40', article_count: 1, high_count: 0 },
  ]);
  assert.ok(reads.length > 1, '要讀不只一頁，這條才測得到後面幾頁');
  assert.deepEqual([...new Set(reads.map(u => u.searchParams.get('content_type')))], ['eq.ffxiv']);
});

test('沒有文章：200 與空清單', async () => {
  fakeArticles([]);
  assert.deepEqual(await getWeeks(), []);
});

for (const failAt of [1, 2]) {
  test('Supabase 第 ' + failAt + ' 次讀取失敗：回 500 與原因，不回只有一半的清單', async () => {
    fakeArticles(manyWeeks(1500, 115, 10).rows, { failAt });
    const res = await get();
    const body = await res.json();
    assert.equal(res.status, 500);
    assert.match(body.error, /503/);
    assert.ok(!Array.isArray(body), '讀不到時不能回清單');
  });
}

/** /api/tags 正常回應的內容；先斷言狀態碼。 */
async function getTags(query) {
  const res = await getFrom('tags', query);
  assert.equal(res.status, 200);
  return res.json();
}
const tagged = (id, tags, over = {}) => article(id, '2026-W45', { analysis: { tags }, ...over });

test('/api/tags：每個標籤出現在幾篇文章；沒有標籤、標籤不是清單、空字串都不算', async () => {
  fakeArticles([
    tagged(1, ['職業', '活動']), tagged(2, ['職業', '']), tagged(3, '職業'),
    article(4, '2026-W45', { analysis: null }), article(5, '2026-W45'), tagged(6, ['活動']),
  ]);
  assert.deepEqual(await getTags(), { ai_tags: { 職業: 2, 活動: 2 }, user_tags: [] });
});

// 前半的文章帶「前半」、後半的帶「後半」：某幾列讀了兩次、另外幾列沒讀到時，兩個數字會一多一少，總數卻不變。
for (const [total, cap] of [[2300, 1000], [1000, 1000], [1001, 1000], [900, 400]]) {
  test('/api/tags：' + total + ' 篇、單次最多回 ' + cap + ' 列時，每一篇各算一次', async () => {
    const half = Math.floor(total / 2);
    fakeArticles(Array.from({ length: total }, (_, i) => tagged(i + 1, [i < half ? '前半' : '後半', '共同'])), { cap });
    assert.deepEqual((await getTags()).ai_tags, { 前半: half, 共同: total, 後半: total - half });
  });
}

test('/api/tags：content_type 的篩選每一頁都帶著', async () => {
  const rows = Array.from({ length: 9 }, (_, i) => tagged(i + 1, [i % 2 ? '最終幻想' : '交通'], { content_type: i % 2 ? 'ffxiv' : 'traffic' }));
  const reads = fakeArticles(rows, { cap: 2 });
  assert.deepEqual((await getTags('?content_type=ffxiv')).ai_tags, { 最終幻想: 4 });
  assert.ok(reads.length > 1, '要讀不只一頁，這條才測得到後面幾頁');
  assert.deepEqual([...new Set(reads.map(u => u.searchParams.get('content_type')))], ['eq.ffxiv']);
});

for (const failAt of [1, 2]) {
  test('/api/tags：Supabase 第 ' + failAt + ' 次讀取失敗，回 500 與原因，不回只算了一半的標籤', async () => {
    fakeArticles(Array.from({ length: 1500 }, (_, i) => tagged(i + 1, ['共同'])), { failAt });
    const res = await getFrom('tags');
    const body = await res.json();
    assert.equal(res.status, 500);
    assert.match(body.error, /503/);
    assert.ok(!('ai_tags' in body), '讀不到時不能回標籤');
  });
}

/** 1500 篇（每週 115 篇、最新一週 5 篇，每篇一個自己的標籤），與第一次讀取之後才寫進來的第 1501 篇（在最新一週）。 */
function arrivingMidRead() {
  const one = i => article(i + 1, '2026-W' + (10 + Math.floor(i / 115)), { analysis: { tags: ['篇' + (i + 1)] } });
  return { rows: Array.from({ length: 1500 }, (_, i) => one(i)), arriving: one(1500) };
}

// 新文章的 id 最大：照 id 由小到大逐頁讀，它排在最後。排在最前面的話，後面每一頁都被往後推一格，頁交界的那一篇會算兩次。
test('/api/weeks：讀到一半有新文章寫進來，每一篇仍然各算一次', async () => {
  const { rows, arriving } = arrivingMidRead();
  fakeArticles(rows, { arriving });
  assert.deepEqual((await getWeeks()).map(w => w.article_count), [6, ...Array(13).fill(115)]);
});

test('/api/tags：讀到一半有新文章寫進來，每一篇仍然各算一次', async () => {
  const { rows, arriving } = arrivingMidRead();
  fakeArticles(rows, { arriving });
  const counts = Object.values((await getTags()).ai_tags);
  assert.deepEqual([counts.length, Math.max(...counts)], [1501, 1]);
});
