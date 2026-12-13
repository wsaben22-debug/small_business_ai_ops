# Agent A3：會動到錢的事，交給人決定（PDF A3）

**做法**：Agent 只能「提出」退款申請，不能核准。

```
Agent → request_refund → 建立退款工單 → Triage → Risk Gate（退款一律轉人工）→ 專人審核
```

會寫資料的工具多 3 道保護（`myapp/agent_tools.py` 的 `request_refund`）：

| 保護 | 意思 | 例子 |
|---|---|---|
| 冪等 Idempotent | 重複執行結果一樣 | 同一張訂單已有處理中的退款申請 → 不再建立 |
| 交易 Transaction | 全部成功或全部取消 | 建立工單和 Risk Gate 一起成功 |
| 稽核軌跡 Audit trail | 留下誰、何時、做了什麼 | 工單標明「[客服 Agent 代顧客提出]」，指令列出這次寫入的資料 |

```
python manage.py ask_agent "DEMO-O003 的商品我不想要了，我要退款"
python manage.py ask_agent "DEMO-O003 可以退款嗎？"     # 只是詢問，不建立申請
```
