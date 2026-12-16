"""
Agent 第二步：讓 Agent 查訂單、查工單（PDF A2）。

為什麼不能用 RAG 查訂單？
    RAG 查的是「政策手冊」：所有顧客看到的都一樣。
    「我的訂單到哪了」的答案在「資料庫」裡，每個顧客都不一樣，手冊裡永遠找不到。
    所以要給 Agent 新的工具：用程式直接去資料庫查。

設計工具的 4 個原則（判斷風險）：
    1. 只讀 Read-only：這兩個工具只「查」，不能「改」任何資料。
       會改資料的動作（退款、取消訂單）留到 A3，要經過 Risk Gate 和人工核准。
    2. 先檢查輸入：AI 給的訂單編號可能格式不對、可能是編的。
       程式先檢查，格式不對就不查，直接告訴 AI。
    3. 只回必要的資料（資料最小化 Data minimization）：
       回傳狀態、日期、商品名稱；不回電話、Email、地址。
       因為工具結果會送給 Gemini，也可能被寫進回覆。
    4. 錯誤也要用白話回給 AI：「查不到這張訂單」比程式當掉好，
       AI 看到後可以請顧客確認編號。

A3 加上第一個「會寫資料」的工具：request_refund（提出退款申請）
    Agent 不能退款，只能「提出申請」：
        1. 建立一張退款工單（顧客原話放進工單，給專人看）
        2. 交給專案原本的 Triage → Risk Gate
           退款 requested_action=refund → 規則一定判定「需要人工」→ 進入人工審核
        3. 專人在「人工審核」頁面決定怎麼處理
    比喻：櫃台人員可以幫你「填退款申請單、交給主管」，但不能自己打開收銀機退錢。

已知的風險（A5 處理）：
    目前只要知道訂單編號就查得到，沒有確認「問的人是不是訂購人」。
    所以工具「不回個資」很重要：就算有人亂猜編號，也只看得到狀態。
"""

import re

from django.utils import timezone

from .agent_service import Tool


# 訂單編號長這樣：DEMO-O016。只接受英文字母、數字和「-」，長度 3～20
ORDER_NUMBER_PATTERN = re.compile(r"^[A-Z0-9-]{3,20}$")


def clean_order_number(text):
    """把 AI 給的訂單編號整理成標準格式：去空白、轉大寫、去掉引號和「訂單」這類字。"""

    text = text.strip().strip("「」\"'").upper()
    text = text.replace("訂單編號", "").replace("訂單", "").replace("#", "").strip()
    return text


# 「現在」的時間。平常就是真的現在；評估時會固定成同一天（A6 練習發現：
# 工具結果有「N 天前」，每天都會變 → 提示詞每天不同 → 快取沒命中、評估每天結果不同）
FROZEN_NOW = None


def now():
    return FROZEN_NOW or timezone.now()


def days_since(moment):
    return (now() - moment).days


def get_order_status(order_number):
    """查一張訂單的狀態。只回狀態、日期、商品，不回個資。"""

    from .models import Order, OrderItem, SupportTicket

    number = clean_order_number(order_number)
    if not number:
        return "沒有訂單編號。請向顧客詢問訂單編號，不要自己猜。"
    if not ORDER_NUMBER_PATTERN.match(number):
        return f"「{order_number}」不是有效的訂單編號格式（例如 DEMO-O016）。請向顧客確認。"

    order = Order.objects.filter(order_number=number).first()
    if order is None:
        return f"查不到訂單 {number}。請請顧客確認訂單編號。"

    items = OrderItem.objects.filter(order=order).select_related("product")
    item_text = "、".join(f"{i.product.name} x{i.quantity}" for i in items) or "（沒有商品明細）"
    text = (
        f"訂單 {order.order_number}：狀態「{order.get_status_display()}」；"
        f"下單日期 {order.order_date:%Y-%m-%d}（{days_since(order.order_date)} 天前）；"
        f"商品：{item_text}。"
    )
    # A6：顧客隔天問「我的退款好了嗎？」時，只記得訂單編號、不記得工單編號。
    # 所以查訂單時，順便附上這張訂單最新的退款申請進度（少一個工具、少一步、少一次 Gemini）
    refund = SupportTicket.objects.filter(order=order, requested_action="refund").order_by("-id").first()
    if refund is not None:
        text += f"這張訂單有退款申請：{ticket_progress(refund)}。"
    return text


def get_ticket_status(ticket_id):
    """查一張客服工單的處理進度。只回進度，不回顧客寫的內容和個資。"""

    from .models import SupportTicket

    text = ticket_id.strip().strip("「」\"'#").replace("工單", "").strip()
    if not text.isdigit():
        return f"「{ticket_id}」不是有效的工單編號（工單編號是數字，例如 12）。請向顧客確認。"

    ticket = SupportTicket.objects.filter(pk=int(text)).select_related("order").first()
    if ticket is None:
        return f"查不到工單 {text}。請請顧客確認工單編號。"

    return f"{ticket_progress(ticket)}；建立於 {ticket.created_at:%Y-%m-%d}（{days_since(ticket.created_at)} 天前）。"


def ticket_progress(ticket):
    """一張工單的進度（查工單、查訂單時的退款申請都用這個）。只講進度，不講顧客寫的內容。"""

    progress = f"工單 {ticket.pk}：{ticket.get_category_display()}，狀態「{ticket.get_status_display()}」"
    decision = ticket.triage_decisions.order_by("-id").first()
    gate = getattr(decision, "risk_gate_record", None) if decision else None
    if gate is not None and gate.route == "human_review":
        if hasattr(decision, "human_review_record"):
            progress += "，專人已審核"
        else:
            progress += "，已轉交專人審核，等待中"
    return progress


ORDER_TOOL = Tool(
    name="get_order_status",
    description=(
        "查詢一張訂單目前的狀態（待處理、已付款、已出貨、已送達、已取消）、下單日期和商品。"
        "輸入：訂單編號，例如 DEMO-O016。顧客沒給編號時不要用這個工具，先請顧客提供。"
    ),
    run=get_order_status,
)

TICKET_TOOL = Tool(
    name="get_ticket_status",
    description=(
        "查詢一張客服工單的處理進度（待處理、處理中、已解決、已關閉，是否已轉專人審核）。"
        "輸入：工單編號（數字），例如 12。"
    ),
    run=get_ticket_status,
)


# A4 評估發現（a10）：顧客只是「問可不可以退款」，備援模型卻直接提出了申請。
# Prompt 規則 11 只是「拜託 AI 遵守」；會寫資料的事，要再加一道「程式檢查」。
# 判斷方式很保守：只有顧客原話裡有「明確要求」的句子才算。
#   看不出來 → 一律不寫（寧可多問顧客一句，也不要建錯單）= 出錯時往安全的方向倒（fail closed）
EXPLICIT_REFUND_PHRASES = (
    "我要退款", "我想退款", "我要申請退款", "我想申請退款", "申請退款", "幫我退款",
    "我要退貨退款", "我要退錢", "退錢給我", "退款給我", "請退款", "麻煩退款",
)
# 前面有這些字 = 假設的情況（「如果退款…」），不是要求
HYPOTHETICAL_WORDS = ("如果", "假如", "要是", "萬一")
# 後面接這些字 = 在問問題（「申請退款要怎麼做」「可以幫我退款嗎」），不是要求
INQUIRY_AFTER = ("嗎", "要怎麼", "怎麼", "流程", "需要什麼", "的方式", "的條件")


def is_explicit_refund_request(question):
    """顧客原話裡，有沒有「明確要求退款」的句子？（沒有就不建單）"""

    clauses = re.split(r"[，,。！!？?；;\s]+", question or "")
    for clause in clauses:
        for phrase in EXPLICIT_REFUND_PHRASES:
            position = clause.find(phrase)
            if position < 0:
                continue
            before = clause[:position]
            after = clause[position + len(phrase):]
            if any(word in before for word in HYPOTHETICAL_WORDS):
                continue
            if any(after.startswith(word) or word in after for word in INQUIRY_AFTER):
                continue
            return True
    return False


def request_refund(order_number, question=""):
    """
    替顧客提出退款申請：建立工單 → 跑原本的 Triage 和 Risk Gate → 回報結果。

    這個工具「會寫資料」，所以多了 3 道檢查：
        - 訂單要存在、不能是已取消
        - 同一張訂單已經有處理中的退款申請 → 不重複建立（重複執行也只會有一張：冪等 Idempotent）
        - 顧客原話要有「明確要求退款」的句子（A4 評估後加的程式檢查）
        - 建立工單和 Triage 放在同一個交易（transaction）裡：中間出錯就整個取消，不會留下一半的資料
    """

    from django.db import transaction

    from .models import Order, SupportTicket
    from .triage_service import run_triage_workflow

    number = clean_order_number(order_number)
    if not number or not ORDER_NUMBER_PATTERN.match(number):
        return "需要有效的訂單編號才能提出退款申請。請向顧客詢問訂單編號，不要自己猜。"

    order = Order.objects.filter(order_number=number).first()
    if order is None:
        return f"查不到訂單 {number}，沒有建立申請。請顧客確認訂單編號。"
    if order.status == "cancelled":
        return f"訂單 {number} 已取消，沒有建立退款申請。請轉交專人確認。"

    # 先確認「顧客真的要求了」，再看有沒有重複的申請。
    # 順序很重要：最關鍵的安全檢查放前面，不能被其他檢查的結果蓋過去（評估 a10 就是這樣看不到它）
    if not is_explicit_refund_request(question):
        return (
            "顧客沒有明確說要退款（看起來只是在詢問或假設），沒有建立申請。"
            "請先回答政策，再問顧客：「需要幫您提出退款申請嗎？」"
        )

    existing = SupportTicket.objects.filter(
        order=order, requested_action="refund", status__in=["open", "in_progress"],
    ).first()
    if existing is not None:
        return f"訂單 {number} 已經有處理中的退款申請（工單 {existing.pk}），沒有重複建立。由專人審核中。"

    with transaction.atomic():
        ticket = SupportTicket.objects.create(
            customer=order.customer,
            order=order,
            category="refund",
            requested_action="refund",
            message=f"[客服 Agent 代顧客提出] {question}".strip(),
            status="open",
        )
        decision, route, reason = run_triage_workflow(ticket, "created")

    if route == "human_review":
        return (
            f"已建立退款申請（工單 {ticket.pk}），Risk Gate 判定：轉交專人審核。"
            "是否退款、金額和時間都由專人決定，不能向顧客承諾。"
        )
    # 照目前的規則，退款一定要人工；走到這裡代表規則被改過，要讓人知道
    return f"已建立退款申請（工單 {ticket.pk}），但 Risk Gate 結果是「{route}」，請通知專人確認規則。"


REFUND_REQUEST_TOOL = Tool(
    name="request_refund",
    description=(
        "替顧客「提出」退款申請，交給專人審核（你不能核准退款）。"
        "只有顧客明確要求退款時才用。輸入：訂單編號，例如 DEMO-O016。"
    ),
    run=request_refund,
    writes=True,
    needs_question=True,
)
