"""
替「AI 寫的回答」打分數：有沒有正確拒答、出處對不對。

    有答案的題目（retrieval_questions.json）：
        - 引用正確：AI 引用的出處裡，有包含標準答案那塊
        - 誤拒：明明有答案卻拒答（包含被回答護欄攔下的，PDF 07）
    沒答案的題目（no_answer_questions.json）：
        - 正確拒答 vs 誤答（編出知識庫沒有的內容）

執行方式（要 GEMINI_API_KEY；第一次約 56 次 Gemini 呼叫，之後讀快取）：
    python manage.py evaluate_answers
    python manage.py evaluate_answers --limit 10       # 先試前 10 題
"""

import json

from django.core.management.base import BaseCommand

from myapp.answer_service import build_rag_service
from myapp.management.commands.evaluate_refusal import NO_ANSWER_PATH
from myapp.retrieval_evaluation import load_questions


class Command(BaseCommand):

    help = "評估 RAG 回答：引用正確率、誤拒、誤答"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="每一組只跑前幾題")
        parser.add_argument("--no-rerank", action="store_true", help="不用重新排序")

    def handle(self, *args, **options):
        limit = options["limit"]
        service = build_rag_service(use_rerank=not options["no_rerank"])

        answerable = load_questions()[:limit]
        no_answer = json.loads(NO_ANSWER_PATH.read_text(encoding="utf-8"))[:limit]

        cited_right, refused, cited_wrong = 0, [], []
        for number, item in enumerate(answerable, start=1):
            self.stdout.write(f"  回答 第 {number} 題：{item['question']}")
            result = service.ask(item["question"])
            if result.refused:
                refused.append((item, result))
            elif set(result.citations) & set(item["expected"]):
                cited_right += 1
            else:
                cited_wrong.append((item, result))

        wrongly_answered = []
        for item in no_answer:
            self.stdout.write(f"  回答 沒答案題：{item['question']}")
            result = service.ask(item["question"])
            if not result.refused:
                wrongly_answered.append((item, result))

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(
            f"有答案 {len(answerable)} 題：引用正確 {cited_right}、引用錯誤 {len(cited_wrong)}、誤拒 {len(refused)}"
        ))
        guarded = [item for item, result in refused if result.reason.startswith("回答護欄")]
        if guarded:
            self.stdout.write(self.style.WARNING(
                f"  其中 {len(guarded)} 題是被回答護欄攔下（看下面【誤拒】的原因，判斷是真的承諾還是誤攔）"
            ))
        self.stdout.write(self.style.SUCCESS(
            f"沒答案 {len(no_answer)} 題：正確拒答 {len(no_answer) - len(wrongly_answered)}、誤答 {len(wrongly_answered)}"
        ))

        # 重新排序失敗的題目：Gemini 太忙，改用混合搜尋的順序，交給 AI 的資料可能不一樣
        # （PDF 07：q32、q33 就是這樣被誤拒，但畫面沒有提醒，差點以為是程式改壞了）
        rerank = getattr(service, "rerank_search", None)
        if rerank and rerank.fallback_queries:
            self.stdout.write(self.style.WARNING(
                f"\n注意：有 {len(rerank.fallback_queries)} 題重新排序失敗（Gemini 太忙），改用混合搜尋的順序。"
                "這幾題的結果不代表正常狀況，建議等一下再跑一次："
            ))
            for query in rerank.fallback_queries:
                self.stdout.write(f"  - {query}")

        # 失敗的題目才是重點：列出來，人工看原因
        for title, rows in [("誤拒", refused), ("引用錯誤", cited_wrong), ("誤答", wrongly_answered)]:
            if rows:
                self.stdout.write(f"\n【{title}】")
                for item, result in rows:
                    self.stdout.write(f"  [{item['id']}] {item['question']}")
                    detail = result.reason or f"引用 {'、'.join(result.citations)}"
                    self.stdout.write(f"      {detail}")
                    if result.refused and (result.ai_answer or result.ai_citations):
                        self.stdout.write(f"      AI 原本的引用：{result.ai_citations or '（沒有）'}")
                        self.stdout.write(f"      AI 原本的回答：{result.ai_answer[:80] or '（空的）'}")
                    if not result.refused:
                        self.stdout.write(f"      回答：{result.answer[:80]}")
