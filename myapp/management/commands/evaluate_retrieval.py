"""
用評估集替「找資料」打分數。

執行方式：
    python manage.py evaluate_retrieval
    python manage.py evaluate_retrieval --top-k 5
"""

from django.core.management.base import BaseCommand

from myapp.knowledge_service import load_knowledge_chunks
from myapp.retrieval_evaluation import (
    evaluate,
    hit_rate,
    load_questions,
    mean_reciprocal_rank,
)
from myapp.retrieval_service import KeywordIndex


class Command(BaseCommand):

    help = "用評估集計算關鍵字搜尋的命中率與 MRR"

    def add_arguments(self, parser):
        parser.add_argument("--top-k", type=int, default=3, help="前幾名算命中")

    def handle(self, *args, **options):
        top_k = options["top_k"]

        index = KeywordIndex(load_knowledge_chunks())
        questions = load_questions()
        results = evaluate(index.search, questions)

        # 每一題：✓ 命中、✗ 沒命中，並印出正確那塊排第幾名
        for r in results:
            mark = "✓" if r.hit(top_k) else "✗"
            rank_text = f"第 {r.rank} 名" if r.rank else "沒找到"
            self.stdout.write(f"{mark} [{r.question_id}][{r.style}] {r.question}　→ {rank_text}")

            if not r.hit(top_k):
                top = "、".join(r.found_ids[:top_k]) or "（一塊都沒找到）"
                self.stdout.write(f"     應該是 {'、'.join(r.expected)}，實際前 {top_k} 名：{top}")

        # 依問法分組，看哪一種問法最弱
        self.stdout.write("")
        for style in sorted({r.style for r in results}):
            group = [r for r in results if r.style == style]
            hits = sum(r.hit(top_k) for r in group)
            self.stdout.write(f"{style}：{hits}/{len(group)} 題命中")

        self.stdout.write(self.style.SUCCESS(
            f"Hit Rate@{top_k} = {hit_rate(results, top_k):.1%}　"
            f"MRR = {mean_reciprocal_rank(results):.3f}　（共 {len(results)} 題）"
        ))
