"""
檢查知識庫文件改了哪些地方，以及哪些評估題要重新確認（PDF 07）。不用 Gemini。

執行方式：
    python manage.py check_knowledge           # 比對現在的文件和清單
    python manage.py check_knowledge --save    # 確認沒問題後，更新清單（記得 commit）
"""

import json

from django.core.management.base import BaseCommand

from myapp.knowledge_changes import (
    affected_questions,
    build_manifest,
    compare_manifests,
    load_manifest,
    save_manifest,
)
from myapp.knowledge_service import load_knowledge_chunks
from myapp.management.commands.evaluate_refusal import NO_ANSWER_PATH
from myapp.retrieval_evaluation import load_questions


class Command(BaseCommand):

    help = "比對知識庫文件和清單，列出改動和受影響的評估題"

    def add_arguments(self, parser):
        parser.add_argument("--save", action="store_true", help="把現在的文件存成新的清單")

    def handle(self, *args, **options):
        current = build_manifest(load_knowledge_chunks())

        if options["save"]:
            save_manifest(current)
            self.stdout.write(self.style.SUCCESS(f"已更新清單：{len(current)} 塊。記得 git commit。"))
            return

        old = load_manifest()
        if old is None:
            self.stdout.write(self.style.WARNING("還沒有清單，先執行 python manage.py check_knowledge --save"))
            return

        changes = compare_manifests(old, current)
        if changes.is_empty():
            self.stdout.write(self.style.SUCCESS(f"知識庫沒有改動（{len(current)} 塊）。"))
            return

        for title, ids in [("新增", changes.added), ("刪除", changes.removed), ("內容改了", changes.changed)]:
            if ids:
                self.stdout.write(f"【{title}】{'、'.join(ids)}")
        for old_id, new_id in changes.moved.items():
            self.stdout.write(self.style.WARNING(f"【編號移動】{old_id} 的內容現在在 {new_id}"))

        rows = affected_questions(changes, load_questions())
        if rows:
            self.stdout.write("\n要重新確認的評估題（標準答案用到改過的塊）：")
            for item, ids in rows:
                self.stdout.write(f"  [{item['id']}] {item['question']}  ← {'、'.join(ids)}")

        no_answer = json.loads(NO_ANSWER_PATH.read_text(encoding="utf-8"))
        if changes.added:
            self.stdout.write(
                f"\n有新增的內容：也要重跑 evaluate_refusal，看 {len(no_answer)} 題「沒答案題」是不是變成有答案了。"
            )
        self.stdout.write("\n確認完、改好評估題後，執行 check_knowledge --save 更新清單。")
