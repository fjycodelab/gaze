"""把数据模型转成前端 JSON。

只传原始数据(行文本 + kind),语法高亮交给前端 Shiki(VSCode 同款引擎)。
"""
from __future__ import annotations

from gaze.diff.model import Commit, DiffSet, Hunk, TriageItem


def hunk_to_json(h: Hunk) -> dict:
    return {
        "id": h.id,
        "file_path": h.file_path,
        "section": h.section,
        "added": h.added,
        "removed": h.removed,
        "new_start": h.new_start,
        "new_count": h.new_count,
        "lines": [
            {"kind": ln.kind, "text": ln.text, "old": ln.old_lineno, "new": ln.new_lineno}
            for ln in h.lines
        ],
    }


def diffset_to_json(ds: DiffSet) -> dict:
    return {
        "repo_path": ds.repo_path,
        "source_desc": ds.source_desc,
        "total_added": ds.total_added,
        "total_removed": ds.total_removed,
        "n_files": len(ds.files),
        "hunks": [hunk_to_json(h) for h in ds.all_hunks()],
    }


def commit_to_json(c: Commit) -> dict:
    return {"hash": c.hash, "short": c.short, "author": c.author,
            "date": c.date, "subject": c.subject}


def triage_to_json(it: TriageItem) -> dict:
    return {"hunk_id": it.hunk_id, "risk": it.risk, "category": it.category,
            "reason": it.reason, "mechanical": it.mechanical}
