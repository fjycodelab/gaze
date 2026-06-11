"""ast 结构分析:项目树地图 / 文件符号表(同文件跳转) / 跨文件找定义(下钻抽屉)。

(原「局部关系图 → mermaid」已删:被流程地图替代。)
"""
from __future__ import annotations

import ast
import os


def project_tree(repo_path: str, max_lines: int = 200) -> str:
    """项目文件树概览(缩进树)——全局导读用它当「地图」。

    复用 list_files(git ls-files,非 git 时文件系统兜底)。目录优先、字母排序,超 max_lines 截断。
    """
    if not repo_path:
        return ""
    from gaze.diff import list_files  # 延迟 import 避免模块级循环

    files = list_files(repo_path, max_files=2000)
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


def find_def_structured(repo_path: str, name: str) -> "dict | None":
    """跨文件找符号定义(函数/类/模块级变量),返回 {file, line, code}。

    两遍扫描:第一遍只认 def/class/function(优先,避免被局部赋值抢先);
    没找到再第二遍认赋值(模块级变量/常量,如 `_SESSIONS = OrderedDict()`)。
    .py 用 ast 精确取范围。找不到 → None。
    """
    import re as _re

    from gaze.agent.tools import _CODE_EXT, _SKIP_DIRS  # 纯逻辑层互引,无循环

    name = (name or "").strip().removesuffix("()").split(".")[-1]
    if not name or not _re.match(r"^[A-Za-z_]\w*$", name):
        return None
    esc = _re.escape(name)
    rx_def = _re.compile(
        rf"(\bdef\s+{esc}\b|\bclass\s+{esc}\b|\bfunction\s+{esc}\b|"
        rf"\b(?:func|fn)\s+{esc}\b|\b{esc}\s*=\s*(?:function\b|\()|"
        rf"\b(?:const|let|var)\s+{esc}\s*=)")
    rx_assign = _re.compile(rf"^\s*{esc}\s*(?::[^=\n]{{0,100}})?=(?!=)")  # 变量赋值(含类型注解)

    def _files():
        for root, dirs, files in os.walk(repo_path):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for fn in files:
                if os.path.splitext(fn)[1].lower() in _CODE_EXT:
                    yield os.path.join(root, fn)

    def _result(fpath: str, src: str, lines: list, i: int, is_def: bool) -> dict:
        rel = os.path.relpath(fpath, repo_path).replace(os.sep, "/")
        start, end = i, min(i + (30 if is_def else 12), len(lines))
        if fpath.endswith(".py"):
            try:
                tree = ast.parse(src)
                targets = ((ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                           if is_def else (ast.Assign, ast.AnnAssign))
                for node in ast.walk(tree):
                    if not isinstance(node, targets):
                        continue
                    if is_def:
                        hit = node.name == name
                    elif isinstance(node, ast.AnnAssign):
                        hit = isinstance(node.target, ast.Name) and node.target.id == name
                    else:
                        hit = any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
                    if hit:
                        start = node.lineno - 1
                        end = min(getattr(node, "end_lineno", node.lineno), start + 80)
                        break
            except (SyntaxError, ValueError):
                pass
        return {"file": rel, "line": start + 1, "code": "\n".join(lines[start:end])}

    assign_hit: "dict | None" = None
    for fpath in _files():
        try:
            with open(fpath, encoding="utf-8", errors="replace") as f:
                src = f.read()
        except OSError:
            continue
        lines = src.splitlines()
        for i, line in enumerate(lines):
            if rx_def.search(line):
                return _result(fpath, src, lines, i, is_def=True)  # def/class 直接赢
            if assign_hit is None and rx_assign.match(line):
                assign_hit = _result(fpath, src, lines, i, is_def=False)
                break  # 该文件已有赋值候选,继续找别的文件的 def
    return assign_hit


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
