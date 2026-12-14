"""
列出你的 GEMINI_API_KEY 現在可以用哪些「寫文字」的模型。

為什麼需要：
    A3、A4 練習時，gemini-3.5-flash-lite 和 gemini-3.5-flash 常常 503（太忙）或 504（太久），
    備援清單只有 2 個模型，兩個都忙就只能交給人工或跳過。
    用這個指令看看還有哪些模型可以加進備援清單。

執行方式：
    python manage.py list_gemini_models

找到想用的模型後，在 .env 加一行（逗號分隔，前面的先試）：
    GEMINI_RERANK_MODELS=gemini-3.5-flash-lite,gemini-3.5-flash,另一個模型名稱
這個設定會同時用在重新排序、寫回答、忠實度審核和 Agent。
"""

import os

from django.core.management.base import BaseCommand

from myapp.rerank_service import DEFAULT_RERANK_MODELS


class Command(BaseCommand):

    help = "列出這把金鑰可以用來產生文字的 Gemini 模型"

    def handle(self, *args, **options):
        from google import genai

        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        names = []
        for model in client.models.list():
            actions = model.supported_actions or []
            if "generateContent" in actions:
                names.append(model.name.removeprefix("models/"))

        current = os.getenv("GEMINI_RERANK_MODELS", "") or ",".join(DEFAULT_RERANK_MODELS)
        self.stdout.write(f"目前的備援清單：{current}\n")
        self.stdout.write("可以產生文字的模型（名稱有 flash 的通常比較快、比較便宜）：")
        for name in sorted(names):
            mark = "  ← 已在清單" if name in current.split(",") else ""
            self.stdout.write(f"  {name}{mark}")
