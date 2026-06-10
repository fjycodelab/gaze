"""agent 工具集 —— 让 agent 能自主探索被 review 的仓库 + 跑代码。

read_file(可分页) / find_definition(跨文件找符号定义) / grep / list_dir / run_python / run_bash。
全部绑定到 repo_path,做越界保护。**所有截断都显式告知 agent + 给出续读方式**(否则工具不可用)。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from gaze.sandbox import run_bash, run_python

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea",
              "dist", "build", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".gaze"}
_CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".c",
             ".cpp", ".h", ".hpp", ".rb", ".php", ".cs", ".kt", ".swift", ".scala",
             ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".cfg", ".ini", ".vue"}
_READ_DEFAULT_LINES = 400   # read_file 一次默认最多读多少行
_READ_MAX_CHARS = 18000     # 单次返回字符兜底上限


class AgentTools:
    """绑定到某个仓库的 agent 工具。dispatch() 路由调用,schemas() 给 LLM 工具定义。"""

    def __init__(self, repo_path: str) -> None:
        self.repo_path = str(Path(repo_path or os.getcwd()).resolve())

    # ---- 工具 schema ----
    def schemas(self) -> list[dict]:
        return [
            {
                "name": "read_file",
                "description": "读取仓库内文件(带行号)。大文件会分页:返回会告诉你总行数和如何用 offset 续读。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "相对仓库根的文件路径"},
                        "offset": {"type": "integer", "description": "从第几行开始读(0-based,翻页用)"},
                        "limit": {"type": "integer", "description": "本次最多读多少行(默认 400)"},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "find_definition",
                "description": "★跨文件★找一个函数/类/符号的定义并返回其代码。当前文件里调用了别处定义的函数、想读懂它时,优先用这个(比 grep+read 两步快,且能跨文件 —— 这是建立全局理解的关键工具)。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "函数/类/符号名(不带括号)"},
                    },
                    "required": ["name"],
                },
            },
            {
                "name": "grep",
                "description": "在仓库里正则搜索代码(找调用点、用法、字符串等)。结果过多会截断并提示缩小范围。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string", "description": "正则表达式"},
                        "path": {"type": "string", "description": "限定子目录(可选)"},
                    },
                    "required": ["pattern"],
                },
            },
            {
                "name": "list_dir",
                "description": "列出仓库内某目录的文件和子目录。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "相对仓库根的目录路径,默认根"},
                    },
                },
            },
            {
                "name": "run_python",
                "description": "在沙箱里跑 Python(独立进程+超时+安全限制)。可 import 仓库模块、构造输入、打印输出。注意:破坏性/网络/动态执行的代码会被拒绝。",
                "input_schema": {
                    "type": "object",
                    "properties": {"code": {"type": "string", "description": "要执行的完整 Python 代码"}},
                    "required": ["code"],
                },
            },
            {
                "name": "run_bash",
                "description": "在仓库目录跑一条只读 shell 命令(git/ls/cat 等探索)。写/删/网络等危险命令会被拒绝。",
                "input_schema": {
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                    "required": ["command"],
                },
            },
        ]

    # ---- dispatch ----
    def dispatch(self, name: str, inp: dict) -> str:
        if name == "read_file":
            return self._read_file(inp.get("path", ""), inp.get("limit"), inp.get("offset", 0))
        if name == "find_definition":
            return self._find_definition(inp.get("name", ""))
        if name == "grep":
            return self._grep(inp.get("pattern", ""), inp.get("path", ""))
        if name == "list_dir":
            return self._list_dir(inp.get("path", ""))
        if name == "run_python":
            return run_python(inp.get("code", ""), cwd=self.repo_path).summary()
        if name == "run_bash":
            return run_bash(inp.get("command", ""), cwd=self.repo_path).summary()
        return f"[unknown tool] {name}"

    # ---- 越界保护 ----
    def _safe(self, path: str) -> "str | None":
        p = (Path(self.repo_path) / (path or ".")).resolve()
        if not str(p).startswith(self.repo_path):
            return None
        return str(p)

    # ---- 工具实现 ----
    def _read_file(self, path: str, limit: "int | None", offset: int = 0) -> str:
        fp = self._safe(path)
        if fp is None:
            return f"[denied] 路径越出仓库范围: {path}"
        if not os.path.isfile(fp):
            return f"[not found] {path}"
        try:
            with open(fp, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError as e:
            return f"[error] {e}"
        total = len(lines)
        offset = max(0, int(offset or 0))
        win = limit if (limit and int(limit) > 0) else _READ_DEFAULT_LINES
        chunk = lines[offset:offset + win]
        end = offset + len(chunk)
        body = "\n".join(f"{offset + i + 1}\t{ln}" for i, ln in enumerate(chunk))
        if len(body) > _READ_MAX_CHARS:   # 字符兜底:本段太长(几行超长)
            body = body[:_READ_MAX_CHARS] + "\n…[本段字符过长已截断;可减小 limit 或用 grep 定位关键行]"
        header = f"[{path} 共 {total} 行,本次显示 {offset + 1}-{end}]"
        tail = ""
        if end < total:
            tail = f"\n[⚠️ 还有 {total - end} 行未显示 → 用 read_file(path=\"{path}\", offset={end}) 继续读]"
        return f"{header}\n{body}{tail}"

    def _find_definition(self, name: str) -> str:
        """跨文件找函数/类/符号定义,返回定义文件:行 + 代码片段(最多 5 处)。"""
        name = name.strip()
        if not name or not re.match(r"^[A-Za-z_]\w*$", name):
            return "[error] name 需是合法标识符(函数/类名,不带括号)"
        esc = re.escape(name)
        rx = re.compile(
            rf"(\bdef\s+{esc}\b|\bclass\s+{esc}\b|\bfunction\s+{esc}\b|"
            rf"\b(?:func|fn)\s+{esc}\b|\b{esc}\s*=\s*(?:function\b|\()|"
            rf"\b(?:const|let|var)\s+{esc}\s*=)"
        )
        found: list[str] = []
        for root, dirs, files in os.walk(self.repo_path):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for fn in files:
                if os.path.splitext(fn)[1].lower() not in _CODE_EXT:
                    continue
                fpath = os.path.join(root, fn)
                try:
                    with open(fpath, encoding="utf-8", errors="replace") as f:
                        flines = f.read().splitlines()
                except OSError:
                    continue
                for i, line in enumerate(flines):
                    if rx.search(line):
                        rel = os.path.relpath(fpath, self.repo_path)
                        span = min(28, len(flines) - i)
                        snippet = "\n".join(f"{i + 1 + j}\t{flines[i + j]}" for j in range(span))
                        found.append(f"=== {rel}:{i + 1} ===\n{snippet}")
                        if len(found) >= 5:
                            return "\n\n".join(found) + "\n\n…[匹配较多,只列前 5 处]"
                        break  # 每文件取第一处定义即可
        if not found:
            return f"(未找到 `{name}` 的定义;可能来自第三方库 / 动态生成 / 是内置)"
        return "\n\n".join(found)

    def _grep(self, pattern: str, path: str = "") -> str:
        if not pattern:
            return "[error] 空 pattern"
        try:
            rx = re.compile(pattern)
        except re.error as e:
            return f"[bad regex] {e}"
        base = self._safe(path) if path else self.repo_path
        if base is None or not os.path.exists(base):
            return f"[not found] {path}"
        hits: list[str] = []
        walk_root = base if os.path.isdir(base) else os.path.dirname(base)
        for root, dirs, files in os.walk(walk_root):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for fn in files:
                if os.path.splitext(fn)[1].lower() not in _CODE_EXT:
                    continue
                fp = os.path.join(root, fn)
                try:
                    with open(fp, encoding="utf-8", errors="replace") as f:
                        for i, line in enumerate(f, 1):
                            if rx.search(line):
                                rel = os.path.relpath(fp, self.repo_path)
                                hits.append(f"{rel}:{i}: {line.rstrip()[:200]}")
                                if len(hits) >= 100:
                                    hits.append("…[⚠️ 超过 100 处匹配,已截断 → 用更精确的 pattern 或 path 缩小范围]")
                                    return "\n".join(hits)
                except OSError:
                    continue
        return "\n".join(hits) if hits else "(no matches)"

    def _list_dir(self, path: str = "") -> str:
        fp = self._safe(path or ".")
        if fp is None or not os.path.isdir(fp):
            return f"[not a dir] {path}"
        entries = []
        for e in sorted(os.listdir(fp)):
            if e in _SKIP_DIRS:
                continue
            entries.append(f"{e}/" if os.path.isdir(os.path.join(fp, e)) else e)
            if len(entries) >= 200:
                entries.append("…[条目过多,已截断 200]")
                break
        return "\n".join(entries) or "(empty)"
