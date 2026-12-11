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


def days_since(moment):
    return (timezone.now() - moment).days


def get_order_status(order_number):
    """查一張訂單的狀態。只回狀態、日期、商品，不回個資。"""

    from .models import Order, OrderItem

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
    return (
        f"訂單 {order.order_number}：狀態「{order.get_status_display()}」；"
        f"下單日期 {order.order_date:%Y-%m-%d}（{days_since(order.order_date)} 天前）；"
        f"商品：{item_text}。"
    )


def get_ticket_status(ticket_id):
    """查一張客服工單的處理進度。只回進度，不回顧客寫的內容和個資。"""

    from .models import SupportTicket

    text = ticket_id.strip().strip("「」\"'#").replace("工單", "").strip()
    if not text.isdigit():
        return f"「{ticket_id}」不是有效的工單編號（工單編號是數字，例如 12）。請向顧客確認。"

    ticket = SupportTicket.objects.filter(pk=int(text)).select_related("order").first()
    if ticket is None:
        return f"查不到工單 {text}。請請顧客確認工單編號。"

    progress = f"工單 {ticket.pk}：{ticket.get_category_display()}，狀態「{ticket.get_status_display()}」"
    decision = ticket.triage_decisions.order_by("-id").first()
    gate = getattr(decision, "risk_gate_record", None) if decision else None
    if gate is not None and gate.route == "human_review":
        progress += "，已轉交專人審核"
    return f"{progress}；建立於 {ticket.created_at:%Y-%m-%d}（{days_since(ticket.created_at)} 天前）。"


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
