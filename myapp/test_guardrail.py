"""
PDF 07 的測試：回答護欄、知識庫更新檢查。都不用 Gemini。
"""

from django.test import SimpleTestCase

from .answer_service import REFUSAL_MESSAGE, AnswerOutput
from .guardrail_service import find_promises
from .knowledge_changes import affected_questions, build_manifest, compare_manifests
from .test_answer_service import FakeAnswerer, service
from .test_semantic_retrieval import make_chunk


class FindPromisesTests(SimpleTestCase):

    def test_catches_approval_and_amount_promises(self):
        hits = find_promises("您好，退款已核准，會補償您 200 元。")
        self.assertIn("已核准", hits)
        self.assertIn("補償您 200 元", hits)

    def test_normal_policy_answer_passes(self):
        # 說明流程（審核核准「後」才入帳）不是承諾
        self.assertEqual(find_promises("退款經人工審核核准後，信用卡約 7 到 14 個工作天入帳。"), [])

    def test_reminding_customer_with_yiding_yao_passes(self):
        self.assertEqual(find_promises("請您一定要在 3 天內提供照片。"), [])

    def test_quoted_words_are_explanation_not_promise(self):
        # q29「回覆顧客時要避免哪些字眼？」的正確回答，會把禁止字眼寫在「」裡
        self.assertEqual(find_promises("請避免使用「一定」、「馬上」、「保證」等字眼。"), [])

    def test_real_q29_answer_passes(self):
        # 使用者電腦上 evaluate_answers 的真實回答（PDF 07 練習）
        answer = "回覆顧客時應避免使用過度保證的字眼，例如「一定」、「馬上」、「保證」。"
        self.assertEqual(find_promises(answer), [])

    def test_real_q34_computed_voucher_amount_is_caught(self):
        # PDF 08 忠實度檢查抓到的真實回答：替顧客算出具體金額，違反「不得說出具體補償金額」
        answer = "針對您的訂單金額 1,200 元，購物金最多可達 120 元。"
        self.assertEqual(find_promises(answer), ["購物金最多可達 120 元"])

    def test_policy_voucher_limit_passes(self):
        # q17 這種「說明政策上限」的回答不能攔
        answer = "購物金最高為訂單金額的 10%，且不超過 300 元。"
        self.assertEqual(find_promises(answer), [])

    def test_promise_outside_quotes_is_still_caught(self):
        self.assertEqual(find_promises("我們保證不會說「馬上」。"), ["保證"])


class GuardrailInServiceTests(SimpleTestCase):

    def test_promise_is_blocked_and_handed_to_human(self):
        output = AnswerOutput(answerable=True, answer="您的退款已核准，3 天內入帳。", citations=["refund#4"])
        result = service(answerer=FakeAnswerer(output)).ask("錢什麼時候回來？")
        self.assertTrue(result.refused)
        self.assertEqual(result.answer, REFUSAL_MESSAGE)
        self.assertIn("回答護欄", result.reason)
        self.assertIn("已核准", result.reason)
        self.assertEqual(result.ai_answer, "您的退款已核准，3 天內入帳。")


class KnowledgeChangesTests(SimpleTestCase):

    def test_detects_added_changed_removed(self):
        old = build_manifest([make_chunk("a#1", "甲", "一"), make_chunk("a#2", "乙", "二")])
        new = build_manifest([make_chunk("a#1", "甲", "一改"), make_chunk("a#3", "丙", "三")])
        changes = compare_manifests(old, new)
        self.assertEqual(changes.changed, ["a#1"])
        self.assertEqual(changes.added, ["a#3"])
        self.assertEqual(changes.removed, ["a#2"])

    def test_inserting_a_section_moves_later_ids(self):
        # 在中間插入一段，原本的 #2 變成 #3：標準答案寫 #2 的題目會默默變錯
        old = build_manifest([make_chunk("a#1", "甲", "一"), make_chunk("a#2", "乙", "二")])
        new = build_manifest([
            make_chunk("a#1", "甲", "一"), make_chunk("a#2", "新", "新的"), make_chunk("a#3", "乙", "二"),
        ])
        changes = compare_manifests(old, new)
        self.assertEqual(changes.moved, {"a#2": "a#3"})

    def test_lists_questions_whose_answer_chunk_changed(self):
        old = build_manifest([make_chunk("a#1", "甲", "一"), make_chunk("a#2", "乙", "二")])
        new = build_manifest([make_chunk("a#1", "甲", "一改"), make_chunk("a#2", "乙", "二")])
        questions = [
            {"id": "q1", "question": "甲？", "expected": ["a#1"]},
            {"id": "q2", "question": "乙？", "expected": ["a#2"]},
        ]
        rows = affected_questions(compare_manifests(old, new), questions)
        self.assertEqual([(item["id"], ids) for item, ids in rows], [("q1", ["a#1"])])

    def test_no_changes_is_empty(self):
        manifest = build_manifest([make_chunk("a#1", "甲", "一")])
        self.assertTrue(compare_manifests(manifest, manifest).is_empty())


class ManifestUpToDateTests(SimpleTestCase):
    """
    提醒用的測試：改了知識庫文件，卻忘了跑 check_knowledge，這個測試會失敗。
    失敗時：python manage.py check_knowledge → 確認評估題 → check_knowledge --save
    """

    def test_committed_manifest_matches_current_documents(self):
        from .knowledge_changes import load_manifest
        from .knowledge_service import load_knowledge_chunks

        current = build_manifest(load_knowledge_chunks())
        self.assertEqual(
            load_manifest(), current,
            "知識庫文件改過了，但清單沒更新：請執行 python manage.py check_knowledge",
        )
