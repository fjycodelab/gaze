"""sandbox —— 受限的代码执行(probe 功能用)。

CLAUDE.md:执行外部/用户/diff 里的代码必须用 sandbox 模块,禁止裸 subprocess。
原型级隔离:独立进程 + 超时 + 输出截断。不是安全沙箱(不防恶意代码),
够用于「跑一下看真实行为」的本地场景。
"""

from .runner import SandboxResult, run_python, run_bash

__all__ = ["SandboxResult", "run_python", "run_bash"]
