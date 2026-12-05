"""
知識庫更新：文件改了以後，要知道「哪些東西要重新確認」（PDF 07）。

問題：
    政策文件會改（退款天數改了、多了一段新規定）。
    改完以後，向量會自動重算（快取鑰匙含文字內容），但有兩件事不會自動發現：
      1. 評估題的標準答案寫的是「編號」，例如 refund_policy.md#4。
         在文件中間插入一段，後面的編號全部往後移一號，標準答案就默默變錯了。
      2. 哪些題目的答案「內容」變了，需要人重新看 AI 的回答對不對。

做法（比喻：圖書館的館藏清單）：
    把每一塊的「編號 → 內容指紋」存成一份清單（index_manifest.json），放進 Git。
    文件改了以後，拿現在的文件和清單比對，就知道哪些塊是新增、刪除、內容改了、或編號移動了，
    以及哪些評估題用到這些塊。確認沒問題，再更新清單。
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

from .rerank_service import chunk_fingerprint


DEFAULT_MANIFEST_PATH = Path(settings.BASE_DIR) / "knowledge_base" / "index_manifest.json"


def build_manifest(chunks):
    """放進：所有 chunk → 得到：{編號: 內容指紋}"""

    return {c.chunk_id: chunk_fingerprint(c) for c in chunks}


def load_manifest(path=DEFAULT_MANIFEST_PATH):
    path = Path(path)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_manifest(manifest, path=DEFAULT_MANIFEST_PATH):
    Path(path).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


@dataclass
class KnowledgeChanges:
    added: list = field(default_factory=list)      # 新的編號
    removed: list = field(default_factory=list)    # 不見的編號
    changed: list = field(default_factory=list)    # 編號一樣，內容不一樣
    moved: dict = field(default_factory=dict)      # 內容一樣，編號換了：{舊編號: 新編號}

    def is_empty(self):
        return not (self.added or self.removed or self.changed or self.moved)


def compare_manifests(old, new):
    """
    比對新舊清單。

    放進：舊 {"a#1": "x", "a#2": "y"}，新 {"a#1": "x", "a#2": "z", "a#3": "y"}
    得到：changed=["a#2"]（#2 內容變了），added=["a#3"]，moved={"a#2": "a#3"}（舊 #2 的內容搬到 #3）
    """

    changes = KnowledgeChanges()
    for chunk_id, fingerprint in new.items():
        if chunk_id not in old:
            changes.added.append(chunk_id)
        elif old[chunk_id] != fingerprint:
            changes.changed.append(chunk_id)
    changes.removed = [chunk_id for chunk_id in old if chunk_id not in new]

    # 編號移動：舊的某塊內容，現在出現在另一個編號
    new_by_fingerprint = {fp: chunk_id for chunk_id, fp in new.items()}
    for chunk_id, fingerprint in old.items():
        new_id = new_by_fingerprint.get(fingerprint)
        if new_id and new_id != chunk_id:
            changes.moved[chunk_id] = new_id
    return changes


def affected_questions(changes, questions):
    """
    哪些評估題的標準答案，用到了「內容改了、被刪掉、或編號移動」的塊。
    回傳 [(題目, 受影響的編號清單)]
    """

    touched = set(changes.changed) | set(changes.removed) | set(changes.moved)
    rows = []
    for item in questions:
        hit = [chunk_id for chunk_id in item["expected"] if chunk_id in touched]
        if hit:
            rows.append((item, hit))
    return rows
