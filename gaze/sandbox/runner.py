"""代码执行沙箱 —— subprocess + 超时 + 输出截断 + 静态安全检查。

⚠️ 这不是「绝对安全」沙箱(真隔离需容器/seccomp)。它做的是:AST 静态拦截明显危险操作
(文件写删 / 网络 / 子进程 / 动态执行) + 超时 + 临时工作目录,挡住「跑一下看行为」时
不慎执行到的破坏性代码。对本地、半可信代码够用。
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass

_MAX_OUTPUT = 20000  # 单次输出截断上限

# run_bash:只允许只读探索;写/删/网络/安装/git 写/重定向/管道/链式 一律拒绝。
_BASH_DANGER = (
    "rm ", "rm\t", "rmdir", "unlink", "del ", "erase ", "rd ", "format", "mkfs",
    "mv ", "move ", "cp ", "copy ", "dd ", ":(){", "shutdown", "reboot", "halt",
    "sudo", "chmod", "chown", "chgrp", "kill", "taskkill", "truncate",
    "curl", "wget", "ssh", "scp", "sftp", "nc ", "ncat", "telnet", "ftp ", "rsync",
    "pip ", "npm ", "yarn ", "pnpm ", "apt", "yum", "brew", "choco", "gem ",
    "git push", "git commit", "git reset", "git clean", "git checkout",
    "git rm", "git merge", "git rebase", "git stash", "git add", "git mv",
    ">", "|", "&", ";", "`", "$(",  # 重定向 / 管道 / 链式 / 命令替换(防注入与写)
)

# run_python AST 检查
_DANGER_IMPORTS = {
    "subprocess", "socket", "shutil", "ctypes", "multiprocessing", "requests",
    "urllib", "urllib2", "http", "httplib", "ftplib", "smtplib", "telnetlib",
    "pty", "fcntl", "signal", "webbrowser", "pickle", "marshal", "asyncio",
}
_OS_DANGER = {
    "system", "popen", "remove", "unlink", "rmdir", "removedirs", "rename", "renames",
    "replace", "chmod", "chown", "kill", "killpg", "abort", "fork", "putenv", "truncate",
    "exec", "execl", "execv", "execve", "execvp", "execvpe",
    "spawnl", "spawnv", "spawnve", "spawnvp", "spawnvpe",
}
_BUILTIN_DANGER = {"eval", "exec", "compile", "__import__", "input", "breakpoint"}


@dataclass
class SandboxResult:
    ok: bool
    stdout: str
    stderr: str
    returncode: int
    timed_out: bool

    def summary(self) -> str:
        parts = []
        if self.timed_out:
            parts.append("[TIMEOUT]")
        parts.append(f"[exit {self.returncode}]")
        if self.stdout:
            parts.append(f"--- stdout ---\n{self.stdout}")
        if self.stderr:
            parts.append(f"--- stderr ---\n{self.stderr}")
        return "\n".join(parts) if parts else "(no output)"


def _trunc(s: str) -> str:
    if len(s) > _MAX_OUTPUT:
        return (s[:_MAX_OUTPUT]
                + f"\n…[输出共 {len(s)} 字符,已截断显示前 {_MAX_OUTPUT};输出过多 → 让代码只 print 关键部分]")
    return s


def _is_write_open(node: ast.Call) -> bool:
    if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
        if any(c in node.args[1].value for c in "wax+"):
            return True
    for kw in node.keywords:
        if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            if any(c in kw.value.value for c in "wax+"):
                return True
    return False


def check_python_safety(code: str) -> "str | None":
    """AST 静态检查:命中危险操作返回其描述;安全返回 None。语法错放行(让它正常报错)。"""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in _DANGER_IMPORTS:
                    return f"import {a.name}"
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] in _DANGER_IMPORTS:
                return f"from {node.module} import …"
        elif isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name):
                if f.id in _BUILTIN_DANGER:
                    return f"{f.id}(…)"
                if f.id == "open" and _is_write_open(node):
                    return "open(..., 写模式)"
            elif isinstance(f, ast.Attribute):
                if isinstance(f.value, ast.Name) and f.value.id == "os" and f.attr in _OS_DANGER:
                    return f"os.{f.attr}(…)"
                if f.attr in {"rmtree", "move"}:  # shutil.rmtree / move(import 已拦,双保险)
                    return f"…{f.attr}(…)"
    return None


def run_python(code: str, *, timeout: int = 15, cwd: "str | None" = None,
               python_exe: "str | None" = None) -> SandboxResult:
    """把 code 写进临时 .py 跑(独立进程+超时)。先过 AST 安全检查,危险则拒绝。"""
    danger = check_python_safety(code)
    if danger is not None:
        return SandboxResult(
            False, "",
            f"[已拒绝:检测到危险操作「{danger}」。沙箱只允许只读/计算,禁止文件写删、网络、"
            "子进程、动态执行(eval/exec)。请改成纯读取或纯计算的代码来验证行为]",
            -1, False)

    exe = python_exe or sys.executable
    with tempfile.TemporaryDirectory(prefix="gaze_probe_") as tmp:
        script = os.path.join(tmp, "_probe.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(code)
        run_cwd = cwd or tmp
        env = dict(os.environ)
        env["PYTHONPATH"] = run_cwd + os.pathsep + env.get("PYTHONPATH", "")
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        try:
            proc = subprocess.run(
                [exe, script], capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, cwd=run_cwd, env=env,
            )
        except subprocess.TimeoutExpired as e:
            so = (e.stdout or "") if isinstance(e.stdout, str) else ""
            se = (e.stderr or "") if isinstance(e.stderr, str) else ""
            return SandboxResult(False, _trunc(so), _trunc(se), -1, True)
        return SandboxResult(
            ok=(proc.returncode == 0),
            stdout=_trunc(proc.stdout), stderr=_trunc(proc.stderr),
            returncode=proc.returncode, timed_out=False,
        )


def run_bash(command: str, *, timeout: int = 30, cwd: "str | None" = None) -> SandboxResult:
    """跑一条只读 shell 命令(git/ls/cat/grep 等探索)。写/删/网络/安装/重定向 等一律拒绝。"""
    low = command.lower()
    hit = next((d for d in _BASH_DANGER if d in low), None)
    if hit is not None:
        return SandboxResult(
            False, "", f"[已拒绝:命令含危险/写操作「{hit.strip()}」。run_bash 只用于只读探索"
            "(git log/status/show、ls、cat、grep、find 等),不允许写/删/网络/安装/重定向/管道]",
            -1, False)
    try:
        proc = subprocess.run(
            command, shell=True, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return SandboxResult(False, "", f"Timeout ({timeout}s)", -1, True)
    return SandboxResult(
        ok=(proc.returncode == 0),
        stdout=_trunc(proc.stdout), stderr=_trunc(proc.stderr),
        returncode=proc.returncode, timed_out=False,
    )
