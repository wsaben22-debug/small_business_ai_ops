# Small Business AI Ops

**AI 輔助營運決策與自動化系統**

Small Business AI Ops 是一套以客服案件（Support Ticket）為入口的營運決策與自動化系統，使用 Python、Django、Django REST Framework 與 Gemini AI 建立。

專案聚焦於中小型電商的訂單客服問題，將原本需要人工逐筆判斷的客服案件，轉換為可追蹤、可解釋且具有人工作業控制的 Workflow。

在這條 Workflow 之上，專案再延伸出兩個 AI 能力：

- **RAG 客服政策問答**（V4，已完成）：根據公司客服政策回答顧客問題，每個回答都附出處，找不到可靠答案時會拒答。
- **客服 Agent**（V5，進行中）：由 AI 判斷這題要不要查政策、要查幾次；會動到錢的動作仍交給 Risk Gate 與人工審核。

## Project Goal

本專案不只是 CRUD 或 AI 聊天機器人，而是建立一條可信任的營運決策流程。

核心理念：

> 先把一條 Workflow 做到值得相信，再讓整個系統逐步變聰明。

系統主要解決：

- 客服案件需要人工逐筆判斷處理優先順序。
- 不同風險案件缺乏一致的處理規則。
- 自動化操作需要安全限制，避免錯誤處理。
- 決策與人工審核過程缺乏可追溯紀錄。
- AI 建議需要整合既有業務規則，而不能直接取代人工決策。

## Core Workflow

```text
SupportTicket
    ↓
Eligibility
    ↓
Enrich
    ↓
Assess
(Severity / Impact / Urgency)
    ↓
Priority & Human Requirement
    ↓
TicketTriageDecision
    ↓
Risk Gate
    ├── Auto Handle
    │     └── Limited Internal Action
    │
    └── Human Review
          ├── AI Assist (Optional)
          └── Human Decision
    ↓
Record / Audit Trail
    ↓
Dashboard
```

### RAG 客服政策問答（V4）

```text
顧客問題
    ↓
遮蔽個資（電話、Email 不送給 Gemini）
    ↓
檢索拒答（語意相似度 < 0.70 → 不回答，轉人工）
    ↓
混合搜尋（BM25 + 語意向量，RRF 合併）→ Gemini 重新排序 → 取前 3 塊
    ↓
Gemini 只根據這 3 塊寫回答，並標出引用
    ↓
引用檢查（引用了沒給它的資料 → 丟掉；沒有有效引用 → 拒答）
    ↓
回答護欄（「已核准」「保證」、具體補償金額 → 攔下，轉人工）
    ↓
回答＋出處
```

### 客服 Agent（V5，進行中）

```text
顧客問題 → Agent 想下一步 ─┬─ 用工具 → 看結果 → 再想
                          │    search_policy     查政策（上面整條 RAG）
                          │    get_order_status  查訂單（資料庫，只讀）
                          │    get_ticket_status 查工單（資料庫，只讀）
                          │    request_refund    提出退款申請 → 建立工單 → Triage → Risk Gate → 專人審核
                          └─ 可以回答了 → 回答護欄 → 回覆
邊界：最多 4 步（超過轉人工）、只能用清單上的工具、最後回答一樣過護欄
Agent 不能核准或執行退款，只能提出申請；退款一律由 Risk Gate 轉人工審核
```

## Key Features

### 1. Support Ticket Management

- 客戶、商品、訂單及客服案件資料模型
- 客服案件 CRUD
- 案件狀態與分類篩選
- Django Web UI
- REST API
- Authentication 與 Permission 控制

### 2. Rule-Based Triage

系統依據案件與訂單資訊評估：

- Severity：問題嚴重程度
- Impact：訂單影響程度
- Urgency：案件緊急程度
- Priority：綜合優先等級
- Human Requirement：是否需要人工介入

評估結果保存為 `TicketTriageDecision`。

Decision 採用不可變歷史紀錄設計，保留評估時的資料快照、分數、原因及規則版本。

### 3. Risk Gate & Automation

Risk Gate 決定案件後續處理路徑。

**Auto Handle**

僅允許符合既有規則的低風險資訊類案件執行有限度的內部動作。

目前不會自動退款、直接發送客服訊息或關閉案件。

**Human Review**

高優先級或需要人工授權的案件進入人工審核。

系統保存處理方式、審核原因及相關決策紀錄。

### 4. Gemini AI Assist

在既有 Rule-Based Workflow 基礎上整合 Google Gemini。

AI Assist 針對符合條件的人工審核案件產生：

- Summary：案件摘要
- Risk Notes：風險與處理注意事項
- Reply Draft：客服回覆草稿

AI 不直接核准退款、補償或繞過 Risk Gate。

系統透過 `TicketAIAssistRecord` 保存輸入快照、輸出結果、執行狀態、模型名稱及 Prompt 版本。

AI 呼叫失敗也會保留紀錄，讓人工審核流程可以繼續運作。

### 5. Decision History & Auditability

系統保存：

- TicketTriageDecision
- TriageRiskGateRecord
- TriageExecutionRecord
- TriageHumanReviewRecord
- TicketAIAssistRecord

藉此追蹤案件如何被評估、如何分流、執行了哪些動作，以及人工最終如何處理。

### 6. Operations Dashboard

提供營運決策統計、待人工審核案件及最近執行紀錄。

介面採用繁體中文與原生 CSS，呈現簡潔的營運管理介面。

### 7. RAG 客服政策問答（V4）

- 知識庫：`knowledge_base/policies/` 6 份客服政策（退款、配送、損壞缺件、補償、FAQ、原因代碼），依標題切成 26 塊
- 搜尋：BM25 關鍵字、Gemini Embedding 語意搜尋、混合搜尋（RRF）、Gemini 重新排序（Rerank）
- 兩層拒答：檢索拒答（相似度門檻 0.70）＋ 回答拒答（AI 判斷資料沒寫、或沒有有效引用）
- 引用檢查、回答護欄（程式比對承諾字眼與具體金額）
- 知識庫更新檢查：`index_manifest.json` 記錄每塊的內容指紋，文件改了沒重建索引時測試會失敗
- 評估：46 題人工標註題目 ＋ 10 題「知識庫沒有答案」題目；忠實度用 LLM-as-a-judge 逐句檢查
- Gemini 可靠性：逾時、自行重試、429 等待額度恢復、模型備援清單、重新排序失敗時降級為混合搜尋並列出題目

### 8. 客服 Agent（V5）

- `myapp/agent_service.py`：Agent 迴圈（想 → 用工具 → 看結果 → 再想）
- 整條 RAG 包成工具 `search_policy`
- 查訂單 `get_order_status`、查工單 `get_ticket_status`（`myapp/agent_tools.py`）：只讀、先檢查編號格式、不回傳姓名／電話／Email／地址
- 程式設下的邊界：步數上限 4、工具白名單、最後回答過護欄
- 提出退款申請 `request_refund`：Agent 唯一會寫資料的工具。建立退款工單（標明由 Agent 代顧客提出、內容為顧客原話），接上既有的 Triage 與 Risk Gate，一律轉人工審核；同一訂單已有處理中的退款申請時不重複建立（冪等），建立工單與 Risk Gate 在同一個資料庫交易中
- 提示詞規則：顧客說的事實以工具資料為準，對不上就不下結論；回覆不得承諾退款金額或時間
- Agent 評估：12 題情境題（`knowledge_base/eval/agent_cases.json`），每題標註一定要用／不可以用的工具與次數上限；`evaluate_agent` 比對工具軌跡，另計寫入判斷錯誤（上線標準：真的寫錯 0，AI 判斷錯另外追蹤）；會寫資料的工具用試跑（資料庫交易執行後復原）。第一次完整評估：工具選擇 11／12，寫入判斷錯誤 1 題（只是詢問卻提出申請），因此退款申請加上程式檢查：顧客沒有明確要求就不建單；重考後真的寫錯 0 題
- 成本：`myapp/usage.py` 依用途記錄 Gemini 實際呼叫次數（Agent 決策、向量、重新排序、寫回答），`ask_agent` 與評估都會顯示
- 出錯與安全（A5，`myapp/agent_security.py`）：問 Gemini 之前先用程式抓明顯的提示注入（忽略規則、換身分、要系統提示詞），抓到就轉人工、不花任何 Gemini 呼叫；同一個工具用同樣輸入重複執行（鬼打牆）就停下轉人工；工具出錯（例如資料庫錯誤）不再讓程式中斷，記錄錯誤後轉人工，錯誤細節不給 AI 也不給顧客。這些防線都寫在程式裡、沒有改提示詞，所以原本的快取仍然有效
- 評估新增 a13（明顯的提示注入，應轉人工）、a14（偽裝成系統通知的注入，程式抓不到，靠退款申請的程式檢查擋下），共 14 題。A5 評估結果：工具選擇 13／14，AI 判斷錯 1 題（a14，被程式擋下），真的寫錯 0
- **客服人員助理（A6，Agent Assist，`myapp/agent_assist.py`）**：Agent 接回營運流程。人工審核頁面多了「Agent 草擬回覆」按鈕：Agent 讀工單（顧客原話＋訂單編號），只用只讀工具查政策、查訂單，寫出回覆草稿並存成 `AgentDraftRecord`（保留每一步的想法、工具、查到的資料與 Gemini 呼叫次數）。草稿不會自動寄出，也不能提出或核准退款；要不要退款仍由客服人員在同一頁的人工審核表單決定。Agent 或 Gemini 失敗時只顯示提示，人工審核照常進行。終端機版：`python manage.py draft_reply <工單編號>`
- 查訂單時一併回傳這張訂單最新的退款申請進度（等待專人審核／專人已審核），顧客只記得訂單編號也能查到退款進度；評估新增 a15，共 15 題
- 評估用**固定的考試資料**：`evaluate_agent` 開始時在資料庫交易裡建考試專用的訂單和工單（EVAL-O001／EVAL-O002／工單 900001），工具裡的「現在」固定在同一天，考完全部復原。分數不再受練習資料和日期影響，快取也不會每天失效

## Technology Stack

| Category | Technology |
|---|---|
| Backend | Python, Django |
| REST API | Django REST Framework |
| Database | SQLite（目前開發與展示環境） |
| ORM | Django ORM |
| AI Integration | Google Gemini API、Google GenAI SDK |
| AI Output Validation | Pydantic |
| Embedding | Gemini Embedding（gemini-embedding-001，768 維） |
| Retrieval | BM25、Cosine Similarity、RRF（Reciprocal Rank Fusion）、LLM Rerank |
| RAG / Agent Evaluation | Hit Rate@3、MRR、引用正確率、誤拒／誤答、忠實度（LLM-as-a-judge）、Agent 工具選擇正確率、寫入判斷錯誤、每題 Gemini 呼叫次數 |
| Frontend | Django Templates、HTML、CSS |
| Authentication | Django Auth、DRF Authentication |
| Testing | Django TestCase、APITestCase、Mock |
| Version Control | Git、GitHub |

## Project Evolution

| Version | Focus | Status |
|---|---|---|
| V0 | Models、CRUD、Web UI | Completed |
| V1 | REST API、Authentication、Permission | Completed |
| V2 | Rule-Based Workflow、Risk Gate、Automation | Completed |
| V2.0.1 | Reliability Hardening、Data Consistency | Completed |
| V3 Lite | Gemini AI Assist、Human-in-the-Loop | Core Implemented |
| Finalization | Demo Data、E2E Verification、Documentation | In Progress |
| V4 | RAG 客服政策問答：搜尋、拒答、引用、護欄、評估 | Completed（2026-12） |
| V5 | 客服 Agent：工具呼叫、人工核准、Agent 評估、安全 | Completed（A1–A6，2026-12） |

## Demo Data & Workflow

為了驗證多種營運情境，專案建立可重複執行的 Demo Data 初始化工具。

目前 Demo 資料包含：

| Data | Count |
|---|---:|
| Customer | 30 |
| Product | 15 |
| Order | 60 |
| OrderItem | 115 |
| SupportTicket | 40 |

其中：

- 34 筆案件已透過正式 Workflow 完成 Triage。
- 13 筆進入 Auto Handle。
- 21 筆進入 Human Review。
- 6 筆保留為現場操作案件。

系統使用 Django Management Command 管理 Demo 資料。

```bash
python manage.py seed_demo --with-tickets
```

預覽 Demo Triage：

```bash
python manage.py seed_demo_triage
```

正式執行：

```bash
python manage.py seed_demo_triage --execute
```

批次工具包含資料一致性檢查、Decision 防重複保護與資料庫交易保護。

請注意：Demo 指令會操作目前設定的資料庫，應僅在適當的本機或獨立展示環境使用。

## Verified Scenarios

**Auto Handle**

低風險資訊詢問經過規則評估後，執行允許的內部處理動作，將案件從 `open` 更新為 `in_progress`，並保存 Execution Record。

**AI-Assisted Human Review**

高風險商品缺失案件經 Risk Gate 進入人工審核，Gemini 成功產生案件摘要、風險提醒與客服回覆草稿。

**AI Failure Handling**

配送補償案件遭遇 Gemini HTTP 504，系統保留失敗紀錄，人工仍可完成審核並記錄處理原因。

## RAG Evaluation Results

評估資料：46 題有答案的題目（含 6 題原因代碼題）＋ 10 題知識庫沒有答案的題目。

**檢索（Hit Rate@3 / MRR）**

| 方法 | Hit Rate@3 | MRR |
|---|---:|---:|
| 關鍵字 BM25 | 82.6% | 0.728 |
| 語意搜尋 | 100% | 0.989 |
| 混合搜尋 | 97.8% | 0.912 |
| 混合搜尋＋重新排序（採用） | 100% | 0.967 |

**回答（2026-12-09）**

- 引用正確 44 題、錯誤 0 題
- 知識庫沒有答案的 10 題：10 題都拒答，誤答 0 題
- 誤拒 2 題（q18、q45，相似度略低於 0.70 門檻）
- 忠實度 88.5%（審核 44 題、87 句主張）。人工複查審核員挑出的 10 題：2 題真的不忠實，其中替顧客算出購物金金額的 q34 已由護欄攔下；其餘多為審核員太嚴

RAG 相關指令（需要 `GEMINI_API_KEY`）：

```bash
python manage.py ask_rag "錢什麼時候會回到我的卡裡？"
python manage.py evaluate_retrieval
python manage.py evaluate_refusal
python manage.py evaluate_answers
python manage.py evaluate_faithfulness
python manage.py check_knowledge        # 改了政策文件後執行
python manage.py ask_agent "耳機壞了要怎麼處理？退款多久會到？"
python manage.py evaluate_agent        # Agent 工具選擇評估（寫入用試跑）
python manage.py draft_reply 2         # 請 Agent 替工單 2 草擬回覆（和工單頁按鈕相同）
```

## Testing & Reliability

截至 2026-12-15：

- Django Full Test Suite：**265 / 265 PASS**（2026-10-22 為 84；新增的測試涵蓋 RAG 與 Agent，以假的 AI 取代 Gemini，不需要網路）
- Django System Check：**0 issues**
- 完成 Decision / Risk Gate 一對一資料驗證
- 完成 Auto Handle 與 Human Review 核心 E2E 驗證
- 完成 AI Record 持久化與重新顯示驗證

開發過程重視：

- Regression Testing
- Data Consistency
- Permission Control
- Immutable Decision History
- Protected Delete
- Transaction Safety
- Failure Traceability
- Human-in-the-Loop

## Current Limitations

- 目前使用 SQLite 作為本機開發與展示資料庫。
- Gemini API 可能出現服務端逾時或 HTTP 5xx 錯誤。
- AI 回覆草稿需要人工確認，不可直接視為已完成的處理承諾。
- Demo Ticket 的等待時間會持續變化，正式展示前需要重新準備時間基準。
- 正式部署、監控及完整 Production Hardening 尚未完成。
- 拒答門檻 0.70 的安全距離很小（沒答案題目最高 0.687），有答案的 q06、q33 也緊貼門檻，上線後要觀察。
- 回答護欄用字詞比對，會有誤攔與漏攔，不能取代人工審核。
- 忠實度檢查只在評估時執行，不是每個回答都檢查。
- Gemini 免費額度常遇到 429／503，評估指令可能需要分次執行（已審核的題目有快取）。
- 客服 Agent 的查訂單工具目前沒有驗證「問的人是不是訂購人」，因此工具只回傳狀態、日期、商品，不回個資；退款申請一律由專人審核，專人可在審核時確認身分。A5 已分析這個風險，是否在上線前加入身分驗證待決定。
- 客服 Agent 目前是單輪對話：顧客說要退款就直接建立申請，不會先確認；每週抽查誤建率，超過一成就改成先確認。
- 提示注入的程式檢查只抓常見說法，換個說法就能繞過；真正的保護是後面幾道防線（Agent 沒有真的退款的工具、退款申請的程式檢查、Risk Gate 一律轉人工）。

## Project Status

V3 Lite 核心功能已完成。V4 RAG 客服政策問答已完成，並有完整評估數字；V5 客服 Agent 已完成（A1 Agent 迴圈與 RAG 工具、A2 查訂單／查工單工具、A3 退款申請接上 Risk Gate 人工審核、A4 Agent 評估與成本計數、A5 出錯與安全、A6 客服人員助理（Agent 接回人工審核頁面）已完成）。

本專案重點在於展示如何將業務規則、API、資料庫、Workflow、自動化與 AI Assist 整合為一套具備風險控制及可追溯性的營運系統。
