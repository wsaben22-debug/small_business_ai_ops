"""
RAG 第三步：把文字變成「向量」（Embedding），讓電腦比較「意思」像不像。

比喻：
    Embedding 像是替每段文字在地圖上標一個座標。
    意思越像的兩段話，座標離得越近；
    「錢什麼時候回到我的卡裡」和「退款處理時程」用字完全不同，
    但在地圖上會落在差不多的位置，所以語意搜尋找得到。

兩個重要規則（PDF 02 第 5 頁、第 10 頁）：
    1. 文件和問題要用「同一個模型」轉向量，座標系才一樣。
    2. Gemini 會依用途調整向量，所以要告訴它這段文字是什麼：
         - 文件 → task_type="RETRIEVAL_DOCUMENT"
         - 問題 → task_type="RETRIEVAL_QUERY"

為什麼要快取（cache）？
    每轉一次向量都要呼叫一次 Gemini API，要花時間、也會用到額度。
    同一段文字轉出來的向量每次都一樣，所以存到檔案裡，下次直接拿來用。
"""

import hashlib
import json
import os
from pathlib import Path

from django.conf import settings


DEFAULT_MODEL = "gemini-embedding-001"

# 向量長度：Gemini 預設 3072 個數字，這裡縮成 768，快取檔小很多，準確度差不多
DEFAULT_DIMENSIONS = 768

# 快取檔放在 knowledge_base/ 底下，已加進 .gitignore，不會上傳到 GitHub
DEFAULT_CACHE_PATH = Path(settings.BASE_DIR) / "knowledge_base" / ".embedding_cache.json"


class EmbeddingCache:
    """
    把「文字 → 向量」存成一個 JSON 檔。

    比喻：像一本查好的字典。查過的字直接翻字典，沒查過的才去問 Gemini。
    """

    def __init__(self, path=DEFAULT_CACHE_PATH):
        self.path = Path(path)
        self.data = {}
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    @staticmethod
    def make_key(model, dimensions, task_type, text):
        # 文字可能很長，用 sha256 壓成固定長度的「指紋」當鑰匙
        fingerprint = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return f"{model}|{dimensions}|{task_type}|{fingerprint}"

    def get(self, key):
        return self.data.get(key)

    def set(self, key, vector):
        self.data[key] = vector

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data), encoding="utf-8")


class GeminiEmbedder:
    """
    呼叫 Gemini Embedding API，把文字轉成向量。

    只有真的需要時才建立 Gemini client，
    所以沒設定 GEMINI_API_KEY 時，關鍵字搜尋和測試照樣能跑。
    """

    def __init__(self, model=DEFAULT_MODEL, dimensions=DEFAULT_DIMENSIONS, cache=None):
        self.model = model
        self.dimensions = dimensions
        self.cache = cache if cache is not None else EmbeddingCache()
        self._client = None

    def client(self):
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        return self._client

    def embed(self, texts, task_type):
        """把一批文字轉成向量；查得到快取的就不呼叫 API。"""

        keys = [
            EmbeddingCache.make_key(self.model, self.dimensions, task_type, t)
            for t in texts
        ]
        missing = [t for t, k in zip(texts, keys) if self.cache.get(k) is None]

        if missing:
            from google.genai import types

            from .usage import usage

            try:
                response = self.client().models.embed_content(
                    model=self.model,
                    contents=missing,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=self.dimensions,
                    ),
                )
            except Exception:
                usage.record("向量", ok=False)
                raise
            usage.record("向量", ok=True)
            for text, embedding in zip(missing, response.embeddings):
                key = EmbeddingCache.make_key(self.model, self.dimensions, task_type, text)
                self.cache.set(key, [round(v, 6) for v in embedding.values])
            self.cache.save()

        return [self.cache.get(k) for k in keys]

    def embed_documents(self, texts):
        return self.embed(texts, task_type="RETRIEVAL_DOCUMENT")

    def embed_query(self, text):
        return self.embed([text], task_type="RETRIEVAL_QUERY")[0]
