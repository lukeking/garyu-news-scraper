# Contract: GET /api/term-pool（片 3）

```text
GET /api/term-pool?content_type=ffxiv
```

- `content_type` 只接受 `ffxiv`；其他值回 400。
- 讀 `kb_review_queue` 全部列，依 `jp_term` 排序。

```json
{
  "terms": [
    {"term": "ギアセットプレビュー", "status": "unresolved", "article_count": 2},
    {"term": "タタル", "status": "suggested", "suggested_tw": "塔塔露", "article_count": 3},
    {"term": "某個詞", "status": "rejected", "article_count": 1}
  ]
}
```

- `suggested_tw` 只在 `suggested` 時出現（spec Assumptions：公開顯示建議譯名，Unchecked）。
- 前端 `renderTermPool` 改成呼叫一次這個端點，跟正在看哪一週無關；讀不到時術語池不顯示，console 印一句原因。
- 有建議的詞在標籤上顯示建議譯名，跟沒有建議的看得出差別。
