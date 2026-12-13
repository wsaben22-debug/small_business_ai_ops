# Agent A4：怎麼證明 Agent 選對工具（PDF A4）

**問題**：每次改提示詞，只看「這次改的那一題」，會漏掉「改 A 壞 B」（回歸）。

**做法**：12 題固定考卷（`knowledge_base/eval/agent_cases.json`），考 Agent 的**過程**（用了哪些工具）。

| 欄位 | 意思 | 例子 |
|---|---|---|
| must_use | 一定要用 | 問訂單 → `get_order_status` |
| must_not_use | 不可以用 | 「可以退款嗎？」→ 不可 `request_refund` |
| max_tool_calls | 最多幾次 | 「謝謝」→ 0 |

- **寫入判斷錯誤**另外計算，上線標準 0
- 會寫資料的工具在評估時**試跑**：執行後用資料庫交易全部復原
- 每題印出 **Gemini 實際呼叫次數**（快取不算）：約等於「步數＋每次查政策 3 次」

```
python manage.py evaluate_agent
python manage.py evaluate_agent --limit 4 --no-rerank
```
