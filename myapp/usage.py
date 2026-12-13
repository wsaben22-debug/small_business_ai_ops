"""
記錄這次執行「真的呼叫了 Gemini 幾次」（PDF A4）。

為什麼要記？
    A3 練習時你問：「再跑一次還是會呼叫 Gemini，費用會不會上升？」
    要回答這個問題，先要有數字：每題呼叫幾次、花在哪一段、失敗幾次。
    沒有數字就去「優化」，常常省錯地方。

只算「真的送到 Gemini」的呼叫；從快取拿到的不算（快取不花錢）。
"""

from collections import Counter


class GeminiUsage:

    def __init__(self):
        self.reset()

    def reset(self):
        self.calls = Counter()      # 成功的呼叫，依用途分：Agent 決定、重新排序、寫回答……
        self.failures = Counter()   # 失敗的呼叫（503、504、429、404……）

    def record(self, label, ok):
        (self.calls if ok else self.failures)[label] += 1

    @property
    def total_calls(self):
        return sum(self.calls.values())

    @property
    def total_failures(self):
        return sum(self.failures.values())

    def snapshot(self):
        return Counter(self.calls), Counter(self.failures)

    def summary(self):
        """例：Gemini 呼叫 3 次（Agent 決定 2、寫回答 1），失敗 1 次"""

        if not self.total_calls and not self.total_failures:
            return "Gemini 呼叫 0 次（全部用快取）"
        parts = "、".join(f"{label} {n}" for label, n in self.calls.most_common())
        text = f"Gemini 呼叫 {self.total_calls} 次（{parts or '無'}）"
        if self.total_failures:
            text += f"，失敗 {self.total_failures} 次"
        return text


# 整個程式共用一個計數器
usage = GeminiUsage()
