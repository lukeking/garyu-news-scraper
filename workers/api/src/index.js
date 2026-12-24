const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET,OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

const IMPORTANCE_ORDER = { "高": 0, "中": 1, "低": 2 };
const IMPORTANCE_VALUES = new Set(["高", "中", "低"]);
const CONTENT_TYPE_VALUES = new Set(["traffic", "ffxiv"]);
const MAX_LIMIT = 100;
const FEED_ITEM_LIMIT = 60;

const FEED_META = {
  traffic: {
    title: "台灣機車交通週報",
    description: "每週自動彙整台灣機車交通相關新聞，含 AI 摘要與深度分析",
    siteUrl: "https://garyu-traffic-news.pages.dev",
  },
  ffxiv: {
    title: "最終幻想XIV 週報",
    description: "每週自動彙整 FFXIV 遊戲相關資訊，含 AI 摘要與重點分析",
    siteUrl: "https://garyu-ffxiv-news.pages.dev",
  },
};

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...CORS_HEADERS,
    },
  });
}

function errorResponse(message, status = 400) {
  return jsonResponse({ error: message }, status);
}

function parseLimit(value, defaultValue = 50) {
  if (!value) return defaultValue;
  const parsed = Number.parseInt(value, 10);
  if (!Number.isFinite(parsed) || parsed < 1) return defaultValue;
  return Math.min(parsed, MAX_LIMIT);
}

// ── 來源雜訊分級（spec 011） ──────────────────────────────────
// 分級是「推導」不是「儲存」：資料庫沒有這兩個欄位，也不需要回填，
// 因此設定一改，連最早的週次都立刻跟著變。
//
// 設定形狀見 specs/011-buffer-noise-triage/data-model.md。
// 缺失或壞掉時一律退化成「全部非雜訊」——降級是增益功能，
// 不該因為設定出問題就讓內容從列表上消失。
function parseNoiseConfig(env) {
  const empty = { threshold: 0, sources: {} };
  try {
    const parsed = JSON.parse(env.SOURCE_UPTAKE_JSON || "");
    if (!parsed || typeof parsed !== "object" || typeof parsed.sources !== "object") {
      return empty;
    }
    return {
      threshold: typeof parsed.threshold === "number" ? parsed.threshold : 0,
      sources: parsed.sources || {},
    };
  } catch (e) {
    return empty;
  }
}

// 來源名必須「完全相等」比對。多個來源共用 "Google News " 前綴，
// 子字串比對會讓一個 feed 的評級汙染到其他 feed。
function noiseSignal(source, config) {
  const entry = Object.prototype.hasOwnProperty.call(config.sources, source)
    ? config.sources[source]
    : null;
  if (!entry || typeof entry.multiple !== "number") {
    return { noise_downgrade: false, source_multiple: null };
  }
  return {
    noise_downgrade: entry.multiple < config.threshold,
    source_multiple: entry.multiple,
  };
}

function normalizeRow(row) {
  const analysis = row.analysis || {};
  return {
    week_id: row.week_id || "",
    title: row.title || "",
    link: row.link || "",
    source: row.source || "",
    published: row.published || "",
    created_at: row.created_at || "",
    content_type: row.content_type || "traffic",
    major_category: row.major_category || "uncategorised",
    image_url: row.image_url || "",
    // null ≠ 0：未評分的列（非 buffer 路徑寫入）必須和真的 0 分區分開
    initial_quality_score:
      typeof row.initial_quality_score === "number" ? row.initial_quality_score : null,
    hot_topic_analyzed: row.hot_topic_analyzed === true,
    analysis: {
      importance: analysis.importance || "中",
      importance_reason: analysis.importance_reason || "",
      summary: analysis.summary || row.summary || "",
      analysis: analysis.analysis || "",
      tags: Array.isArray(analysis.tags) ? analysis.tags : [],
      location: analysis.location || "",
    },
  };
}

function compareArticle(a, b) {
  const orderA = IMPORTANCE_ORDER[a.analysis?.importance || "中"] ?? 1;
  const orderB = IMPORTANCE_ORDER[b.analysis?.importance || "中"] ?? 1;
  if (orderA !== orderB) return orderA - orderB;
  const ta = new Date(a.published || a.created_at || 0).getTime();
  const tb = new Date(b.published || b.created_at || 0).getTime();
  return tb - ta;
}

function aggregateWeeks(rows) {
  const bucket = new Map();
  for (const row of rows) {
    const weekId = row.week_id;
    if (!weekId) continue;
    const current = bucket.get(weekId) || {
      week_id: weekId,
      article_count: 0,
      high_count: 0,
    };
    current.article_count += 1;
    if ((row.analysis || {}).importance === "高") {
      current.high_count += 1;
    }
    bucket.set(weekId, current);
  }

  return Array.from(bucket.values()).sort((a, b) =>
    b.week_id.localeCompare(a.week_id),
  );
}

function aggregateTags(rows) {
  const aiTags = {};
  for (const row of rows) {
    const tags = (row.analysis || {}).tags;
    if (!Array.isArray(tags)) continue;
    for (const tag of tags) {
      if (!tag) continue;
      aiTags[tag] = (aiTags[tag] || 0) + 1;
    }
  }
  return {
    ai_tags: aiTags,
    user_tags: [],
  };
}

async function supabaseGet(env, path, searchParams) {
  const url = new URL(`${env.SUPABASE_URL}/rest/v1/${path}`);
  for (const [key, value] of searchParams.entries()) {
    url.searchParams.set(key, value);
  }

  const res = await fetch(url.toString(), {
    headers: {
      apikey: env.SUPABASE_SERVICE_ROLE_KEY,
      Authorization: `Bearer ${env.SUPABASE_SERVICE_ROLE_KEY}`,
    },
  });

  if (!res.ok) {
    const body = await res.text();
    throw new Error(`Supabase query failed: ${res.status} ${body}`);
  }
  return res.json();
}

// PostgREST 單次回傳有上限（prod 是 1000 列），超過的列不報錯就讀不到，所以逐頁讀到空頁為止。
// 不拿「這一頁比較短」當結尾：上限被調小時每一頁都短。呼叫的一方要帶 order，頁與頁之間才不會漏列。
async function supabaseGetAll(env, path, searchParams) {
  const rows = [];
  for (;;) {
    const params = new URLSearchParams(searchParams);
    params.set("offset", String(rows.length));
    const page = await supabaseGet(env, path, params);
    if (!page.length) return rows;
    rows.push(...page);
  }
}

async function handleWeeks(env, url) {
  const params = new URLSearchParams();
  params.set("select", "week_id,analysis,content_type");
  params.set("order", "week_id.desc,id.desc");
  const contentType = url.searchParams.get("content_type");
  if (contentType && CONTENT_TYPE_VALUES.has(contentType)) {
    params.set("content_type", `eq.${contentType}`);
  }
  const rows = await supabaseGetAll(env, "articles", params);
  return jsonResponse(aggregateWeeks(rows));
}

async function handleTags(env, url) {
  const params = new URLSearchParams();
  params.set("select", "analysis,content_type");
  params.set("order", "id.asc");
  const contentType = url.searchParams.get("content_type");
  if (contentType && CONTENT_TYPE_VALUES.has(contentType)) {
    params.set("content_type", `eq.${contentType}`);
  }
  const rows = await supabaseGetAll(env, "articles", params);
  return jsonResponse(aggregateTags(rows));
}

// 整個庫裡還沒定稿的詞，不分週（spec 024 FR-011，契約 contracts/term-pool-api.md）。
// suggested_tw 出不出現只看 status，不看欄位有沒有值。
function termPoolEntry(row) {
  return {
    term: row.jp_term,
    status: row.status,
    ...(row.status === "suggested" ? { suggested_tw: row.suggested_tw } : {}),
    article_count: (row.article_ids || []).length,
  };
}

async function handleTermPool(env, url) {
  if (url.searchParams.get("content_type") !== "ffxiv") {
    return errorResponse("content_type must be ffxiv", 400);
  }
  const params = new URLSearchParams();
  params.set("select", "jp_term,status,suggested_tw,article_ids");
  params.set("order", "jp_term.asc");
  const rows = await supabaseGetAll(env, "kb_review_queue", params);
  return jsonResponse({ terms: rows.map(termPoolEntry) });
}

async function handleHotTopics(env, url) {
  const params = new URLSearchParams();
  params.set(
    "select",
    "week_start_date,topic_label,report_text,source_article_count,source_article_links,cumulative_score,distinct_sources,distinct_days,created_at",
  );
  params.set("order", "week_start_date.desc,cumulative_score.desc");

  const week = url.searchParams.get("week");
  if (week) {
    params.set("week_start_date", `eq.${week}`);
  }

  const rows = await supabaseGet(env, "hot_topic_reports", params);
  return jsonResponse({ reports: rows });
}

async function handleWeekDetail(env, weekId, url) {
  const params = new URLSearchParams();
  params.set(
    "select",
    "week_id,title,link,source,published,summary,analysis,content_type,created_at,major_category," +
      "image_url,initial_quality_score,hot_topic_analyzed",
  );
  params.set("week_id", `eq.${weekId}`);
  params.set("order", "created_at.asc");
  const rows = await supabaseGet(env, "articles", params);
  // 推導欄位在回應組裝時加上——注意上面的 select 子句刻意不含這兩欄，
  // 它們不存在於資料庫（contracts 不變式 1）。
  const noiseConfig = parseNoiseConfig(env);
  let normalized = rows.map((row) => ({
    ...normalizeRow(row),
    ...noiseSignal(row.source || "", noiseConfig),
  }));

  const contentType = url.searchParams.get("content_type");
  if (contentType && CONTENT_TYPE_VALUES.has(contentType)) {
    normalized = normalized.filter((article) => article.content_type === contentType);
  }

  const importance = url.searchParams.get("importance");
  if (importance && IMPORTANCE_VALUES.has(importance)) {
    normalized = normalized.filter(
      (article) => article.analysis.importance === importance,
    );
  }

  const tag = url.searchParams.get("tag");
  if (tag) {
    normalized = normalized.filter((article) => article.analysis.tags.includes(tag));
  }

  const q = (url.searchParams.get("q") || "").trim().toLowerCase();
  if (q) {
    normalized = normalized.filter((article) => {
      const content = [
        article.title,
        article.source,
        article.analysis.summary,
        article.analysis.analysis,
        ...article.analysis.tags,
      ]
        .join(" ")
        .toLowerCase();
      return content.includes(q);
    });
  }

  normalized.sort(compareArticle);
  const total = normalized.length;
  const limit = parseLimit(url.searchParams.get("limit"), 100);
  const offset = Math.max(0, Number.parseInt(url.searchParams.get("offset") || "0", 10) || 0);
  const paged = normalized.slice(offset, offset + limit);

  return jsonResponse({
    week_id: weekId,
    article_count: total,
    articles: paged,
  });
}

function xmlEscape(text) {
  return String(text || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function rssDate(value) {
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? new Date(ms).toUTCString() : "";
}

function feedItem(row) {
  const analysis = row.analysis || {};
  const summary = analysis.summary || row.summary || "";
  const analysisText = analysis.analysis || "";
  const description = [summary, analysisText].filter(Boolean).join("\n\n");
  const importance = analysis.importance;
  const title = importance ? `[${importance}重要] ${row.title || ""}` : row.title || "";
  const link = xmlEscape(row.link || "");
  const pubDate = rssDate(row.published || row.created_at);
  const categories = (Array.isArray(analysis.tags) ? analysis.tags : [])
    .map((t) => `    <category>${xmlEscape(t)}</category>`)
    .join("\n");
  const image = (row.image_url || "").trim();
  const media = image
    ? `    <media:content url="${xmlEscape(image)}" medium="image"/>\n` +
      `    <media:thumbnail url="${xmlEscape(image)}"/>\n`
    : "";

  return (
    `  <item>\n` +
    `    <title>${xmlEscape(title)}</title>\n` +
    `    <link>${link}</link>\n` +
    `    <description><![CDATA[${description}]]></description>\n` +
    (pubDate ? `    <pubDate>${pubDate}</pubDate>\n` : "") +
    `    <guid isPermaLink="true">${link}</guid>\n` +
    media +
    (categories ? `${categories}\n` : "") +
    `  </item>`
  );
}

async function handleFeed(env, url) {
  const requested = url.searchParams.get("content_type");
  const contentType = CONTENT_TYPE_VALUES.has(requested) ? requested : "traffic";
  const meta = FEED_META[contentType];

  const params = new URLSearchParams();
  params.set(
    "select",
    "week_id,title,link,source,published,summary,analysis,content_type,created_at,image_url",
  );
  params.set("content_type", `eq.${contentType}`);
  params.set("order", "created_at.desc");
  params.set("limit", String(FEED_ITEM_LIMIT));
  const rows = await supabaseGet(env, "articles", params);

  const selfUrl = `${url.origin}/api/feed.xml?content_type=${contentType}`;
  const items = rows.map(feedItem).join("\n");
  const feed =
    `<?xml version="1.0" encoding="UTF-8"?>\n` +
    `<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">\n` +
    `<channel>\n` +
    `  <title>${xmlEscape(meta.title)}</title>\n` +
    `  <link>${meta.siteUrl}</link>\n` +
    `  <description>${xmlEscape(meta.description)}</description>\n` +
    `  <language>zh-tw</language>\n` +
    `  <lastBuildDate>${new Date().toUTCString()}</lastBuildDate>\n` +
    `  <atom:link href="${xmlEscape(selfUrl)}" rel="self" type="application/rss+xml"/>\n` +
    `${items}\n` +
    `</channel>\n` +
    `</rss>`;

  return new Response(feed, {
    status: 200,
    headers: {
      "Content-Type": "application/rss+xml; charset=utf-8",
      ...CORS_HEADERS,
    },
  });
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, { headers: CORS_HEADERS });
    }

    if (!env.SUPABASE_URL || !env.SUPABASE_SERVICE_ROLE_KEY) {
      return errorResponse("SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY not configured", 500);
    }

    const url = new URL(request.url);
    const parts = url.pathname.replace(/\/+$/, "").split("/");

    try {
      if (request.method !== "GET") {
        return errorResponse("Method not allowed", 405);
      }

      if (url.pathname === "/api/weeks") {
        return await handleWeeks(env, url);
      }
      if (url.pathname === "/api/tags") {
        return await handleTags(env, url);
      }
      if (url.pathname === "/api/term-pool") {
        return await handleTermPool(env, url);
      }
      if (url.pathname === "/api/hot-topics") {
        return await handleHotTopics(env, url);
      }
      if (url.pathname === "/api/feed.xml") {
        return await handleFeed(env, url);
      }
      if (parts.length === 4 && parts[1] === "api" && parts[2] === "weeks") {
        const weekId = decodeURIComponent(parts[3]);
        return await handleWeekDetail(env, weekId, url);
      }

      return errorResponse("Not found", 404);
    } catch (error) {
      return errorResponse(error.message || "Internal error", 500);
    }
  },
};
