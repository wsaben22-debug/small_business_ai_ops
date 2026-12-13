"""
Agent 查訂單、查工單工具（PDF A2）的測試。用測試資料庫，不呼叫 Gemini。
"""

from django.test import TestCase

from .agent_service import FINAL_ANSWER, AgentStep, CustomerServiceAgent
from .agent_tools import ORDER_TOOL, TICKET_TOOL, clean_order_number, get_order_status, get_ticket_status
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
