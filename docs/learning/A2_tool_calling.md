# Agent A2：讓 Agent 查訂單——工具呼叫（PDF A2）

**問題**：「我的訂單到哪了」的答案在資料庫，不在政策手冊，RAG 查不到。

**工具呼叫**：AI 只會「填申請單」（工具名稱＋輸入），程式檢查後才執行，結果再交回 AI。
AI 只看得到工具的**名稱和說明**，所以說明要寫清楚。

| 顧客訊息 | 應該用的工具 |
|---|---|
| 退貨運費誰出？ | `search_policy` |
| DEMO-O003 到哪了？ | `get_order_status` |
| 我的訂單到哪了？（沒給編號） | 不用工具，先請顧客提供編號 |
| DEMO-O003 出貨 6 天沒到，算延遲嗎？ | `get_order_status` ＋ `search_policy` |
| 工單 12 處理好了嗎？ | `get_ticket_status` |

設計安全工具的 4 原則（`myapp/agent_tools.py`）：

1. **只讀**：只查不改
2. **先檢查輸入**：編號格式不對就不查
3. **只回必要資料**：不回姓名、電話、Email、地址、顧客留言
4. **錯誤講白話**：「查不到訂單 DEMO-O999，請顧客確認編號」

```
python manage.py ask_agent "我的訂單 DEMO-O003 到哪了？"
python manage.py ask_agent "DEMO-O003 出貨 6 天了還沒到，算延遲嗎？"
```
