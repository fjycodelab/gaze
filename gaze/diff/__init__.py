"""diff —— git diff 获取 + unified diff 解析 → hunk 数据模型。

纯逻辑层，不依赖 UI / LLM（CLAUDE.md：核心逻辑不依赖 UI，便于换壳）。
"""

from .model import DiffLine, Hunk, FileDiff, DiffSet, TriageItem, Commit
from .parser import (
    get_git_diff, parse_unified_diff, get_commits, get_commit_diff,
    list_files, file_as_diffset,
)

__all__ = [
    "DiffLine",
    "Hunk",
    "FileDiff",
    "DiffSet",
    "TriageItem",
    "Commit",
    "get_git_diff",
    "parse_unified_diff",
    "get_commits",
    "get_commit_diff",
    "list_files",
    "file_as_diffset",
]
