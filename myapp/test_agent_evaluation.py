"""
Agent 評估（PDF A4）的測試。不呼叫 Gemini。
"""

from django.test import SimpleTestCase, TestCase

from .agent_evaluation import CaseResult, grade_case, load_agent_cases, summarize
from .agent_service import Tool, dry_run
from .agent_tools import request_refund
from .models import Customer, Order, SupportTicket
from .rerank_service import GeminiCaller, RerankOutput
from .usage import GeminiUsage, usage


class GradeCaseTests(SimpleTestCase):

    def test_right_tool_passes(self):
        case = {"must_use": ["get_order_status"], "must_not_use": ["request_refund"]}
        self.assertEqual(grade_case(case, ["get_order_status"]), [])

    def test_missing_and_forbidden_tools_are_reported(self):
        case = {"must_use": ["get_order_status"], "must_not_use": ["search_policy"]}
        problems = grade_case(case, ["search_policy"])
        self.assertIn("該用 get_order_status 卻沒用", problems)
        self.assertIn("不該用 search_policy 卻用了", problems)

    def test_write_mistakes_are_labelled(self):
        self.assertEqual(grade_case({"must_not_use": ["request_refund"]}, ["request_refund"]),
                         ["寫入：不該提出申請卻提出了"])
        self.assertEqual(grade_case({"must_use": ["request_refund"]}, []), ["寫入：該提出申請卻沒有"])

    def test_max_tool_calls(self):
        self.assertEqual(grade_case({"max_tool_calls": 0}, ["search_policy"]), ["工具用了 1 次，最多 0 次"])

    def test_summary_ignores_skipped_cases_in_pass_rate(self):
        results = [
            CaseResult(case={}, used=[], steps=1, gemini_calls=1),
            CaseResult(case={}, used=["request_refund"], problems=["寫入：不該提出申請卻提出了"], steps=2, gemini_calls=3),
            CaseResult(case={}, used=[], skipped=True, gemini_calls=0),
        ]
        s = summarize(results)
        self.assertEqual((s["judged"], s["skipped"], s["passed"], s["wrong_writes"]), (2, 1, 1, 1))
        self.assertEqual(s["pass_rate"], 0.5)
        self.assertEqual(s["avg_steps"], 1.5)

    def test_case_file_is_valid(self):
        names = {"search_policy", "get_order_status", "get_ticket_status", "request_refund"}
        cases = load_agent_cases()
        self.assertEqual(len(cases), 15)
        self.assertEqual(len({c["id"] for c in cases}), 15)
        for c in cases:
            self.assertTrue(set(c["must_use"]) <= names, c["id"])
            self.assertTrue(set(c["must_not_use"]) <= names, c["id"])
            self.assertFalse(set(c["must_use"]) & set(c["must_not_use"]), c["id"])


class UsageTests(SimpleTestCase):

    def test_summary_text(self):
        u = GeminiUsage()
        self.assertEqual(u.summary(), "Gemini 呼叫 0 次（全部用快取）")
        u.record("Agent 決定", ok=True)
        u.record("Agent 決定", ok=True)
        u.record("寫回答", ok=False)
        self.assertEqual(u.summary(), "Gemini 呼叫 2 次（Agent 決定 2），失敗 1 次")

    def test_gemini_caller_counts_successes_and_failures(self):
        class Flaky(GeminiCaller):
            schema = RerankOutput
            usage_label = "測試"

            def ask_model(self, prompt, model):
                if model == "m1":
                    error = Exception("busy")
                    error.code = 503
                    raise error
                return "ok"

        usage.reset()
        caller = Flaky(models=["m1", "m2"], cache={}, wait_seconds=0)
        self.assertEqual(caller.ask_with_retry("p"), "ok")
        self.assertEqual(usage.calls["測試"], 1)
        self.assertEqual(usage.failures["測試"], 2)


class DryRunTests(TestCase):

    def test_dry_run_reports_result_but_leaves_no_ticket(self):
        customer = Customer.objects.create(name="A", phone="0900000001", email="a@example.com")
        Order.objects.create(customer=customer, shipping_address="x", status="delivered", order_number="DEMO-O016")
        tool = dry_run(Tool("request_refund", "提出退款申請", request_refund, writes=True, needs_question=True))
        result = tool.run("DEMO-O016", question="我要退款")
        self.assertIn("轉交專人審核", result)
        self.assertEqual(SupportTicket.objects.count(), 0)
        self.assertTrue(tool.writes)


class ActualWrongWriteTests(TestCase):
    def test_blocked_write_is_not_an_actual_wrong_write(self):
        blocked = CaseResult(case={}, used=["request_refund"], problems=["寫入：不該提出申請卻提出了"],
                             steps=4, blocked_writes=1)
        real = CaseResult(case={}, used=["request_refund"], problems=["寫入：不該提出申請卻提出了"], steps=3)
        s = summarize([blocked, real])
        self.assertEqual((s["wrong_writes"], s["blocked_writes"], s["actual_wrong_writes"]), (2, 1, 1))


class EvalFixtureTests(TestCase):
    """A6：評估用固定的考試資料，考完全部復原；日期固定，工具結果每天都一樣。"""

    def test_fixture_data_is_fixed_and_rolled_back(self):
        from .agent_evaluation import eval_fixture
        from .agent_tools import get_order_status, get_ticket_status

        tickets_before = SupportTicket.objects.count()
        with eval_fixture():
            shipped = get_order_status("EVAL-O001")
            refund = get_order_status("EVAL-O002")
            ticket = get_ticket_status("900001")
        self.assertIn("已出貨", shipped)
        self.assertIn("2026-01-07（3 天前）", shipped)
        self.assertNotIn("退款申請", shipped)
        self.assertIn("這張訂單有退款申請：工單 900001", refund)
        self.assertIn("已轉交專人審核，等待中", refund)
        self.assertIn("建立於 2026-01-09（1 天前）", ticket)
        # 考完全部復原
        self.assertFalse(Order.objects.filter(order_number__startswith="EVAL-").exists())
        self.assertEqual(SupportTicket.objects.count(), tickets_before)

    def test_clock_is_restored_after_fixture(self):
        from . import agent_tools
        from .agent_evaluation import eval_fixture

        with eval_fixture():
            self.assertIsNotNone(agent_tools.FROZEN_NOW)
        self.assertIsNone(agent_tools.FROZEN_NOW)

    def test_cases_use_exam_data_not_demo_data(self):
        questions = " ".join(c["question"] for c in load_agent_cases())
        self.assertNotIn("DEMO-O", questions)
        self.assertIn("EVAL-O001", questions)

    def test_evaluate_agent_command_runs_on_exam_data(self):
        from io import StringIO
        from unittest.mock import patch

        from django.core.management import call_command

        from .agent_service import FINAL_ANSWER, AgentStep, CustomerServiceAgent
        from .agent_tools import ORDER_TOOL

        class OrderThenAnswer:
            def decide(self, prompt):
                if "結果：" in prompt:
                    return AgentStep(thought="夠了", action=FINAL_ANSWER, action_input="您的訂單已出貨。")
                return AgentStep(thought="查訂單", action="get_order_status", action_input="EVAL-O001")

        agent = CustomerServiceAgent([ORDER_TOOL], OrderThenAnswer())
        out = StringIO()
        with patch("myapp.management.commands.evaluate_agent.build_agent", return_value=agent):
            call_command("evaluate_agent", "--limit", 4, stdout=out)
        self.assertIn("a04", out.getvalue())
        self.assertIn("真的寫錯 0 題", out.getvalue())
        self.assertFalse(Order.objects.filter(order_number__startswith="EVAL-").exists())
