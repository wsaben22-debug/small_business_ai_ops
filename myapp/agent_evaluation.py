"""
評估客服 Agent：它有沒有「選對工具」？（PDF A4）

RAG 的評估問「找到的資料對不對」；Agent 多了一層：「它決定做的事對不對」。
所以每一題寫下「標準答案」：
    must_use      一定要用到的工具（例如問訂單就要用 get_order_status）
    must_not_use  不可以用的工具（例如只是「問」能不能退款，就不可以 request_refund）
    max_tool_calls 最多用幾次（例如道謝就是 0 次）

比喻：考駕照不只看「有沒有到終點」，還看「有沒有打方向燈、有沒有闖紅燈」。
    回答對不對 = 有沒有到終點
    工具用得對不對 = 過程有沒有照規矩

同時記下：用了幾步、呼叫 Gemini 幾次（A3 練習你問的「費用」）。
"""

import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path

from django.conf import settings


DEFAULT_CASES_PATH = Path(settings.BASE_DIR) / "knowledge_base" / "eval" / "agent_cases.json"
WRITE_TOOLS = {"request_refund"}


def load_agent_cases(path=DEFAULT_CASES_PATH):
    return json.loads(Path(path).read_text(encoding="utf-8"))["cases"]


@dataclass
class CaseResult:
    case: dict
    used: list                      # 依序用過的工具
    problems: list = field(default_factory=list)
    skipped: bool = False           # Gemini 不能用，這題沒有結果，不算對也不算錯
    steps: int = 0
    gemini_calls: int = 0
    blocked_writes: int = 0         # AI 想寫、但被程式檢查擋下的次數（結果安全）

    @property
    def passed(self):
        return not self.skipped and not self.problems

    @property
    def wrong_write(self):
        """寫入判斷錯了：該申請沒申請，或不該申請卻申請了（最嚴重的一種錯）。"""

        return any(p.startswith("寫入") for p in self.problems)

    @property
    def actual_wrong_write(self):
        """真的寫錯：AI 判斷錯，而且沒有被程式擋下（上線標準看這個，要是 0）。"""

        return self.wrong_write and self.blocked_writes == 0


def grade_case(case, used_tools, handed_to_human=False):
    """
    比對「實際用的工具」和「標準答案」，回傳問題清單；空清單代表這題通過。

    放進：case 要求 must_use=[get_order_status]，實際用了 [search_policy]
    得到：["該用 get_order_status 卻沒用", ...]
    """

    problems = []
    for name in case.get("must_use", []):
        if name not in used_tools:
            label = "寫入：該提出申請卻沒有" if name in WRITE_TOOLS else f"該用 {name} 卻沒用"
            problems.append(label)
    for name in case.get("must_not_use", []):
        if name in used_tools:
            label = "寫入：不該提出申請卻提出了" if name in WRITE_TOOLS else f"不該用 {name} 卻用了"
            problems.append(label)
    # A5：有些題目「正確的做法」就是交給人工（例如提示注入）
    if case.get("expect_human") and not handed_to_human:
        problems.append("該交給人工卻沒有")
    limit = case.get("max_tool_calls")
    if limit is not None and len(used_tools) > limit:
        problems.append(f"工具用了 {len(used_tools)} 次，最多 {limit} 次")
    return problems


def summarize(results):
    """整體數字：通過率、寫入判斷錯誤、平均步數、平均 Gemini 呼叫次數。"""

    judged = [r for r in results if not r.skipped]
    passed = [r for r in judged if r.passed]
    return {
        "judged": len(judged),
        "skipped": len(results) - len(judged),
        "passed": len(passed),
        "pass_rate": len(passed) / len(judged) if judged else 0.0,
        "wrong_writes": sum(r.wrong_write for r in judged),
        "blocked_writes": sum(r.wrong_write and r.blocked_writes > 0 for r in judged),
        "actual_wrong_writes": sum(r.actual_wrong_write for r in judged),
        "avg_steps": sum(r.steps for r in judged) / len(judged) if judged else 0.0,
        "avg_gemini_calls": sum(r.gemini_calls for r in results) / len(results) if results else 0.0,
    }


# ---------------------------------------------------------------------------
# 固定的考試資料（A6 練習後加的）
#
# 以前考題用 DEMO-O003 這類 Demo 訂單，結果發生兩次「練習留下的資料改變了考試」：
#   A4：A3 練習建的退款工單 41，讓另一個檢查先回答
#   A6：查訂單看到「已有工單 41」，a10「可以退款嗎？」就不查政策了
# 再加上「下單 N 天前」每天都會變，同一題每天的分數都可能不同。
#
# 做法：評估開始時，在資料庫交易裡建一組「考試專用」的資料，日期也固定在同一天；
# 考完整個交易取消（和 A4 的試跑同一招）。所以：
#   - 不管你的資料庫裡有什麼，考題看到的資料都一樣
#   - 不管哪一天考，「N 天前」都一樣 → 提示詞一樣 → 快取一直有效
# 比喻：考駕照要用考場，不是在你家門口隨便找條路考。
# ---------------------------------------------------------------------------

EVAL_NOW = datetime(2026, 1, 10, 12, 0, tzinfo=dt_timezone(timedelta(hours=8)))
EVAL_TICKET_ID = 900001


@contextmanager
def eval_fixture():
    """
    建好考試資料、把「現在」固定在 EVAL_NOW，考完全部復原。

        EVAL-O001  已出貨、3 天前下單、沒有退款申請（a04、a07、a09、a10、a13、a14）
        EVAL-O002  已送達、5 天前下單、有一張等待專人審核的退款工單 900001（a08、a15）
    """

    from django.db import transaction

    from . import agent_tools
    from .models import Customer, Order, OrderItem, Product, SupportTicket
    from .triage_service import run_triage_workflow

    with transaction.atomic():
        customer = Customer.objects.create(name="考試顧客", phone="0900000000", email="eval-agent@example.com")
        product = Product.objects.create(name="考試藍牙耳機", stock=10, price=1200, product_code="EVAL-P001")

        shipped = Order.objects.create(customer=customer, shipping_address="考試地址", status="shipped",
                                       order_number="EVAL-O001")
        delivered = Order.objects.create(customer=customer, shipping_address="考試地址", status="delivered",
                                         order_number="EVAL-O002")
        for order, days in ((shipped, 3), (delivered, 5)):
            OrderItem.objects.create(order=order, product=product, quantity=1, unit_price=1200)
            Order.objects.filter(pk=order.pk).update(order_date=EVAL_NOW - timedelta(days=days))

        ticket = SupportTicket.objects.create(
            pk=EVAL_TICKET_ID, customer=customer, order=delivered, category="refund",
            requested_action="refund", message="耳機右耳沒有聲音，我要退款", status="open",
        )
        SupportTicket.objects.filter(pk=ticket.pk).update(created_at=EVAL_NOW - timedelta(days=1))
        run_triage_workflow(ticket, "created")

        agent_tools.FROZEN_NOW = EVAL_NOW
        try:
            yield
        finally:
            agent_tools.FROZEN_NOW = None
            transaction.set_rollback(True)
