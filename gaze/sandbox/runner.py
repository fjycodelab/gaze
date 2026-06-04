"""代码执行沙箱 —— subprocess + 超时 + 输出截断。

probe 功能靠它实际跑代码看行为。参考 learn-claude-code s02 的 run_bash,
加上:独立临时工作目录、python 代码文件执行、危险命令粗过滤。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass

_MAX_OUTPUT = 20000  # 单次输出截断上限(防刷屏 / 撑爆 LLM 上下文)
_DANGEROUS = ("rm -rf /", "sudo ", "shutdown", "reboot", "mkfs", ":(){", "> /dev/sd")


@dataclass
class SandboxResult:
    ok: bool  # returncode == 0 且未超时
    stdout: str
    stderr: str
    returncode: int
    timed_out: bool

    def summary(self) -> str:
        """给 LLM / UI 看的紧凑结果。"""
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
        return s[:_MAX_OUTPUT] + f"\n... (truncated, {len(s)} chars total)"
    return s


def run_python(
    code: str,
    *,
    timeout: int = 15,
    cwd: str | None = None,
    python_exe: str | None = None,
) -> SandboxResult:
    """把 code 写进临时 .py 文件,用独立进程跑。

    python_exe 默认用当前解释器(= gaze conda 环境的 python,probe 跑的目标代码
    一般也在这个环境)。cwd 默认临时目录,也可传仓库路径让代码能 import 被测模块。
    """
    exe = python_exe or sys.executable
    with tempfile.TemporaryDirectory(prefix="gaze_probe_") as tmp:
        script = os.path.join(tmp, "_probe.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(code)
        run_cwd = cwd or tmp
        # 让被测代码能 import 仓库内的模块:把 cwd 注入 PYTHONPATH。
        env = dict(os.environ)
        env["PYTHONPATH"] = run_cwd + os.pathsep + env.get("PYTHONPATH", "")
        # 强制子进程 UTF-8:否则 Windows 上 print 中文/emoji 会 UnicodeEncodeError。
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        try:
            proc = subprocess.run(
                [exe, script],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, cwd=run_cwd, env=env,
            )
        except subprocess.TimeoutExpired as e:
            so = (e.stdout or "") if isinstance(e.stdout, str) else ""
            se = (e.stderr or "") if isinstance(e.stderr, str) else ""
            return SandboxResult(False, _trunc(so), _trunc(se), -1, True)
        return SandboxResult(
            ok=(proc.returncode == 0),
            stdout=_trunc(proc.stdout),
            stderr=_trunc(proc.stderr),
            returncode=proc.returncode,
            timed_out=False,
        )


def run_bash(command: str, *, timeout: int = 30, cwd: str | None = None) -> SandboxResult:
    """跑一条 shell 命令(agent 探索仓库用:git/ls/find 等)。粗过滤明显危险命令。"""
    if any(d in command for d in _DANGEROUS):
        return SandboxResult(False, "", f"Blocked dangerous command: {command}", -1, False)
    try:
        proc = subprocess.run(
            command, shell=True, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return SandboxResult(False, "", f"Timeout ({timeout}s)", -1, True)
    return SandboxResult(
        ok=(proc.returncode == 0),
        stdout=_trunc(proc.stdout),
        stderr=_trunc(proc.stderr),
        returncode=proc.returncode,
        timed_out=False,
    )
