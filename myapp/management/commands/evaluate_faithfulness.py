"""
檢查 RAG 回答的忠實度：每一句是不是都有引用的原文支持（PDF 08）。

執行方式（要 GEMINI_API_KEY）：
    python manage.py evaluate_faithfulness
    python manage.py evaluate_faithfulness --limit 10

回答本身從快取拿（跑過 evaluate_answers 就有），只有「審核」要新呼叫 Gemini（約 44 次）。
"""

from django.core.management.base import BaseCommand

from myapp.answer_service import build_rag_service
from myapp.faithfulness_service import GeminiJudge, cited_chunks
from myapp.rerank_service import RerankUnavailable
from myapp.retrieval_evaluation import load_questions


class Command(BaseCommand):

    help = "評估 RAG 回答的忠實度（每句是否有原文支持）"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="只跑前幾題")

    def handle(self, *args, **options):
        service = build_rag_service()
        judge = GeminiJudge()

        checked, flagged, total_claims, total_unsupported, skipped = 0, [], 0, 0, 0
        for number, item in enumerate(load_questions()[: options["limit"]], start=1):
            self.stdout.write(f"  審核 第 {number} 題：{item['question']}")
            result = service.ask(item["question"])
            if result.refused:
                skipped += 1
                continue
            try:
                verdict = judge.judge(result.answer, cited_chunks(result))
            except RerankUnavailable:
                self.stdout.write(self.style.WARNING("    Gemini 太忙，這題跳過"))
                skipped += 1
                continue
            checked += 1
            total_claims += verdict.total
            total_unsupported += len(verdict.unsupported)
            if verdict.unsupported:
                flagged.append((item, result, verdict))

        self.stdout.write("")
        overall = 1.0 if total_claims == 0 else (total_claims - total_unsupported) / total_claims
        self.stdout.write(self.style.SUCCESS(
            f"審核 {checked} 題（跳過拒答 {skipped} 題）：主張 {total_claims} 句，"
            f"沒根據 {total_unsupported} 句，忠實度 {overall:.1%}"
        ))
        self.stdout.write(self.style.SUCCESS(f"有可疑句子的題目：{len(flagged)} 題"))

        # 審核員也是 AI，可能判錯：列出來，由人對照原文決定
        for item, result, verdict in flagged:
            self.stdout.write(f"\n[{item['id']}] {item['question']}")
            self.stdout.write(f"  回答：{result.answer}")
            for claim in verdict.unsupported:
                self.stdout.write(self.style.WARNING(f"  ✗ {claim.claim}"))
                if claim.note:
                    self.stdout.write(f"    審核員說：{claim.note}")
            self.stdout.write(f"  引用：{'、'.join(result.citations)}")
