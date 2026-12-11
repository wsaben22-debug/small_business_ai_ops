"""
語意搜尋、RRF、混合搜尋的測試。

測試不呼叫 Gemini：用一個「假的 embedder」代替，
它把每段文字轉成「有沒有出現這幾個關鍵字」的小向量，夠用來檢查排序邏輯。
"""

import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from .embedding_service import EmbeddingCache, GeminiEmbedder
from .knowledge_service import KnowledgeChunk
from .retrieval_service import (
    HybridSearch,
    KeywordIndex,
    SearchResult,
    SemanticIndex,
    cosine_similarity,
    reciprocal_rank_fusion,
)


def make_chunk(chunk_id, title, text):
    return KnowledgeChunk(
        chunk_id=chunk_id, source="t.md", doc_title="測試", section_title=title, text=text
    )


class FakeEmbedder:
    """假的向量：第 1 格 = 跟錢有關，第 2 格 = 跟少東西有關。"""

    MONEY = ("退款", "錢", "入帳")
    MISSING = ("缺件", "少")

    def vector(self, text):
        return [
            float(any(word in text for word in self.MONEY)),
            float(any(word in text for word in self.MISSING)),
        ]

    def embed_documents(self, texts):
        return [self.vector(t) for t in texts]

    def embed_query(self, text):
        return self.vector(text)


CHUNKS = [
    make_chunk("refund#4", "退款時程", "信用卡退款約 7 到 14 個工作天入帳。"),
    make_chunk("missing#3", "缺件處理", "確認缺件後優先補寄。"),
]


class CosineSimilarityTests(SimpleTestCase):

    def test_same_direction_is_one(self):
        self.assertAlmostEqual(cosine_similarity([1, 2], [2, 4]), 1.0)

    def test_unrelated_is_zero(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [0, 1]), 0.0)

    def test_zero_vector_does_not_crash(self):
        self.assertEqual(cosine_similarity([0, 0], [1, 1]), 0.0)


class SemanticIndexTests(SimpleTestCase):

    def test_finds_chunk_with_different_wording(self):
        # 問題裡沒有「退款」兩個字，關鍵字搜尋找不到，語意搜尋找得到
        index = SemanticIndex(CHUNKS, FakeEmbedder())
        results = index.search("錢什麼時候回來", top_k=1)
        self.assertEqual(results[0].chunk.chunk_id, "refund#4")

    def test_always_returns_top_k(self):
        index = SemanticIndex(CHUNKS, FakeEmbedder())
        self.assertEqual(len(index.search("今天天氣如何", top_k=2)), 2)


class ReciprocalRankFusionTests(SimpleTestCase):

    def ranking(self, *chunk_ids):
        return [
            SearchResult(chunk=make_chunk(cid, cid, ""), rank=rank, score=0)
            for rank, cid in enumerate(chunk_ids, start=1)
        ]

    def test_chunk_good_on_both_lists_wins(self):
        # A 在兩邊都是第 2 名；B 一邊第 1 名、另一邊沒上榜
        keyword = self.ranking("B", "A")
        semantic = self.ranking("C", "A")
        fused = reciprocal_rank_fusion([keyword, semantic], top_k=3)
        self.assertEqual(fused[0].chunk.chunk_id, "A")

    def test_score_uses_rank_not_original_score(self):
        fused = reciprocal_rank_fusion([self.ranking("A")], top_k=1, k=60)
        self.assertAlmostEqual(fused[0].score, round(1 / 61, 4))


class HybridSearchTests(SimpleTestCase):

    def test_hybrid_finds_what_keyword_misses(self):
        keyword = KeywordIndex(CHUNKS)
        semantic = SemanticIndex(CHUNKS, FakeEmbedder())
        self.assertEqual(keyword.search("錢什麼時候回來"), [])

        results = HybridSearch(keyword, semantic).search("錢什麼時候回來", top_k=1)
        self.assertEqual(results[0].chunk.chunk_id, "refund#4")


class EmbeddingCacheTests(SimpleTestCase):

    def test_cached_text_does_not_call_api(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = EmbeddingCache(Path(folder) / "cache.json")
            embedder = GeminiEmbedder(cache=cache)
            key = cache.make_key(embedder.model, embedder.dimensions, "RETRIEVAL_DOCUMENT", "你好")
            cache.set(key, [0.1, 0.2])

            # 如果真的去呼叫 API，這裡會出錯；有快取就不會走到這一步
            embedder.client = lambda: (_ for _ in ()).throw(AssertionError("不該呼叫 API"))
            self.assertEqual(embedder.embed_documents(["你好"]), [[0.1, 0.2]])

    def test_task_type_is_part_of_cache_key(self):
        doc = EmbeddingCache.make_key("m", 768, "RETRIEVAL_DOCUMENT", "你好")
        query = EmbeddingCache.make_key("m", 768, "RETRIEVAL_QUERY", "你好")
        self.assertNotEqual(doc, query)


class GeminiTaskTypeTests(SimpleTestCase):
    """PDF 02 的規則：文件用「文件」用途、問題用「查詢」用途。這個測試防止兩邊設成一樣。"""

    def make_embedder(self):
        embedder = GeminiEmbedder(cache=EmbeddingCache(Path(tempfile.mkdtemp()) / "c.json"))
        embedder.used_task_types = []

        def fake_embed(texts, task_type):
            embedder.used_task_types.append(task_type)
            return [[1.0] for _ in texts]

        embedder.embed = fake_embed
        return embedder

    def test_documents_use_retrieval_document(self):
        embedder = self.make_embedder()
        embedder.embed_documents(["退款時程"])
        self.assertEqual(embedder.used_task_types, ["RETRIEVAL_DOCUMENT"])

    def test_query_uses_retrieval_query(self):
        embedder = self.make_embedder()
        embedder.embed_query("錢什麼時候回來")
        self.assertEqual(embedder.used_task_types, ["RETRIEVAL_QUERY"])


# ──────────────────────────────────────────────
# PDF 05：重新排序與拒答
# ──────────────────────────────────────────────

from .rerank_service import (  # noqa: E402
    GeminiReranker,
    RefusalGate,
    RerankSearch,
    build_rerank_prompt,
    clean_ranking,
    refusal_counts,
)


class FakeReranker(GeminiReranker):
    """假的 Gemini：照我們指定的名次回答，並記錄被問了幾次。"""

    def __init__(self, answer):
        super().__init__(cache=EmbeddingCache(Path(tempfile.mkdtemp()) / "r.json"))
        self.answer = answer
        self.calls = 0

    def ask_model(self, prompt, model):
        self.calls += 1
        return self.answer


class CleanRankingTests(SimpleTestCase):

    def test_drops_out_of_range_and_duplicates_then_fills_missing(self):
        self.assertEqual(clean_ranking([3, 3, 9, 1], count=4), [3, 1, 2, 4])


class RerankTests(SimpleTestCase):

    def candidates(self):
        return [
            SearchResult(chunk=chunk, rank=rank, score=0)
            for rank, chunk in enumerate(CHUNKS, start=1)
        ]

    def test_follows_model_ranking(self):
        reranker = FakeReranker(answer=[2, 1])
        results = reranker.rerank("箱子少一件", self.candidates(), top_k=2)
        self.assertEqual([r.chunk.chunk_id for r in results], ["missing#3", "refund#4"])

    def test_same_question_uses_cache(self):
        reranker = FakeReranker(answer=[2, 1])
        reranker.rerank("箱子少一件", self.candidates())
        reranker.rerank("箱子少一件", self.candidates())
        self.assertEqual(reranker.calls, 1)

    def test_changed_document_content_is_not_served_from_old_cache(self):
        # PDF 07：編號一樣、內容改了 → 要重新排序，不能拿舊名次
        reranker = FakeReranker(answer=[2, 1])
        reranker.rerank("箱子少一件", self.candidates())
        edited = [
            SearchResult(chunk=make_chunk("refund#4", "退款時程", "改成 7 到 10 天"), rank=1, score=0),
            self.candidates()[1],
        ]
        reranker.rerank("箱子少一件", edited)
        self.assertEqual(reranker.calls, 2)

    def test_prompt_contains_question_and_numbered_candidates(self):
        prompt = build_rerank_prompt("箱子少一件", self.candidates())
        self.assertIn("顧客問題：箱子少一件", prompt)
        self.assertIn("[2] 【測試 > 缺件處理】", prompt)

    def test_rerank_search_takes_candidates_from_base_search(self):
        base = lambda query, top_k: self.candidates()[:top_k]
        search = RerankSearch(base, FakeReranker(answer=[2, 1]), candidates=10)
        self.assertEqual(search.search("箱子少一件", top_k=1)[0].chunk.chunk_id, "missing#3")


class RefusalTests(SimpleTestCase):

    def test_low_similarity_is_refused(self):
        gate = RefusalGate(SemanticIndex(CHUNKS, FakeEmbedder()), min_similarity=0.5)
        refuse, score = gate.check("今天天氣如何")
        self.assertTrue(refuse)
        self.assertEqual(score, 0.0)

    def test_high_similarity_is_answered(self):
        gate = RefusalGate(SemanticIndex(CHUNKS, FakeEmbedder()), min_similarity=0.5)
        refuse, _ = gate.check("錢什麼時候回來")
        self.assertFalse(refuse)

    def test_refusal_counts_trade_off(self):
        answerable = [0.9, 0.7, 0.6]
        unanswerable = [0.65, 0.4]
        self.assertEqual(refusal_counts(answerable, unanswerable, 0.5), (0, 1))
        self.assertEqual(refusal_counts(answerable, unanswerable, 0.68), (1, 0))


class RetryTests(SimpleTestCase):

    class FlakyReranker(FakeReranker):
        """依模型名稱假裝出錯：errors = {模型: 要丟的錯誤代碼}，沒列出的模型就正常回答。"""

        def __init__(self, errors, models=("m1", "m2")):
            super().__init__(answer=[1])
            self.models = list(models)
            self.errors = errors
            self.wait_seconds = 0
            self.rate_limit_wait = 0
            self.asked = []

        def ask_model(self, prompt, model):
            self.asked.append(model)
            if model in self.errors:
                error = Exception("出錯")
                error.code = self.errors[model]
                raise error
            return self.answer

    def test_busy_model_is_retried_then_next_model_is_used(self):
        reranker = self.FlakyReranker(errors={"m1": 503})
        self.assertEqual(reranker.ask_with_retry("p"), [1])
        self.assertEqual(reranker.asked, ["m1", "m1", "m2"])

    def test_rate_limit_waits_for_quota_then_retries_same_model(self):
        # 429 = 這一分鐘問太多次：等額度恢復後，同一個模型再試
        reranker = self.FlakyReranker(errors={"m1": 429})
        reranker.rate_limit_wait = 0
        waits = []
        import myapp.rerank_service as rs
        original = rs.time.sleep
        rs.time.sleep = waits.append
        try:
            reranker.ask_with_retry("p")
        finally:
            rs.time.sleep = original
        self.assertEqual(reranker.asked, ["m1", "m1", "m2"])
        self.assertEqual(waits, [0])

    def test_deadline_exceeded_504_is_retried_then_next_model_is_used(self):
        # A1 練習：gemini-3.5-flash 回 504，原本程式直接當掉
        reranker = self.FlakyReranker(errors={"m1": 504})
        self.assertEqual(reranker.ask_with_retry("p"), [1])
        self.assertEqual(reranker.asked, ["m1", "m1", "m2"])

    def test_our_own_timeout_is_treated_like_504(self):
        class ReadTimeout(Exception):
            pass

        reranker = self.FlakyReranker(errors={})
        calls = []

        def ask_model(prompt, model):
            calls.append(model)
            if model == "m1":
                raise ReadTimeout("timed out")
            return [1]

        reranker.ask_model = ask_model
        self.assertEqual(reranker.ask_with_retry("p"), [1])
        self.assertEqual(calls, ["m1", "m1", "m2"])

    def test_model_known_to_be_busy_is_skipped_for_later_questions(self):
        reranker = self.FlakyReranker(errors={"m1": 503})
        reranker.ask_with_retry("第一題")
        reranker.asked = []
        reranker.ask_with_retry("第二題")
        self.assertEqual(reranker.asked, ["m2"])

    def test_missing_model_is_skipped_without_retry(self):
        reranker = self.FlakyReranker(errors={"m1": 404})
        self.assertEqual(reranker.ask_with_retry("p"), [1])
        self.assertEqual(reranker.asked, ["m1", "m2"])

    def test_other_errors_stop_immediately(self):
        reranker = self.FlakyReranker(errors={"m1": 400})
        with self.assertRaises(Exception):
            reranker.ask_with_retry("p")
        self.assertEqual(reranker.asked, ["m1"])

    def test_all_models_busy_falls_back_to_base_order(self):
        reranker = self.FlakyReranker(errors={"m1": 503, "m2": 503})
        candidates = [SearchResult(chunk=c, rank=i, score=0) for i, c in enumerate(CHUNKS, start=1)]
        search = RerankSearch(lambda q, k: candidates[:k], reranker)
        results = search.search("箱子少一件", top_k=1)
        self.assertEqual(results[0].chunk.chunk_id, "refund#4")
        self.assertEqual(search.fallback_queries, ["箱子少一件"])
