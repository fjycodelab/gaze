"""ast 提取局部调用关系 + 转 mermaid。

局部 = 当前 hunk 所在文件内:
- focus:行范围与 hunk 重叠的函数(= 本次改动的函数)
- callees:focus 调用的函数(本文件定义的连成 func 节点,其余当外部)
- callers:本文件里调用了 focus 的函数
跨文件 call graph 较重,留待后续(接口不变)。
"""
from __future__ import annotations

import ast
import os
import subprocess
from dataclasses import dataclass, field


@dataclass
class GraphNode:
    id: str
    label: str
    kind: str  # focus / func / external


@dataclass
class GraphEdge:
    src: str
    dst: str


@dataclass
class LocalGraph:
    nodes: list[GraphNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)
    note: str = ""


@dataclass
class _Func:
    name: str
    lineno: int
    end: int
    calls: set


def _call_name(func) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name):
            return f"{func.value.id}.{func.attr}"
        return func.attr
    return ""


def _collect(tree) -> list[_Func]:
    funcs: list[_Func] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            calls = set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    nm = _call_name(sub.func)
                    if nm:
                        calls.add(nm)
            funcs.append(_Func(node.name, node.lineno,
                               getattr(node, "end_lineno", node.lineno), calls))
    return funcs


def analyze_local(repo_path: str, file_path: str, line_start: int, line_end: int,
                  max_nodes: int = 24) -> "LocalGraph | None":
    """返回当前 hunk 牵动的局部关系图;非 .py / 文件不存在 / 解析失败 → None。"""
    full = os.path.join(repo_path, file_path) if repo_path else file_path
    if not (full.endswith(".py") and os.path.isfile(full)):
        return None
    try:
        with open(full, encoding="utf-8", errors="replace") as f:
            tree = ast.parse(f.read())
    except (SyntaxError, ValueError, OSError):
        return None

    funcs = _collect(tree)
    if not funcs:
        return None
    focus = [f for f in funcs if f.lineno <= line_end and f.end >= line_start]
    if not focus:
        return LocalGraph(note="这个改动不在某个函数内（模块级 / 导入区），暂无函数关系图。")

    defined = {f.name for f in funcs}
    g = LocalGraph(note="文件内的局部调用关系（✏️ = 本次改动的函数；灰色 = 外部调用）。")
    nid: dict[str, str] = {}

    def node(label: str, kind: str) -> str:
        if label not in nid:
            nid[label] = f"n{len(nid)}"
            g.nodes.append(GraphNode(nid[label], label, kind))
        return nid[label]

    focus_names = {f.name for f in focus}
    for ff in focus:
        fid = node(ff.name + " ✏️", "focus")
        for c in sorted(ff.calls):
            if len(g.nodes) >= max_nodes:
                break
            base = c.split(".")[-1]
            internal = base in defined or c in defined
            cid = node(base if internal else c, "func" if internal else "external")
            g.edges.append(GraphEdge(fid, cid))

    for f in funcs:
        if f.name in focus_names:
            continue
        hit = f.calls & focus_names
        if hit and len(g.nodes) < max_nodes:
            cid = node(f.name, "func")
            for name in hit:
                g.edges.append(GraphEdge(cid, nid[name + " ✏️"]))
    return g


def to_mermaid(g: LocalGraph) -> str:
    """LocalGraph → mermaid 文本(渲染层,可换:此处用 mermaid)。"""
    if not g.nodes:
        return ""
    lines = ["graph LR"]
    for n in g.nodes:
        label = n.label.replace('"', "'").replace("\n", " ")[:42]
        lines.append(f'  {n.id}["{label}"]:::{n.kind}')
    for e in g.edges:
        lines.append(f"  {e.src} --> {e.dst}")
    lines += [
        "classDef focus fill:#ffd966,stroke:#d49b00,color:#000",
        "classDef external fill:#f0f0f0,stroke:#bbb,color:#666",
        "classDef func fill:#dbeafe,stroke:#3b6cf0,color:#000",
    ]
    return "\n".join(lines)


def project_tree(repo_path: str, max_lines: int = 200) -> str:
    """项目文件树概览(git ls-files → 缩进树)——全局导读用它当「地图」。

    非 git / 空 / 失败 → 空串(调用方据此降级)。目录优先、按字母排序,超 max_lines 截断。
    """
    if not repo_path:
        return ""
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=false", "-C", repo_path, "ls-files"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return ""
    if proc.returncode != 0:
        return ""
    files = [f for f in proc.stdout.splitlines() if f.strip()]
    if not files:
        return ""

    tree: dict = {}
    for f in files:
        node = tree
        for part in f.split("/"):
            node = node.setdefault(part, {})

    lines: list[str] = []

    def render(node: dict, prefix: str = "") -> None:
        for name in sorted(node, key=lambda k: (not node[k], k.lower())):  # 目录优先
            if len(lines) >= max_lines:
                return
            is_dir = bool(node[name])
            lines.append(f"{prefix}{name}{'/' if is_dir else ''}")
            if is_dir:
                render(node[name], prefix + "  ")

    render(tree)
    if len(lines) >= max_lines:
        lines.append("…(文件较多，已截断)")
    return "\n".join(lines)


def file_symbols(repo_path: str, file_path: str) -> dict:
    """文件内函数/类定义名 → 定义行号(供「点函数名跳到定义」)。非 py / 失败 → {}。"""
    full = os.path.join(repo_path, file_path) if repo_path else file_path
    if not (full.endswith(".py") and os.path.isfile(full)):
        return {}
    try:
        with open(full, encoding="utf-8", errors="replace") as f:
            tree = ast.parse(f.read())
    except (SyntaxError, ValueError, OSError):
        return {}
    syms: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            syms.setdefault(node.name, node.lineno)  # 首个定义为准
    return syms
