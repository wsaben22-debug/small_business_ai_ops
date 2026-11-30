# 學習筆記 02：先學會量分數，再改進搜尋

> 完整圖解版：PDF 03《怎麼證明 RAG 找得準？》

## 這一步做了什麼

1. **關鍵字搜尋 BM25**（`myapp/retrieval_service.py`）：RAG 的第一個搜尋功能。中文用「每兩個字一組」（Bigram）斷詞，並先統一全半形與數字寫法。
2. **評估集**（`knowledge_base/eval/retrieval_questions.json`）：22 個顧客問題，每題寫好「正確答案在哪一塊」，並標註問法：原文、口語、數字。
3. **評估程式**（`myapp/retrieval_evaluation.py`）與指令 `evaluate_retrieval`：算出命中率 Hit Rate@K 和 MRR。

## 為什麼先做評估，而不是直接做語意搜尋？

沒有分數，就無法證明「改了之後變好」。先用最便宜的關鍵字搜尋建立 **基準線（baseline）**，之後加入語意搜尋、混合搜尋時，跑同一份評估集就能比較。

## 目前的基準線

| 指標 | 分數 |
|---|---|
| Hit Rate@3 | 81.8%（18/22） |
| MRR | 0.761 |
| 原文問法 | 9/9 |
| 口語問法 | 7/10 |
| 數字問法 | 2/3 |

沒命中的 4 題：「用過的東西還能退嗎」「錢什麼時候會回到我的卡裡」「箱子裡少一件東西」「五千塊的訂單東西壞了」。全部是用字和文件不同，正好是下一步語意搜尋要解決的。

## 動手試試看

```bash
python manage.py evaluate_retrieval
python manage.py evaluate_retrieval --top-k 5
python manage.py test myapp.test_retrieval
```
