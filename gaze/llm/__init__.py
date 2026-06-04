"""llm —— 对 llm_tools.ToolLLM 的封装(统一 LLM 入口)。

CLAUDE.md:LLM 调用必须经统一 abstraction,禁止散落直接调 provider SDK。
本模块是 gaze 里唯一 import llm_tools 的地方。
"""

from .client import get_llm, reset_llm, llm_stats

__all__ = ["get_llm", "reset_llm", "llm_stats"]
