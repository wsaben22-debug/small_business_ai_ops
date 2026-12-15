# Agent A6：把 Agent 接回專案，當客服人員的助理（PDF A6）

**問題**：A1～A5 的 Agent 只能在終端機跑。專案頁面沒有用到它，就像一個沒裝上車的零件。

**做法**：客服人員助理 Agent Assist（也叫 Copilot）：
- 人工審核頁面多一個「Agent 草擬回覆」按鈕
- Agent 讀工單（顧客原話＋訂單編號），**只用只讀工具**查政策、查訂單
- 草稿和每一步存成 `AgentDraftRecord`，顯示在頁面上
- 草稿不會自動寄出；要不要退款，仍由客服人員在同一頁的審核表單決定

| | 直接面對顧客的 Agent | 客服人員助理 |
|---|---|---|
| 誰看回覆 | 顧客直接看到 | 客服人員先看 |
| 出錯的代價 | 顧客收到錯的話 | 客服人員改掉就好 |
| 上線難度 | 高（身分驗證、注入、語氣） | 低 |

```
python manage.py draft_reply 2
python manage.py runserver   # 登入 → 決策儀表板 → 人工審核頁面 → Agent 草擬回覆
```

<details><summary>自我檢查：為什麼助理模式拿掉 request_refund？</summary>
客服人員就在旁邊。Agent 自己建單，等於「草稿還沒看就先做事」；而且同一個人按 Agent、再自己核准，就繞過了 Risk Gate 的意義。
</details>
