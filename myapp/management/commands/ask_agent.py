"""
讓客服 Agent 回答一個顧客問題，並印出它每一步的想法（PDF A1）。

執行方式（要 GEMINI_API_KEY）：
    python manage.py ask_agent "謝謝你們，上次的問題解決了"
    python manage.py ask_agent "錢什麼時候會回到我的卡裡？"
    python manage.py ask_agent "..." --no-rerank      # Gemini 很忙時，RAG 不用重新排序

和 ask_rag 比一比：ask_rag 每題都走同一條路；ask_agent 由 AI 決定要不要查、查幾次。
"""

from django.core.management.base import BaseCommand

from myapp.agent_service import FINAL_ANSWER, build_agent
from myapp.usage import usage


class Command(BaseCommand):

    help = "讓客服 Agent 回答一個顧客問題，並印出每一步"

    def add_arguments(self, parser):
        parser.add_argument("question", help="顧客的問題")
        parser.add_argument("--no-rerank", action="store_true", help="RAG 工具不用重新排序")

    def handle(self, *args, **options):
        agent = build_agent(use_rerank=not options["no_rerank"])
        result = agent.handle(options["question"])

        self.stdout.write(f"\n問題：{result.question}\n")
        for number, step in enumerate(result.steps, start=1):
            self.stdout.write(self.style.HTTP_INFO(f"第 {number} 步"))
            self.stdout.write(f"  想法：{step.thought}")
            if step.action == FINAL_ANSWER:
                self.stdout.write("  動作：給出最後的回答")
            else:
                self.stdout.write(f"  動作：用工具 {step.action}，輸入「{step.action_input}」")
                self.stdout.write(f"  結果：{step.observation}")

        self.stdout.write("")
        self.stdout.write(f"用了幾次工具：{len(result.tool_calls)}")
        # A4：這題真的呼叫了 Gemini 幾次（快取拿到的不算）
        self.stdout.write(usage.summary())
        rerank = getattr(agent.rag_service, "rerank_search", None)
        if rerank and rerank.fallback_queries:
            self.stdout.write(self.style.WARNING("注意：重新排序失敗（Gemini 太忙），RAG 改用混合搜尋的順序"))
        # A3：會寫資料的工具做了什麼，一定要讓人看到
        if result.write_actions:
            # A5 練習發現：被程式檢查擋下時，其實什麼都沒寫入，標題要寫「嘗試」
            self.stdout.write(self.style.WARNING("這次 Agent 嘗試寫入（看結果才知道有沒有真的寫入）："))
            for step in result.write_actions:
                self.stdout.write(f"  {step.action}「{step.action_input}」→ {step.observation}")
        if result.handed_to_human:
            self.stdout.write(self.style.WARNING(f"【交給人工】{result.reason}"))
        self.stdout.write(f"回答：{result.answer}")
