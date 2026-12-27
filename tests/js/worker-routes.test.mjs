// spec 024 的 spec-wide review（T039）：這三條路由各自走到自己的處理函式，沒有被 /api/term-pool 或別的路由吃掉。
// import 的是真正出貨的 Worker，走它的 default.fetch；換掉的只有對外的 fetch（假的 PostgREST），不打網路。
// /api/weeks 與 /api/tags 在 articles-api.test.mjs，/api/term-pool 在 term-pool-api.test.mjs。
import test from 'node:test';
import assert from 'node:assert/strict';
import worker from '../../workers/api/src/index.js';

const ENV = { SUPABASE_URL: 'https://supabase.test', SUPABASE_SERVICE_ROLE_KEY: 'fake-not-a-real-key' };
const realFetch = globalThis.fetch;
test.afterEach(() => { globalThis.fetch = realFetch; });

const TABLES = {
  hot_topic_reports: [{ week_start_date: '2026-11-02', topic_label: '測試用焦點', report_text: '測試用報告' }],
  articles: [{ week_id: '2026-W45', title: '測試用文章', content_type: 'ffxiv' }],
  kb_review_queue: [{ jp_term: '詞', status: 'unresolved', article_ids: [1] }],
};

/** 打一次 Worker；tables 是它讀了哪幾張表。假的 PostgREST 第二頁起回空的，逐頁讀的處理函式才停得下來。 */
async function visit(path) {
  const tables = new Set();
  globalThis.fetch = async input => {
    const url = new URL(input);
    const table = url.pathname.replace('/rest/v1/', '');
    tables.add(table);
    return new Response(JSON.stringify(Number(url.searchParams.get('offset')) ? [] : TABLES[table]));
  };
  const res = await worker.fetch(new Request(`https://api.test${path}`), ENV);
  return { res, tables: [...tables] };
}

test('/api/hot-topics：讀 hot_topic_reports，回焦點事件的報告', async () => {
  const { res, tables } = await visit('/api/hot-topics?week=2026-11-02');
  assert.deepEqual([res.status, tables], [200, ['hot_topic_reports']]);
  assert.deepEqual(await res.json(), { reports: TABLES.hot_topic_reports });
});

// 下面兩條讀同一張表，也都帶著 /api/term-pool 收的 content_type：分得出走到哪裡的是回應的形狀。
test('/api/feed.xml：讀 articles，回 RSS', async () => {
  const { res, tables } = await visit('/api/feed.xml?content_type=ffxiv');
  assert.deepEqual([res.status, tables], [200, ['articles']]);
  assert.match(res.headers.get('Content-Type'), /^application\/rss\+xml/);
  assert.match(await res.text(), /<item>\s*<title>測試用文章<\/title>/);
});

test('/api/weeks/<週>：讀 articles，回那一週的文章', async () => {
  const { res, tables } = await visit('/api/weeks/2026-W45?content_type=ffxiv');
  assert.deepEqual([res.status, tables], [200, ['articles']]);
  assert.match(res.headers.get('Content-Type'), /^application\/json/);
  const body = await res.json();
  assert.deepEqual([body.week_id, body.article_count, body.articles?.map(a => a.title)], ['2026-W45', 1, ['測試用文章']]);
});
