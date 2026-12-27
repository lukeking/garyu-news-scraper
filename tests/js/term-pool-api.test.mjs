// spec 024 FR-011（T034）：GET /api/term-pool，契約是 specs/024-auto-kb-term-quality/contracts/term-pool-api.md。
// import 的是真正出貨的 Worker，走它的 default.fetch；換掉的只有對外的 fetch（假的 PostgREST），不打網路。
import test from 'node:test';
import assert from 'node:assert/strict';
import worker from '../../workers/api/src/index.js';
import { queueStatuses } from './harness.mjs';

const ENV = { SUPABASE_URL: 'https://supabase.test', SUPABASE_SERVICE_ROLE_KEY: 'fake-not-a-real-key' };
const realFetch = globalThis.fetch;
test.afterEach(() => { globalThis.fetch = realFetch; });

const reply = (body, status = 200) => new Response(JSON.stringify(body), { status });

/** 佇列的一列，欄位照 migration 007。 */
function row(jp_term, over = {}) {
  return {
    jp_term, status: 'unresolved', suggested_tw: null, en_term: null, category: null, notes: null,
    deviation_reason: null, origin: 'auto_kb', article_ids: [1], suggested_run: null, ...over,
  };
}

/** 假的 PostgREST：每次最多回 cap 列、只回 select 點名的欄位、沒排序時每次順序不同；failAt 是第幾次讀取回 503。 */
function fakeQueue(rows, { cap = 1000, failAt = null } = {}) {
  const reads = [], offsets = new Set();
  globalThis.fetch = async input => {
    const url = new URL(input);
    reads.push(url);
    if (url.origin + url.pathname !== `${ENV.SUPABASE_URL}/rest/v1/kb_review_queue`) return reply({ message: 'no such table' }, 404);
    if (reads.length === failAt) return reply({ message: 'upstream down' }, 503);
    const q = url.searchParams;
    let out = [...rows];
    if (/^jp_term(\.asc)?$/.test(q.get('order') || '')) out.sort((a, b) => (a.jp_term < b.jp_term ? -1 : 1));
    else out = out.map((_, i) => out[(i + reads.length * 37) % out.length]);
    const offset = Number(q.get('offset') || 0);
    // 同一個 offset 讀第二次＝頁碼沒有前進：丟錯讓測試紅，不然逐頁讀的迴圈會卡死。
    if (offsets.has(offset)) throw new Error(`offset=${offset} 讀了兩次`);
    offsets.add(offset);
    const limit = Math.min(Number(q.get('limit') || cap), cap);
    const cols = (q.get('select') || '*').split(',');
    const pick = r => (cols[0] === '*' ? r : Object.fromEntries(cols.map(c => [c, r[c]])));
    return reply(out.slice(offset, offset + limit).map(pick));
  };
  return reads;
}

const get = (query = '?content_type=ffxiv') => worker.fetch(new Request(`https://api.test/api/term-pool${query}`), ENV);

/** 正常回應的 terms；先斷言狀態碼，路由不在時紅的是 404，不是讀 undefined 的 TypeError。 */
async function getTerms() {
  const res = await get();
  assert.equal(res.status, 200);
  return (await res.json()).terms;
}

test('契約的例子：每一列只有契約寫的欄位、依 jp_term 排序，別的網域讀得到', async () => {
  fakeQueue([
    row('某個詞', { status: 'rejected', article_ids: [7] }),
    row('タタル', { status: 'suggested', suggested_tw: '塔塔露', en_term: 'Tataru', notes: '備註', article_ids: [1, 2, 3] }),
    row('ギアセットプレビュー', { article_ids: [4, 5] }),
  ]);
  const res = await get();
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('Access-Control-Allow-Origin'), '*');
  assert.deepEqual(await res.json(), {
    terms: [
      { term: 'ギアセットプレビュー', status: 'unresolved', article_count: 2 },
      { term: 'タタル', status: 'suggested', suggested_tw: '塔塔露', article_count: 3 },
      { term: '某個詞', status: 'rejected', article_count: 1 },
    ],
  });
});

// 三種狀態的列都故意帶著 suggested_tw：出不出現只看狀態，不看欄位有沒有值。
const BY_STATUS = {
  unresolved: { term: '詞', status: 'unresolved', article_count: 1 },
  suggested: { term: '詞', status: 'suggested', suggested_tw: '譯名', article_count: 1 },
  rejected: { term: '詞', status: 'rejected', article_count: 1 },
};
for (const [status, expected] of Object.entries(BY_STATUS)) {
  test(`status=${status}：${'suggested_tw' in expected ? '帶 suggested_tw' : '不帶 suggested_tw'}`, async () => {
    fakeQueue([row('詞', { status, suggested_tw: '譯名' })]);
    assert.deepEqual(await getTerms(), [expected]);
  });
}
test('上面的案例涵蓋 migration 007 允許的每一個 status', () => {
  assert.deepEqual(Object.keys(BY_STATUS).sort(), queueStatuses().sort());
});

test('article_count 是 article_ids 的個數；沒有值或空陣列是 0', async () => {
  fakeQueue([
    row('a', { article_ids: null }), row('b', { article_ids: [] }),
    row('c', { article_ids: [9] }), row('d', { article_ids: [9, 8, 7, 6] }),
  ]);
  const terms = await getTerms();
  assert.deepEqual(terms.map(t => [t.term, t.article_count]), [['a', 0], ['b', 0], ['c', 1], ['d', 4]]);
});

for (const query of ['?content_type=traffic', '?content_type=FFXIV', '?content_type=', '']) {
  test(`content_type 不是 ffxiv 回 400，不讀資料庫：${query || '沒帶'}`, async () => {
    const reads = fakeQueue([row('詞')]);
    const res = await get(query);
    const body = await res.json();
    assert.equal(res.status, 400);
    assert.match(body.error, /content_type/);
    assert.ok(!('terms' in body), '錯誤的回應不該帶 terms');
    assert.equal(reads.length, 0);
  });
}

// cap 400：伺服器的單次上限比 1000 小時，回來的每一頁都「短」，不能把短頁當成最後一頁。
for (const [total, cap] of [[2300, 1000], [1000, 1000], [1001, 1000], [900, 400]]) {
  test(`讀全部列：${total} 列、單次最多回 ${cap} 列時，每一列各出現一次、照順序`, async () => {
    const names = Array.from({ length: total }, (_, i) => `詞${String(i).padStart(4, '0')}`);
    fakeQueue(names.map(n => row(n)).reverse(), { cap });
    const terms = await getTerms();
    assert.equal(terms.length, total);
    assert.deepEqual(terms.map(t => t.term), names);
  });
}

// T038：假的 PostgREST 只照這四個參數做事，別的不理；端點多帶列的篩選時，回應看起來仍是整張佇列，所以直接看請求。
const NOT_ROW_FILTERS = new Set(['select', 'order', 'offset', 'limit']);
// 佇列裡可以是空值的欄位，「有建議」的列都給值：Worker 多讀其中一欄再照它篩掉列時，回應會少列。
const FILLED = { en_term: 'Term', category: '分類', notes: '備註', deviation_reason: '理由', suggested_run: '2026-12-21' };

test('要的是整張佇列：每一次讀取都不帶列的篩選；每一種狀態、有沒有建議的列都在回應裡', async () => {
  const rows = queueStatuses().flatMap(status => [
    row(`${status} 沒有建議`, { status }),
    row(`${status} 有建議`, { status, suggested_tw: '譯名', origin: 'migrated', ...FILLED }),
  ]);
  const reads = fakeQueue(rows, { cap: 4 });
  const terms = await getTerms();
  const filters = reads.flatMap(u => [...u.searchParams]).filter(([key]) => !NOT_ROW_FILTERS.has(key)).map(pair => pair.join('='));
  assert.deepEqual(filters, [], '請求帶了列的篩選');
  assert.ok(reads.length > 1, '要讀不只一頁，這條才看得到後面幾頁的請求');
  assert.deepEqual(terms.map(t => t.term).sort(), rows.map(r => r.jp_term).sort());
});

test('佇列是空的：200 與空清單', async () => {
  fakeQueue([]);
  const res = await get();
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { terms: [] });
});

for (const failAt of [1, 2]) {
  test(`Supabase 第 ${failAt} 次讀取失敗：回 500 與原因，不回空的或只有一半的清單`, async () => {
    fakeQueue(Array.from({ length: 1500 }, (_, i) => row(`詞${i}`)), { failAt });
    const res = await get();
    const body = await res.json();
    assert.equal(res.status, 500);
    assert.match(body.error, /503/);
    assert.ok(!('terms' in body), '讀不到時不能回 terms');
  });
}

test('連不上 Supabase：回 500 與原因', async () => {
  globalThis.fetch = async () => { throw new TypeError('fetch failed'); };
  const res = await get();
  assert.equal(res.status, 500);
  assert.deepEqual(await res.json(), { error: 'fetch failed' });
});
