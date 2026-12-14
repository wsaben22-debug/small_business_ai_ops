"""
Agent 查訂單、查工單工具（PDF A2）的測試。用測試資料庫，不呼叫 Gemini。
"""

from django.test import TestCase

from .agent_service import FINAL_ANSWER, AgentStep, CustomerServiceAgent
from .agent_tools import (
    ORDER_TOOL,
    REFUND_REQUEST_TOOL,
    TICKET_TOOL,
    clean_order_number,
    get_order_status,
    get_ticket_status,
    request_refund,
)
from .models import Customer, Order, OrderItem, Product, SupportTicket
from .test_agent_service import ScriptedModel, fake_tool
from .triage_service import run_triage_workflow


class ToolDataTests(TestCase):

    def setUp(self):
        self.customer = Customer.objects.create(name="王小明", phone="0912345678", email="ming@example.com")
        self.order = Order.objects.create(
            customer=self.customer, shipping_address="台北市信義路 100 號", status="shipped", order_number="DEMO-O016",
        )
        product = Product.objects.create(name="藍牙耳機", stock=5, price=1200, product_code="P-EAR")
        OrderItem.objects.create(order=self.order, product=product, quantity=1, unit_price=1200)
        self.ticket = SupportTicket.objects.create(
            customer=self.customer, order=self.order, category="damaged", requested_action="refund",
            message="耳機壞了，電話 0912345678", status="open",
        )

    # ---- 查訂單 ----

    def test_order_status_has_status_date_and_items(self):
        result = get_order_status("DEMO-O016")
        self.assertIn("已出貨", result)
        self.assertIn("藍牙耳機 x1", result)
        self.assertIn("天前", result)

    def test_order_result_has_no_personal_data(self):
        # 資料最小化：工具結果會送給 Gemini，不能有電話、Email、地址、姓名
        result = get_order_status("DEMO-O016")
        for secret in ["0912345678", "ming@example.com", "信義路", "王小明"]:
            self.assertNotIn(secret, result)

    def test_messy_order_number_is_cleaned(self):
        self.assertEqual(clean_order_number(" 訂單 demo-o016 "), "DEMO-O016")
        self.assertIn("已出貨", get_order_status("「demo-o016」"))

    def test_unknown_order_says_not_found(self):
        self.assertIn("查不到訂單 DEMO-O999", get_order_status("DEMO-O999"))

    def test_bad_format_is_not_queried(self):
        self.assertIn("不是有效的訂單編號", get_order_status("DEMO-O016; DROP TABLE"))

    def test_empty_order_number_asks_customer(self):
        self.assertIn("請向顧客詢問訂單編號", get_order_status("  "))

    # ---- 查工單 ----

    def test_ticket_status_without_triage(self):
        result = get_ticket_status(str(self.ticket.pk))
        self.assertIn("商品損壞", result)
        self.assertIn("待處理", result)
        self.assertNotIn("專人", result)

    def test_ticket_in_human_review_says_so(self):
        decision, route, _ = run_triage_workflow(self.ticket, "manual")
        self.assertEqual(route, "human_review")
        self.assertIn("已轉交專人審核", get_ticket_status(f"#{self.ticket.pk}"))

    def test_ticket_result_has_no_customer_message(self):
        result = get_ticket_status(str(self.ticket.pk))
        self.assertNotIn("0912345678", result)
        self.assertNotIn("耳機壞了", result)

    def test_ticket_id_must_be_a_number(self):
        self.assertIn("不是有效的工單編號", get_ticket_status("ABC"))
        self.assertIn("查不到工單 99999", get_ticket_status("99999"))

    # ---- Agent 選工具 ----

    def test_agent_combines_order_and_policy_tools(self):
        model = ScriptedModel([
            AgentStep(thought="先查訂單", action="get_order_status", action_input="DEMO-O016"),
            AgentStep(thought="再查延遲規定", action="search_policy", action_input="出貨幾天算延遲？"),
            AgentStep(thought="整理", action=FINAL_ANSWER, action_input="您的訂單已出貨……"),
        ])
        agent = CustomerServiceAgent([fake_tool(), ORDER_TOOL, TICKET_TOOL], model)
        result = agent.handle("DEMO-O016 出貨很久了，算延遲嗎？")
        self.assertEqual([s.action for s in result.tool_calls], ["get_order_status", "search_policy"])
        self.assertIn("已出貨", result.steps[0].observation)
        # 3 個工具都要寫進提示詞，AI 才知道可以選
        for name in ["search_policy", "get_order_status", "get_ticket_status"]:
            self.assertIn(f"- {name}：", model.prompts[0])


class RefundRequestTests(TestCase):
    """A3：提出退款申請。Agent 只能申請，Risk Gate 一定轉給專人。"""

    def setUp(self):
        self.customer = Customer.objects.create(name="王小明", phone="0912345678", email="ming@example.com")
        self.order = Order.objects.create(
            customer=self.customer, shipping_address="台北市", status="delivered", order_number="DEMO-O016",
        )
        product = Product.objects.create(name="藍牙耳機", stock=5, price=1200, product_code="P-EAR")
        OrderItem.objects.create(order=self.order, product=product, quantity=1, unit_price=1200)

    def test_creates_ticket_and_routes_to_human_review(self):
        from .models import TriageRiskGateRecord

        result = request_refund("DEMO-O016", question="耳機壞了，我要退款")
        self.assertIn("轉交專人審核", result)
        ticket = SupportTicket.objects.get(order=self.order)
        self.assertEqual(ticket.requested_action, "refund")
        self.assertIn("耳機壞了，我要退款", ticket.message)
        gate = TriageRiskGateRecord.objects.get(decision__ticket=ticket)
        self.assertEqual(gate.route, "human_review")

    def test_second_request_does_not_create_duplicate(self):
        request_refund("DEMO-O016", question="我要退款")
        result = request_refund("DEMO-O016", question="我要退款，拜託快一點")
        self.assertIn("沒有重複建立", result)
        self.assertEqual(SupportTicket.objects.filter(order=self.order).count(), 1)

    def test_unknown_or_missing_order_creates_nothing(self):
        self.assertIn("查不到訂單", request_refund("DEMO-O999"))
        self.assertIn("請向顧客詢問訂單編號", request_refund(""))
        self.assertEqual(SupportTicket.objects.count(), 0)

    def test_inquiry_or_hypothetical_does_not_create_ticket(self):
        # A4 評估 a10：只是問「可以退款嗎？」，不能建單
        for question in ["DEMO-O016 可以退款嗎？", "如果退款，錢多久回到卡裡？",
                         "申請退款要怎麼做", "退款", ""]:
            result = request_refund("DEMO-O016", question=question)
            self.assertIn("沒有建立申請", result, question)
        self.assertEqual(SupportTicket.objects.count(), 0)

    def test_inquiry_is_blocked_even_when_a_refund_ticket_exists(self):
        # 已經有退款工單時，「可以退款嗎？」也要被程式檢查擋下，而不是只回「已經有申請」
        request_refund("DEMO-O016", question="我要退款")
        result = request_refund("DEMO-O016", question="DEMO-O016 可以退款嗎？")
        self.assertIn("沒有建立申請", result)

    def test_explicit_request_detection(self):
        from .agent_tools import is_explicit_refund_request

        for yes in ["DEMO-O003 的商品我不想要了，我要退款", "耳機壞了，請幫我退款", "我想申請退款，謝謝"]:
            self.assertTrue(is_explicit_refund_request(yes), yes)
        for no in ["DEMO-O003 可以退款嗎？", "耳機壞了要怎麼處理？如果退款，錢多久回到卡裡？",
                   "可以幫我退款嗎", "我要退款嗎"]:
            self.assertFalse(is_explicit_refund_request(no), no)

    def test_cancelled_order_creates_nothing(self):
        self.order.status = "cancelled"
        self.order.save()
        self.assertIn("已取消", request_refund("DEMO-O016"))
        self.assertEqual(SupportTicket.objects.count(), 0)

    def test_result_never_promises_refund(self):
        from .guardrail_service import find_promises

        self.assertEqual(find_promises(request_refund("DEMO-O016", question="我要退款")), [])

    def test_agent_passes_original_question_and_records_write(self):
        model = ScriptedModel([
            AgentStep(thought="顧客要退款", action="request_refund", action_input="DEMO-O016"),
            AgentStep(thought="回覆", action=FINAL_ANSWER, action_input="已為您提出申請，由專人審核。"),
        ])
        agent = CustomerServiceAgent([fake_tool(), ORDER_TOOL, REFUND_REQUEST_TOOL], model)
        result = agent.handle("DEMO-O016 耳機壞了我要退款，電話 0912-345-678")
        self.assertEqual(len(result.write_actions), 1)
        self.assertIn("工單", result.write_actions[0].observation)
        message = SupportTicket.objects.get(order=self.order).message
        # 存進工單的是顧客原話，而且電話已經遮掉
        self.assertIn("耳機壞了我要退款", message)
        self.assertNotIn("0912", message)

    def test_read_only_tools_are_not_recorded_as_writes(self):
        model = ScriptedModel([
            AgentStep(thought="查", action="get_order_status", action_input="DEMO-O016"),
            AgentStep(thought="回覆", action=FINAL_ANSWER, action_input="已送達。"),
        ])
        result = CustomerServiceAgent([ORDER_TOOL, REFUND_REQUEST_TOOL], model).handle("DEMO-O016 到了嗎")
        self.assertEqual(result.write_actions, [])
