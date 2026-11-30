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
