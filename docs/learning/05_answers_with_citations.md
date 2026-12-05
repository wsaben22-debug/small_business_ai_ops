# 學習筆記 05：AI 寫回答、標出處、兩層拒答

> 完整圖解版：PDF 06《讓 AI 回答，每句都有出處》

## 這一步做了什麼

1. **`myapp/answer_service.py`**：完整的問答流程，依序是遮蔽個資、檢索拒答（門檻 0.70）、混合搜尋＋重新排序、請 Gemini 寫回答並回報引用、檢查引用、回答拒答。
2. **檢查引用 `check_answer`**：AI 引用了沒給它的資料，那個引用丟掉；說能回答卻沒有任何有效引用，改成拒答。
3. **共用零件 `GeminiCaller`**：重新排序和寫回答共用逾時、重試、換模型的保護。
4. **指令** `ask_rag "問題"`：問一題，看回答、出處和交給 AI 的資料。
5. **指令** `evaluate_answers`：用 46 題有答案、10 題沒答案的題目，量引用正確、誤拒、誤答。

## 動手試試看

```bash
python manage.py ask_rag "錢什麼時候會回到我的卡裡？"
python manage.py ask_rag "可以用 LINE Pay 付款嗎？"
python manage.py evaluate_answers
python manage.py test myapp.test_answer_service
```
