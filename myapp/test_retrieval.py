from django.test import SimpleTestCase

from .knowledge_service import KnowledgeChunk, load_knowledge_chunks
from .retrieval_evaluation import (
    QuestionResult,
    evaluate,
    hit_rate,
    load_questions,
    mean_reciprocal_rank,
)
from .retrieval_service import KeywordIndex, normalize, tokenize


def make_chunk(chunk_id, title, text):
    return KnowledgeChunk(
        chunk_id=chunk_id, source="t.md", doc_title="測試", section_title=title, text=text
    )


class TokenizeTests(SimpleTestCase):

    def test_chinese_is_split_into_bigrams(self):
        self.assertEqual(tokenize("缺件處理"), ["缺件", "件處", "處理"])

    def test_single_chinese_character_is_kept(self):
        self.assertEqual(tokenize("元"), ["元"])

    def test_full_width_and_thousands_comma_are_normalized(self):
        self.assertEqual(normalize("３,０００元"), "3000元")
        self.assertIn("3000", tokenize("訂單 3,000 元"))

    def test_english_is_lowercased_whole_word(self):
        self.assertEqual(tokenize("Refund OK"), ["refund", "ok"])


class KeywordIndexTests(SimpleTestCase):

    def setUp(self):
        self.index = KeywordIndex([
            make_chunk("a#1", "退款時程", "信用卡退款約 7 到 14 個工作天入帳。"),
            make_chunk("b#1", "缺件處理", "確認缺件後優先補寄。"),
            make_chunk("c#1", "回覆語氣", "使用禮貌的繁體中文。"),
        ])

    def test_matching_chunk_ranks_first(self):
        results = self.index.search("缺件怎麼辦", top_k=3)
        self.assertEqual(results[0].chunk.chunk_id, "b#1")
        self.assertEqual(results[0].rank, 1)

    def test_chunks_without_any_shared_word_are_not_returned(self):
        results = self.index.search("繁體中文", top_k=3)
        self.assertEqual([r.chunk.chunk_id for r in results], ["c#1"])

    def test_no_match_returns_empty_list(self):
        self.assertEqual(self.index.search("東西爛掉了", top_k=3), [])

    def test_section_title_is_searchable(self):
        results = self.index.search("退款時程", top_k=1)
        self.assertEqual(results[0].chunk.chunk_id, "a#1")


class EvaluationTests(SimpleTestCase):

    def result(self, rank):
        return QuestionResult("q", "問題", "原文", ("x#1",), (), rank)

    def test_hit_rate_counts_ranks_within_top_k(self):
        results = [self.result(1), self.result(3), self.result(4), self.result(None)]
        self.assertEqual(hit_rate(results, top_k=3), 0.5)

    def test_mrr_gives_partial_credit_by_rank(self):
        results = [self.result(1), self.result(2), self.result(None), self.result(4)]
        self.assertAlmostEqual(mean_reciprocal_rank(results), (1 + 0.5 + 0 + 0.25) / 4)

    def test_evaluate_finds_rank_of_expected_chunk(self):
        index = KeywordIndex([
            make_chunk("a#1", "退款", "退款說明"),
            make_chunk("b#1", "缺件", "缺件說明"),
        ])
        questions = [{"id": "q1", "question": "缺件", "expected": ["b#1"]}]
        [r] = evaluate(index.search, questions)
        self.assertEqual(r.rank, 1)

    def test_every_expected_id_in_question_set_exists(self):
        # 評估集寫錯 chunk_id 的話，那題永遠不會命中，很難發現，所以用測試擋下來
        chunk_ids = {c.chunk_id for c in load_knowledge_chunks()}
        for item in load_questions():
            for expected in item["expected"]:
                self.assertIn(expected, chunk_ids, item["id"])
