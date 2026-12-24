// spec 024 FR-011（T018）：FFXIV 頁的術語池讀 GET /api/term-pool，跟正在看哪一週無關。
// 載入真正出貨的 ffxiv/index.html body 與 app.js，從 init() 走起；換掉的只有 fetch。
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadApp, queueStatuses, FFXIV_CONFIG, TRAFFIC_CONFIG } from './harness.mjs';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const read = rel => fs.readFileSync(path.join(ROOT, rel), 'utf8');
const PAGE = read('pages/ffxiv/index.html');
const BODY = PAGE.match(/<body[^>]*>([\s\S]*)<\/body>/)[1];
// 照頁面的載入順序：頁內 <style> 在前、shared.css 在後。
const STYLES = `<style>${PAGE.match(/<style>([\s\S]*?)<\/style>/)[1]}</style><style>${read('pages/shared/shared.css')}</style>`;

const EXPORTS = ['init', 'loadWeek', 'filterTag', 'renderTermPool'];
const settle = () => new Promise(r => setTimeout(r, 0));
const respond = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: async () => body });

const TERMS = [
  { term: 'ギアセットプレビュー', status: 'unresolved', article_count: 2 },
  { term: 'タタル', status: 'suggested', suggested_tw: '塔塔露', article_count: 3 },
  { term: '某個詞', status: 'rejected', article_count: 1 },
];
const TERM_NAMES = TERMS.map(t => t.term);

/** 每週一篇文章，分析裡帶著那一週才有的標記；「已定稿」在兩週的文章裡都還有標記，佇列裡沒有。 */
const weekArticle = marker => ({
  title: '7.45 パッチノート', link: `https://example.test/${encodeURIComponent(marker)}`, source: 'Lodestone',
  published: '2026-12-20T00:00:00Z', analysis: { importance: '高', summary: `新增 [[${marker}]] 與 [[已定稿]]`, tags: ['patch'] },
});
const WEEKS = { '2026-W51': [weekArticle('タタル')], '2026-W50': [weekArticle('ギアセットプレビュー')] };

/** 載入頁面、跑完 init()。pool 是術語池端點的回應（函式，可中途換掉）；weeksDown 讓週次清單失敗。 */
async function openPage({ pool = () => respond({ terms: TERMS }), weeksDown = false, config = FFXIV_CONFIG, html = BODY } = {}) {
  const page = { pool, poolCalls: [], logs: [] };
  const fetch = url => {
    const { pathname, search } = new URL(url, 'https://garyu.test');
    if (pathname === '/api/term-pool') { page.poolCalls.push(search); return page.pool(); }
    if (pathname === '/api/weeks') return weeksDown ? respond({}, 500) : respond(Object.keys(WEEKS).map(week_id => ({ week_id, article_count: 1 })));
    if (pathname === '/api/tags') return respond({ ai_tags: { patch: 2 }, user_tags: [] });
    const articles = WEEKS[pathname.replace('/api/weeks/', '')];
    return articles ? respond({ article_count: articles.length, articles }) : respond({}, 404);
  };
  page.app = loadApp(config, { html, fetch, exports: EXPORTS });
  for (const level of ['log', 'info', 'warn', 'error']) page.app.window.console[level] = (...a) => page.logs.push(a.join(' '));
  const doc = page.app.window.document;
  page.doc = doc;
  page.visible = () => doc.getElementById('unknown-term-pool').style.display !== 'none';
  page.tags = () => Array.from(doc.querySelectorAll('#term-pool-tags .term-tag'));
  page.names = () => page.tags().map(t => t.childNodes[0].textContent.trim());
  await page.app.init();
  await settle();
  return page;
}

test('術語池列出端點回的每一個詞；已經定稿的詞就算文章裡還有標記也不列', async () => {
  const page = await openPage();
  assert.deepEqual(page.names(), TERM_NAMES);
  assert.ok(page.visible(), '有詞時術語池要顯示');
  assert.deepEqual(page.poolCalls, ['?content_type=ffxiv']);
  assert.deepEqual(page.logs, []);
});

test('照端點給的順序畫，前端不自己重排', async () => {
  const reversed = [...TERMS].reverse();
  const page = await openPage({ pool: () => respond({ terms: reversed }) });
  assert.deepEqual(page.names(), reversed.map(t => t.term));
});

test('切週、切標籤篩選都不影響術語池：內容不變，端點只讀一次', async () => {
  const page = await openPage();
  const before = page.doc.getElementById('term-pool-tags').innerHTML;
  assert.deepEqual(page.names(), TERM_NAMES);
  await page.app.loadWeek('2026-W50');
  await settle();
  assert.match(page.doc.getElementById('site-subtitle').textContent, /2026-W50/, '真的切到另一週了');
  assert.equal(page.doc.getElementById('term-pool-tags').innerHTML, before);
  page.app.filterTag('patch');
  await settle();
  assert.equal(page.doc.getElementById('term-pool-tags').innerHTML, before);
  assert.equal(page.poolCalls.length, 1);
});

test('週次清單讀不到時，術語池照樣顯示', async () => {
  const page = await openPage({ weeksDown: true });
  assert.match(page.doc.getElementById('article-list').textContent, /尚無資料/);
  assert.deepEqual(page.names(), TERM_NAMES);
  assert.ok(page.visible());
});

// 標籤上看得到的字；三種狀態的詞各不相同，讀錯列或讀錯狀態都對不上。
const BY_STATUS = {
  unresolved: 'ギアセットプレビュー',
  suggested: 'タタル 塔塔露 未確認',
  rejected: '某個詞',
};
for (const [status, text] of Object.entries(BY_STATUS)) {
  test(`status=${status}：標籤寫「${text}」`, async () => {
    const page = await openPage({ pool: () => respond({ terms: TERMS.filter(t => t.status === status) }) });
    assert.deepEqual(page.tags().map(t => t.textContent.replace(/\s+/g, ' ').trim()), [text]);
  });
}
test('上面的案例涵蓋 migration 007 允許的每一個 status', () => {
  assert.deepEqual(Object.keys(BY_STATUS).sort(), queueStatuses().sort());
});

// jsdom 讀不懂頁內的 border: 1px solid var(--border)，實線那半是空字串，所以只問是不是虛線。
test('有建議的標籤是虛線框，沒有建議的不是（頁內樣式與 shared.css 疊起來算）', async () => {
  // 兩條規則的特異度一樣，後載入的贏：shared.css 排到頁內 <style> 前面，真的瀏覽器裡就變回實線。
  assert.ok(PAGE.indexOf('</style>') < PAGE.indexOf('href="shared.css"'), 'shared.css 要在頁內 <style> 之後載入');
  const page = await openPage({ html: STYLES + BODY });
  assert.deepEqual(page.names(), TERM_NAMES);
  const dashed = Object.fromEntries(page.tags().map((t, i) =>
    [TERMS[i].status, page.app.window.getComputedStyle(t).borderTopStyle === 'dashed']));
  assert.deepEqual(dashed, { unresolved: false, suggested: true, rejected: false });
});

test('詞與建議譯名都跳脫：模型寫的 HTML 不會變成頁面的元素', async () => {
  const term = '<img src=x onerror=alert(1)>', suggested_tw = '<b>粗體</b>';
  const page = await openPage({ pool: () => respond({ terms: [{ term, status: 'suggested', suggested_tw, article_count: 1 }] }) });
  assert.equal(page.doc.querySelectorAll('#term-pool-tags img, #term-pool-tags b').length, 0);
  assert.equal(page.tags().length, 1);
  assert.ok(page.tags()[0].textContent.includes(term) && page.tags()[0].textContent.includes(suggested_tw));
});

test('字級與位置由詞本身決定：跟改讀端點之前同一組值，重畫一次完全相同', async () => {
  const page = await openPage();
  assert.deepEqual(page.names(), TERM_NAMES);
  assert.deepEqual(page.tags().map(t => t.getAttribute('style')), [
    'font-size:1.24rem;transform:translateY(0.0px)',
    'font-size:1.31rem;transform:translateY(0.6px)',
    'font-size:1.08rem;transform:translateY(-1.5px)',
  ]);
  const before = page.doc.getElementById('term-pool-tags').innerHTML;
  await page.app.renderTermPool();
  assert.equal(page.poolCalls.length, 2, '真的重畫了一次');
  assert.equal(page.doc.getElementById('term-pool-tags').innerHTML, before);
});

const FAILURES = {
  '端點回 500': [() => respond({ error: 'Supabase query failed' }, 500), /HTTP 500/],
  '還沒部署的 Worker 回 404': [() => respond({ error: 'Not found' }, 404), /HTTP 404/],
  '連不上': [() => Promise.reject(new Error('Failed to fetch')), /Failed to fetch/],
  '回應不是 JSON': [() => Promise.resolve({ ok: true, status: 200, json: async () => { throw new SyntaxError('Unexpected token <'); } }), /Unexpected token/],
  '回 200 但沒有 terms': [() => respond({}), /terms/],
  '回 200 但 terms 不是清單': [() => respond({ terms: null }), /terms/],
};
for (const [name, [pool, reason]] of Object.entries(FAILURES)) {
  test(`${name}：術語池不顯示，console 印一句原因，文章照樣列出`, async () => {
    const page = await openPage({ pool });
    assert.equal(page.logs.length, 1, `要剛好一句：${JSON.stringify(page.logs)}`);
    assert.match(page.logs[0], /術語池/);
    assert.match(page.logs[0], reason);
    assert.ok(!page.visible(), '讀不到時術語池不顯示');
    assert.equal(page.doc.querySelectorAll('#article-list .card').length, 1);
  });
}

test('端點一直沒有回應：文章照樣列出，不等術語池', { timeout: 5000 }, async () => {
  const page = await openPage({ pool: () => new Promise(() => {}) });
  assert.equal(page.poolCalls.length, 1);
  assert.equal(page.doc.querySelectorAll('#article-list .card').length, 1);
  assert.ok(!page.visible());
});

test('原本顯示著、再讀一次卻失敗：收起來，不留著舊的', async () => {
  const page = await openPage();
  assert.deepEqual(page.names(), TERM_NAMES);
  page.pool = FAILURES['端點回 500'][0];
  await page.app.renderTermPool();
  assert.ok(!page.visible());
});

test('佇列是空的：術語池不顯示，也不印任何東西（空的不是失敗）', async () => {
  const page = await openPage({ pool: () => respond({ terms: [] }) });
  assert.equal(page.poolCalls.length, 1);
  assert.ok(!page.visible());
  assert.deepEqual(page.logs, []);
});

test('交通頁不讀術語池', async () => {
  const page = await openPage({ config: TRAFFIC_CONFIG });
  assert.deepEqual(page.poolCalls, []);
});
