"""
RAG 第二步（基本盤）：關鍵字搜尋 BM25。

RAG 的完整流程：
    1. 準備知識文件          ← knowledge_service.py
    2. 切段 (Chunking)       ← knowledge_service.py
    3. 檢索 (Retrieval)      ← 本檔案：先做「關鍵字搜尋」
    4. 交給 AI 產生回答      ← 之後接到 ai_service.py

為什麼先做關鍵字搜尋，而不是語意搜尋？
    - 不需要呼叫 API、不花錢，跑得很快，結果也解釋得出來。
    - 先有一個「基準線」(baseline)，再用評估集量分數，
      之後加入語意搜尋、混合搜尋時，才知道到底進步了多少。

中文沒有空格，所以要先「斷詞」。這裡用最簡單耐用的做法：
    每兩個相鄰的中文字當一個詞（Bigram），例如「缺件處理」→「缺件」「件處」「處理」。
"""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from .knowledge_service import KnowledgeChunk


# 一段連續的中文字，或一段連續的英數字
TOKEN_PATTERN = re.compile(r"[一-鿿]+|[a-z0-9]+")


def normalize(text):
    """
    把文字統一成同一種寫法，避免「長得不一樣但其實相同」而搜不到。

    - NFKC：全形轉半形，例如「３,０００」→「3,000」
    - lower()：英文一律小寫
    - 數字裡的千分位逗號拿掉，「3,000」→「3000」
    """

    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def tokenize(text):
    """
    把一段文字切成「詞」的清單。

    中文：每兩個相鄰的字一組（Bigram）；只有一個字時就保留那個字。
    英文和數字：整段當一個詞。
    """

    tokens = []

    for piece in TOKEN_PATTERN.findall(normalize(text)):
        if piece.isascii():
            tokens.append(piece)
        elif len(piece) == 1:
            tokens.append(piece)
        else:
            tokens.extend(piece[i:i + 2] for i in range(len(piece) - 1))

    return tokens


@dataclass(frozen=True)
class SearchResult:
    """一筆搜尋結果：哪一塊、第幾名、幾分。"""

    chunk: KnowledgeChunk
    rank: int
    score: float


class KeywordIndex:
    """
    BM25 關鍵字索引。

    BM25 的兩個原則（PDF 02 第 4 頁）：
        1. 詞在這塊出現越多次，越相關（但有上限，由 k1 控制）
        2. 越少見的詞越重要（IDF：只出現在少數塊裡的詞，分數高）
    另外 b 控制「長的塊要不要扣分」，避免長塊只因為字多就佔便宜。
    """

    def __init__(self, chunks, k1=1.5, b=0.75):
        self.chunks = list(chunks)
        self.k1 = k1
        self.b = b

        # 每一塊用「出處標題 + 內文」建索引，標題裡的字也搜得到
        self.chunk_tokens = [
            Counter(tokenize(chunk.to_context_text())) for chunk in self.chunks
        ]
        self.chunk_lengths = [sum(c.values()) for c in self.chunk_tokens]
        self.average_length = (
            sum(self.chunk_lengths) / len(self.chunks) if self.chunks else 0
        )

        # 每個詞出現在幾塊裡，用來算「這個詞有多少見」
        document_frequency = Counter()
        for counts in self.chunk_tokens:
            document_frequency.update(counts.keys())

        total = len(self.chunks)
        self.idf = {
            token: math.log(1 + (total - df + 0.5) / (df + 0.5))
            for token, df in document_frequency.items()
        }

    def score(self, query_tokens, index):
        counts = self.chunk_tokens[index]
        length_ratio = self.chunk_lengths[index] / self.average_length

        total = 0.0
        for token in query_tokens:
            frequency = counts.get(token, 0)
            if frequency == 0:
                continue
            total += self.idf[token] * (
                frequency * (self.k1 + 1)
                / (frequency + self.k1 * (1 - self.b + self.b * length_ratio))
            )
        return total

    def search(self, query, top_k=3):
        """回傳分數最高的前 top_k 塊。一個詞都沒對上的塊不會出現。"""

        query_tokens = set(tokenize(query))
        scored = [
            (self.score(query_tokens, i), i) for i in range(len(self.chunks))
        ]
        scored = [(s, i) for s, i in scored if s > 0]

        # 分數高的在前；同分時照原本順序，讓結果每次都一樣
        scored.sort(key=lambda pair: (-pair[0], pair[1]))

        return [
            SearchResult(chunk=self.chunks[i], rank=rank, score=round(s, 3))
            for rank, (s, i) in enumerate(scored[:top_k], start=1)
        ]


# ──────────────────────────────────────────────
# RAG 第三步：語意搜尋 + 混合搜尋（PDF 04）
# ──────────────────────────────────────────────


def cosine_similarity(a, b):
    """
    算兩個向量「方向」有多像：1 = 完全同方向（意思很像），0 = 無關。

    比喻：兩支手電筒，照的方向越接近，分數越高；手電筒長短（向量長度）不重要。
    """

    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class SemanticIndex:
    """
    語意搜尋索引：每一塊先轉成向量存起來，問題來了再轉成向量，比誰最像。

    embedder：任何有 embed_documents(texts) 和 embed_query(text) 的物件。
        正式用 GeminiEmbedder；測試用假的 embedder，不用呼叫 API。
    """

    def __init__(self, chunks, embedder):
        self.chunks = list(chunks)
        self.embedder = embedder
        # 建索引：和關鍵字搜尋一樣，用「出處標題 + 內文」轉向量
        self.vectors = embedder.embed_documents(
            [chunk.to_context_text() for chunk in self.chunks]
        )

    def search(self, query, top_k=3):
        query_vector = self.embedder.embed_query(query)
        scored = [
            (cosine_similarity(query_vector, vector), i)
            for i, vector in enumerate(self.vectors)
        ]
        scored.sort(key=lambda pair: (-pair[0], pair[1]))

        # 語意搜尋每一塊都有分數（只是高低不同），所以一定回傳 top_k 塊
        return [
            SearchResult(chunk=self.chunks[i], rank=rank, score=round(s, 3))
            for rank, (s, i) in enumerate(scored[:top_k], start=1)
        ]


def reciprocal_rank_fusion(result_lists, top_k=3, k=60):
    """
    RRF：把好幾份排行榜合成一份。（PDF 02 第 11–12 頁）

    每一塊在每份榜上拿 1 / (k + 名次) 分，全部加起來，總分高的排前面。
    比喻：賽車積分制，看「名次」給分，不看各場比賽的原始成績，
    因為 BM25 分數（例如 8.2）和相似度（例如 0.71）單位不同，不能直接相加。
    """

    points = {}
    chunks = {}

    for results in result_lists:
        for r in results:
            chunk_id = r.chunk.chunk_id
            points[chunk_id] = points.get(chunk_id, 0) + 1 / (k + r.rank)
            chunks[chunk_id] = r.chunk

    ranking = sorted(points.items(), key=lambda pair: -pair[1])

    return [
        SearchResult(chunk=chunks[chunk_id], rank=rank, score=round(total, 4))
        for rank, (chunk_id, total) in enumerate(ranking[:top_k], start=1)
    ]


class HybridSearch:
    """
    混合搜尋：關鍵字搜尋和語意搜尋各跑一次，再用 RRF 合併。

    candidates：兩邊各拿前幾名來合併。拿多一點，才不會漏掉
        「一邊排第 6、另一邊排第 2」這種兩邊都覺得還不錯的塊。
    """

    def __init__(self, keyword_index, semantic_index, candidates=10):
        self.keyword_index = keyword_index
        self.semantic_index = semantic_index
        self.candidates = candidates

    def search(self, query, top_k=3):
        keyword_results = self.keyword_index.search(query, top_k=self.candidates)
        semantic_results = self.semantic_index.search(query, top_k=self.candidates)
        return reciprocal_rank_fusion([keyword_results, semantic_results], top_k=top_k)
