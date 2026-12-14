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
        self.assertEqual(len(cases), 14)
        self.assertEqual(len({c["id"] for c in cases}), 14)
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
