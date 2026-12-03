# 學習筆記 04：重新排序與拒答

> 完整圖解版：PDF 05《找到之後，再把關一次》

## 這一步做了什麼

1. **重新排序 Rerank**（`myapp/rerank_service.py`）：混合搜尋先挑 10 塊候選，再請 Gemini 讀過問題和這 10 塊，排出最能回答的前 3 名。AI 回傳的名次會先檢查（`clean_ranking`）再使用，結果存在 `knowledge_base/.rerank_cache.json`。
2. **拒答門檻 RefusalGate**：語意搜尋第 1 名的相似度低於門檻，就判定知識庫沒有答案。
3. **找門檻的指令** `evaluate_refusal`：用 10 題「知識庫沒有答案」的題目（`no_answer_questions.json`），列出每個門檻會造成幾題誤拒、幾題誤答。
4. **編號類題目**：新增知識文件《退貨與物流原因代碼表》，評估集加入 6 題代碼題（q41–q46），原本 40 題不變。

## 動手試試看

```bash
python manage.py evaluate_retrieval --method compare   # 四種方法，第一次重新排序約需 1–3 分鐘
python manage.py evaluate_refusal
python manage.py test myapp.test_retrieval myapp.test_semantic_retrieval
```
