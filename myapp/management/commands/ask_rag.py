"""
用知識庫回答一個顧客問題，並列出出處。

執行方式（要 GEMINI_API_KEY）：
    python manage.py ask_rag "錢什麼時候會回到我的卡裡？"
    python manage.py ask_rag "可以用 LINE Pay 付款嗎？"
    python manage.py ask_rag "..." --no-rerank      # 不用重新排序（Gemini 很忙時）
"""

from django.core.management.base import BaseCommand

from myapp.answer_service import build_rag_service


class Command(BaseCommand):

    help = "用 RAG 回答一個顧客問題，並列出引用的出處"

    def add_arguments(self, parser):
        parser.add_argument("question", help="顧客的問題")
        parser.add_argument("--no-rerank", action="store_true", help="不用重新排序")

    def handle(self, *args, **options):
        service = build_rag_service(use_rerank=not options["no_rerank"])
        result = service.ask(options["question"])

        rerank = getattr(service, "rerank_search", None)
        if rerank and rerank.fallback_queries:
            self.stdout.write(self.style.WARNING("注意：重新排序失敗（Gemini 太忙），這次改用混合搜尋的順序"))
        self.stdout.write(f"問題：{result.question}")
        self.stdout.write(f"第 1 名相似度：{result.top_score:.3f}")
        self.stdout.write("")

        if result.refused:
            self.stdout.write(self.style.WARNING(f"【拒答】{result.reason}"))
            # 回答拒答時，把 AI 原本寫的內容也印出來，才查得到是哪裡出問題
            if result.ai_answer or result.ai_citations:
                self.stdout.write(f"AI 原本的回答：{result.ai_answer or '（空的）'}")
                self.stdout.write(f"AI 原本的引用：{result.ai_citations or '（沒有）'}")
        self.stdout.write(f"回答：{result.answer}")

        # 出處：AI 說它用了哪幾塊（已檢查過真的有給它）
        if result.citations:
            self.stdout.write("\n出處：")
            titles = {r.chunk.chunk_id: r.chunk for r in result.sources}
            for chunk_id in result.citations:
                chunk = titles[chunk_id]
                self.stdout.write(f"  [{chunk_id}] {chunk.doc_title} > {chunk.section_title}")

        # 交給 AI 的資料，方便你自己核對回答有沒有亂寫
        if result.sources:
            self.stdout.write("\n交給 AI 的資料：")
            for r in result.sources:
                mark = "★" if r.chunk.chunk_id in result.citations else " "
                self.stdout.write(f" {mark} [{r.chunk.chunk_id}] {r.chunk.section_title}")
