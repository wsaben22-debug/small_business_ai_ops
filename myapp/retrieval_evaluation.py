"""
RAG 評估（簡單版）：只量「找資料」這一半。

做法：
    1. 準備一份評估集：每題寫好「正確答案在哪一塊」（chunk_id）
    2. 每題都跑一次搜尋，看正確那塊排第幾名
    3. 算兩個分數：
       - 命中率 Hit Rate@K：前 K 名裡有找到正確那塊的題目，佔幾 %
       - MRR（平均倒數排名）：第 1 名得 1 分、第 2 名 1/2、第 3 名 1/3……沒找到 0 分，再平均
         命中率只問「有沒有找到」，MRR 還在乎「排得多前面」

為什麼先只評估「找資料」？
    完全不用呼叫 AI，又快又免費，而且能分清楚問題出在「找錯資料」還是「AI 答錯」。
"""

import json
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings


DEFAULT_QUESTIONS_PATH = (
    Path(settings.BASE_DIR) / "knowledge_base" / "eval" / "retrieval_questions.json"
)


@dataclass(frozen=True)
class QuestionResult:
    """一題的評估結果。"""

    question_id: str
    question: str
    style: str
    expected: tuple
    found_ids: tuple   # 搜尋實際回傳的 chunk_id，依名次排列
    rank: int | None   # 正確那塊排第幾名；沒找到是 None

    def hit(self, top_k):
        return self.rank is not None and self.rank <= top_k


def load_questions(path=DEFAULT_QUESTIONS_PATH):
    # encoding="utf-8"：Windows 讀中文檔案一定要寫
    return json.loads(Path(path).read_text(encoding="utf-8"))


def evaluate(search, questions, search_depth=10):
    """
    search：任何「給問題、回傳搜尋結果清單」的函式。
        這樣之後換成語意搜尋、混合搜尋，評估程式完全不用改。
    search_depth：多搜幾名，才看得到「排第 4 名、差一點就命中」這種情況。
    """

    results = []

    for item in questions:
        found = search(item["question"], search_depth)
        found_ids = tuple(r.chunk.chunk_id for r in found)

        rank = next(
            (position for position, chunk_id in enumerate(found_ids, start=1)
             if chunk_id in item["expected"]),
            None,
        )

        results.append(
            QuestionResult(
                question_id=item["id"],
                question=item["question"],
                style=item.get("style", ""),
                expected=tuple(item["expected"]),
                found_ids=found_ids,
                rank=rank,
            )
        )

    return results


def hit_rate(results, top_k):
    if not results:
        return 0.0
    return sum(r.hit(top_k) for r in results) / len(results)


def mean_reciprocal_rank(results):
    if not results:
        return 0.0
    return sum(1 / r.rank for r in results if r.rank) / len(results)
