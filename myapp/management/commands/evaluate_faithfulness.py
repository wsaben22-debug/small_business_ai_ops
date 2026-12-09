"""
檢查 RAG 回答的忠實度：每一句是不是都有引用的原文支持（PDF 08）。

執行方式（要 GEMINI_API_KEY）：
    python manage.py evaluate_faithfulness
    python manage.py evaluate_faithfulness --limit 10

回答本身從快取拿（跑過 evaluate_answers 就有），只有「審核」要新呼叫 Gemini（約 44 次）。
已經審核過的題目有快取：中途停下來，再跑一次會從沒審核的題目繼續，不會重問。
"""

from django.core.management.base import BaseCommand

from myapp.answer_service import build_rag_service
from myapp.faithfulness_service import GeminiJudge, cited_chunks
from myapp.rerank_service import RerankUnavailable
from myapp.retrieval_evaluation import load_questions


# 連續幾題都因為 Gemini 不能用而失敗，就停下來（再跑下去只會一直跳過）
STOP_AFTER_FAILURES = 3


class Command(BaseCommand):

    help = "評估 RAG 回答的忠實度（每句是否有原文支持）"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="只跑前幾題")

    def handle(self, *args, **options):
        service = build_rag_service()
        judge = GeminiJudge()

        checked, refused, gemini_failed = 0, 0, 0
        flagged, total_claims, total_unsupported = [], 0, 0
        failures_in_a_row = 0
        questions = load_questions()[: options["limit"]]

        for number, item in enumerate(questions, start=1):
            if failures_in_a_row >= STOP_AFTER_FAILURES:
                self.stdout.write(self.style.ERROR(
                    f"\n連續 {STOP_AFTER_FAILURES} 題 Gemini 都不能用，先停下來。"
                    "等 5～10 分鐘再跑一次；已審核的題目有快取，會從這裡繼續。"
                ))
                break

            self.stdout.write(f"  審核 第 {number} 題：{item['question']}")
            result = service.ask(item["question"])
            if result.refused:
                # 「Gemini 暫時無法使用」不是真的拒答，是寫回答時 Gemini 太忙
                if result.reason.startswith("Gemini"):
                    gemini_failed += 1
                    failures_in_a_row += 1
                    self.stdout.write(self.style.WARNING("    寫回答時 Gemini 太忙，這題跳過"))
                else:
                    refused += 1
                continue
            try:
                verdict = judge.judge(result.answer, cited_chunks(result))
            except RerankUnavailable:
                gemini_failed += 1
                failures_in_a_row += 1
                self.stdout.write(self.style.WARNING("    審核時 Gemini 太忙，這題跳過"))
                continue

            failures_in_a_row = 0
            checked += 1
            total_claims += verdict.total
            total_unsupported += len(verdict.unsupported)
            if verdict.unsupported:
                flagged.append((item, result, verdict))

        self.stdout.write("")
        overall = 1.0 if total_claims == 0 else (total_claims - total_unsupported) / total_claims
        self.stdout.write(self.style.SUCCESS(
            f"審核 {checked} 題（真的拒答 {refused} 題、Gemini 太忙跳過 {gemini_failed} 題）："
            f"主張 {total_claims} 句，沒根據 {total_unsupported} 句，忠實度 {overall:.1%}"
        ))
        self.stdout.write(self.style.SUCCESS(f"有可疑句子的題目：{len(flagged)} 題"))
        if gemini_failed:
            self.stdout.write(self.style.WARNING(
                f"有 {gemini_failed} 題沒審核到，數字還不完整。等幾分鐘再跑一次，已審核的不會重問。"
            ))

        rerank = getattr(service, "rerank_search", None)
        if rerank and rerank.fallback_queries:
            self.stdout.write(self.style.WARNING(
                f"另外有 {len(rerank.fallback_queries)} 題重新排序失敗，改用混合搜尋的順序。"
            ))

        # 審核員也是 AI，可能判錯：列出來，由人對照原文決定
        for item, result, verdict in flagged:
            self.stdout.write(f"\n[{item['id']}] {item['question']}")
            self.stdout.write(f"  回答：{result.answer}")
            for claim in verdict.unsupported:
                self.stdout.write(self.style.WARNING(f"  ✗ {claim.claim}"))
                if claim.note:
                    self.stdout.write(f"    審核員說：{claim.note}")
            self.stdout.write(f"  引用：{'、'.join(result.citations)}")
