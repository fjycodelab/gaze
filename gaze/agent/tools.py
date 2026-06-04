"""agent 工具集 —— 让 agent 能自主探索被 review 的仓库 + 跑代码。

这些是 agent「手脚」:读文件、grep(下钻找函数定义靠它)、列目录、跑 python(沙箱)、
跑 shell。全部绑定到被 review 的 repo_path,且做基本越界保护。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from gaze.sandbox import run_bash, run_python

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea",
              "dist", "build", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
_CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".c",
             ".cpp", ".h", ".hpp", ".rb", ".php", ".cs", ".kt", ".swift", ".scala",
             ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".cfg", ".ini"}


class AgentTools:
    """绑定到某个仓库的 agent 工具。dispatch() 路由工具调用,schemas() 给 LLM 工具定义。"""

    def __init__(self, repo_path: str) -> None:
        self.repo_path = str(Path(repo_path or os.getcwd()).resolve())

    # ---- 工具 schema(Anthropic 原生 tool 定义)----
    def schemas(self) -> list[dict]:
        return [
            {
                "name": "read_file",
                "description": "读取仓库内某个文件的内容(带行号)。下钻理解函数实现时用。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "相对仓库根的文件路径"},
                        "limit": {"type": "integer", "description": "最多读多少行(可选)"},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "grep",
                "description": "在仓库里正则搜索代码。找某个函数/类的定义或调用点时用,例如搜 'def validate_token' 或 'validate_token\\\\('。",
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
                "description": "在沙箱里跑一段 Python(独立进程+超时)。probe 验证真实行为时用:可 import 仓库模块、构造输入、打印输出。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "code": {"type": "string", "description": "要执行的完整 Python 代码"},
                    },
                    "required": ["code"],
                },
            },
            {
                "name": "run_bash",
                "description": "在仓库目录跑一条 shell 命令(git/ls 等只读探索)。危险命令会被拦截。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string"},
                    },
                    "required": ["command"],
                },
            },
        ]

    # ---- dispatch ----
    def dispatch(self, name: str, inp: dict) -> str:
        if name == "read_file":
            return self._read_file(inp.get("path", ""), inp.get("limit"))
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
    def _safe(self, path: str) -> str | None:
        p = (Path(self.repo_path) / (path or ".")).resolve()
        if not str(p).startswith(self.repo_path):
            return None
        return str(p)

    # ---- 工具实现 ----
    def _read_file(self, path: str, limit: int | None) -> str:
        fp = self._safe(path)
        if fp is None:
            return f"[denied] 路径越出仓库范围: {path}"
        if not os.path.isfile(fp):
            return f"[not found] {path}"
        try:
            with open(fp, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            return f"[error] {e}"
        lines = text.splitlines()
        numbered = [f"{i + 1}\t{ln}" for i, ln in enumerate(lines)]
        if limit and limit < len(numbered):
            return "\n".join(numbered[:limit]) + f"\n... (还有 {len(lines) - limit} 行)"
        return "\n".join(numbered)[:20000]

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
                                hits.append(f"{rel}:{i}: {line.rstrip()}")
                                if len(hits) >= 100:
                                    hits.append("... (超过 100 处匹配,已截断)")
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
            full = os.path.join(fp, e)
            entries.append(f"{e}/" if os.path.isdir(full) else e)
        return "\n".join(entries) or "(empty)"
