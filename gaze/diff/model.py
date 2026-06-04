"""diff 数据模型 —— 一次 review 的核心数据单位。

设计原则:
- hunk 是 review 的最小单位(不是文件、不是行)。triage / explain / probe / predict /
  negative-space 全部围绕「选中的 hunk」展开。
- 每个 hunk 有稳定 id(`<path>::h<idx>`),UI 选中、agent 引用都靠它。
- 模型只装数据 + 纯计算(行数、重建文本),不碰 IO / LLM / UI。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

LineKind = Literal["context", "add", "del"]
ChangeType = Literal["added", "modified", "deleted", "renamed"]
RiskLevel = Literal["high", "medium", "low"]


@dataclass
class DiffLine:
    """diff 里的一行。text 不含前导的 +/-/空格标记。"""

    kind: LineKind
    text: str
    old_lineno: int | None = None  # 在旧文件中的行号(add 行为 None)
    new_lineno: int | None = None  # 在新文件中的行号(del 行为 None)

    def marker(self) -> str:
        return {"context": " ", "add": "+", "del": "-"}[self.kind]


@dataclass
class Hunk:
    """一个 @@ ... @@ 块。review 的最小操作单位。"""

    id: str
    file_path: str  # 新路径(rename 时为新名)
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    section: str  # @@ 行尾的函数/类上下文(git 自动给的 "def foo" 之类)
    lines: list[DiffLine] = field(default_factory=list)

    @property
    def added(self) -> int:
        return sum(1 for ln in self.lines if ln.kind == "add")

    @property
    def removed(self) -> int:
        return sum(1 for ln in self.lines if ln.kind == "del")

    @property
    def is_pure_addition(self) -> bool:
        return self.removed == 0 and self.added > 0

    def header_line(self) -> str:
        head = f"@@ -{self.old_start},{self.old_count} +{self.new_start},{self.new_count} @@"
        return f"{head} {self.section}".rstrip()

    def to_text(self, with_header: bool = True) -> str:
        """重建 unified diff 文本 —— 喂给 LLM 看的标准形态。"""
        body = "\n".join(f"{ln.marker()}{ln.text}" for ln in self.lines)
        if with_header:
            return f"{self.header_line()}\n{body}"
        return body

    def code_after(self) -> str:
        """新版本代码片段(context + add 行)—— 给 CodeMirror 高亮显示用。"""
        return "\n".join(ln.text for ln in self.lines if ln.kind in ("context", "add"))

    def code_before(self) -> str:
        """旧版本代码片段(context + del 行)。"""
        return "\n".join(ln.text for ln in self.lines if ln.kind in ("context", "del"))


@dataclass
class FileDiff:
    """一个文件的全部 hunks + 变更类型。"""

    path: str  # 新路径
    old_path: str  # 旧路径(rename 才不同)
    change_type: ChangeType
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def added(self) -> int:
        return sum(h.added for h in self.hunks)

    @property
    def removed(self) -> int:
        return sum(h.removed for h in self.hunks)


@dataclass
class DiffSet:
    """一次 review 的全部改动 = 多个文件的 diff。"""

    files: list[FileDiff] = field(default_factory=list)
    repo_path: str = ""
    source_desc: str = ""  # "working tree (vs HEAD)" / "main..HEAD" / "pasted diff"

    def all_hunks(self) -> list[Hunk]:
        return [h for f in self.files for h in f.hunks]

    def get_hunk(self, hunk_id: str) -> Hunk | None:
        for h in self.all_hunks():
            if h.id == hunk_id:
                return h
        return None

    @property
    def total_added(self) -> int:
        return sum(f.added for f in self.files)

    @property
    def total_removed(self) -> int:
        return sum(f.removed for f in self.files)

    def is_empty(self) -> bool:
        return not self.all_hunks()


@dataclass
class TriageItem:
    """triage 对单个 hunk 的评级结果。"""

    hunk_id: str
    risk: RiskLevel
    category: str  # logic / security / io / concurrency / perf / api / test / mechanical ...
    reason: str  # 一句话:为什么是这个风险
    mechanical: bool = False  # 纯机械改动(改名/格式化/import 排序),可折叠

    RISK_ORDER = {"high": 0, "medium": 1, "low": 2}

    def sort_key(self) -> int:
        return self.RISK_ORDER.get(self.risk, 3)


@dataclass
class Commit:
    """一个 git 提交(diff 树的一个节点)。"""

    hash: str
    short: str
    author: str
    date: str
    subject: str
