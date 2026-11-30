# 學習筆記 03：語意搜尋 + 混合搜尋

> 完整圖解版：PDF 04《讓 RAG 聽得懂口語》

## 這一步做了什麼

1. **Embedding（`myapp/embedding_service.py`）**：用 Gemini `gemini-embedding-001` 把文字轉成 768 個數字的向量，並存進快取檔 `knowledge_base/.embedding_cache.json`（不上傳 GitHub）。
2. **語意搜尋 `SemanticIndex`**：問題和每一塊都轉成向量，用餘弦相似度（cosine similarity）比誰最像。
3. **混合搜尋 `HybridSearch`**：關鍵字搜尋和語意搜尋各取前 10 名，用 RRF（`1 / (60 + 名次)`）合併。
4. **評估指令加上 `--method`**：同一份評估集，比較三種搜尋。

## 動手試試看

```bash
python manage.py evaluate_retrieval --method compare
python manage.py evaluate_retrieval --method semantic
python manage.py test myapp.test_retrieval myapp.test_semantic_retrieval
```

第一次跑語意搜尋會呼叫 Gemini API（約 22 塊 + 22 題），之後都讀快取，不再花額度。

## 注意

這個 PR 依照 PDF 04「你的 A 角色」練習，**刻意藏了 1 個錯誤**。請照 PDF 的審核清單找出來，再決定要不要 merge。
