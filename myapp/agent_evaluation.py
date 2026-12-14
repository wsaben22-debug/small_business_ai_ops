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
from dataclasses import dataclass, field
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
