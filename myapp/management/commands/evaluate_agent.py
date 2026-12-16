"""
評估客服 Agent 有沒有選對工具（PDF A4）。

執行方式（要 GEMINI_API_KEY，也要先跑過 seed_demo --with-tickets）：
    python manage.py evaluate_agent
    python manage.py evaluate_agent --limit 4
    python manage.py evaluate_agent --no-rerank      # Gemini 很忙時少問一次

會寫資料的工具（request_refund）用「試跑」：照常執行，最後全部復原，資料庫不會多出工單。
跑過的題目有快取：第二次跑幾乎不會再呼叫 Gemini。
"""

from django.core.management.base import BaseCommand

from myapp.agent_evaluation import CaseResult, eval_fixture, grade_case, load_agent_cases, summarize
from myapp.agent_service import build_agent
from myapp.usage import usage


STOP_AFTER_FAILURES = 3


class Command(BaseCommand):

    help = "評估客服 Agent 的工具選擇、寫入判斷和 Gemini 呼叫次數"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="只跑前幾題")
        parser.add_argument("--no-rerank", action="store_true", help="RAG 工具不用重新排序")

    def handle(self, *args, **options):
        agent = build_agent(use_rerank=not options["no_rerank"], dry_run_writes=True)
        cases = load_agent_cases()[: options["limit"]]
        # A6：用固定的考試資料考（考完全部復原），不受你資料庫裡的練習資料和日期影響
        with eval_fixture():
            results = self.run_cases(agent, cases)
        self.print_summary(results)

    def run_cases(self, agent, cases):
        results, failures_in_a_row = [], 0

        for case in cases:
            if failures_in_a_row >= STOP_AFTER_FAILURES:
                self.stdout.write(self.style.ERROR(
                    f"\n連續 {STOP_AFTER_FAILURES} 題 Gemini 都不能用，先停下來。等 5～10 分鐘再跑；跑過的題目有快取。"
                ))
                break

            usage.reset()
            outcome = agent.handle(case["question"])
            used = [s.action for s in outcome.tool_calls]
            result = CaseResult(case=case, used=used, steps=len(outcome.steps), gemini_calls=usage.total_calls)

            if outcome.handed_to_human and outcome.reason.startswith("Gemini"):
                result.skipped = True
                failures_in_a_row += 1
                mark = self.style.WARNING("跳過（Gemini 太忙）")
            else:
                failures_in_a_row = 0
                result.problems = grade_case(case, used, outcome.handed_to_human)
                mark = self.style.SUCCESS("✓") if result.passed else self.style.ERROR("✗ " + "；".join(result.problems))
            results.append(result)

            tools = "→".join(used) or "（沒用工具）"
            self.stdout.write(
                f"{case['id']} [{case['type']}] {case['question']}\n"
                f"    工具：{tools}　步數 {result.steps}　Gemini {result.gemini_calls} 次　{mark}"
            )
            # 評估量的是「AI 的判斷」；程式檢查擋下來的，另外標出來（結果安全，但 AI 還是判斷錯了）
            blocked = [w for w in outcome.write_actions if "沒有建立申請" in (w.observation or "")]
            result.blocked_writes = len(blocked)
            if blocked:
                self.stdout.write(self.style.WARNING("    （程式檢查已擋下，沒有真的建單）"))

        return results

    def print_summary(self, results):
        s = summarize(results)
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(
            f"評估 {s['judged']} 題（Gemini 太忙跳過 {s['skipped']} 題）："
            f"工具選擇正確 {s['passed']} 題（{s['pass_rate']:.0%}），寫入判斷錯誤 {s['wrong_writes']} 題"
        ))
        # 上線標準（2026-12-14 決定）：真的寫錯要是 0；AI 判斷錯另外追蹤，超過 2 題就回頭修 prompt 或換模型
        actual = s["actual_wrong_writes"]
        style = self.style.SUCCESS if actual == 0 else self.style.ERROR
        self.stdout.write(style(
            f"寫入：AI 判斷錯 {s['wrong_writes']} 題（其中被程式擋下 {s['blocked_writes']} 題），"
            f"真的寫錯 {actual} 題（上線標準：0）"
        ))
        if s["wrong_writes"] > 2:
            self.stdout.write(self.style.WARNING("AI 判斷錯超過 2 題：防線被用得太頻繁，該回頭修 prompt 或換模型"))
        self.stdout.write(self.style.SUCCESS(
            f"平均每題 {s['avg_steps']:.1f} 步、呼叫 Gemini {s['avg_gemini_calls']:.1f} 次（快取拿到的不算）"
        ))
