"""
替「拒答門檻」找一個合適的數字。

做法：
    1. 有答案的題目（retrieval_questions.json）和沒答案的題目（no_answer_questions.json）
       都跑一次語意搜尋，記下第 1 名的相似度。
    2. 試好幾個門檻，算出每個門檻會造成幾題「誤拒」、幾題「誤答」。
    3. 由人決定要選哪一個門檻（這是取捨，不是程式能替你決定的事）。

執行方式（要 GEMINI_API_KEY）：
    python manage.py evaluate_refusal
"""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from myapp.embedding_service import GeminiEmbedder
from myapp.knowledge_service import load_knowledge_chunks
from myapp.rerank_service import refusal_counts
from myapp.retrieval_evaluation import load_questions
from myapp.retrieval_service import SemanticIndex


NO_ANSWER_PATH = Path(settings.BASE_DIR) / "knowledge_base" / "eval" / "no_answer_questions.json"


class Command(BaseCommand):

    help = "比較有答案和沒答案的題目，幫你選拒答門檻"

    def handle(self, *args, **options):
        index = SemanticIndex(load_knowledge_chunks(), GeminiEmbedder())

        def top_score(question):
            return index.search(question, top_k=1)[0].score

        answerable = [(q["id"], q["question"], top_score(q["question"])) for q in load_questions()]
        no_answer = [
            (q["id"], q["question"], top_score(q["question"]))
            for q in json.loads(NO_ANSWER_PATH.read_text(encoding="utf-8"))
        ]

        # 1. 沒答案的題目，第 1 名有多像？（越低越好）
        self.stdout.write("【沒答案的題目】第 1 名的相似度（由高到低）")
        for qid, question, score in sorted(no_answer, key=lambda row: -row[2]):
            self.stdout.write(f"  {score:.3f}  [{qid}] {question}")

        # 2. 有答案的題目裡，分數最低的 5 題（越高越好）
        self.stdout.write("\n【有答案的題目】分數最低的 5 題")
        for qid, question, score in sorted(answerable, key=lambda row: row[2])[:5]:
            self.stdout.write(f"  {score:.3f}  [{qid}] {question}")

        # 3. 每個門檻的兩種錯誤
        answerable_scores = [row[2] for row in answerable]
        no_answer_scores = [row[2] for row in no_answer]
        self.stdout.write(
            f"\n門檻    誤拒（共 {len(answerable_scores)} 題有答案）"
            f"   誤答（共 {len(no_answer_scores)} 題沒答案）"
        )
        for step in range(50, 86, 5):
            threshold = step / 100
            refused, answered = refusal_counts(answerable_scores, no_answer_scores, threshold)
            self.stdout.write(f"{threshold:.2f}    {refused:>3} 題                    {answered:>3} 題")
