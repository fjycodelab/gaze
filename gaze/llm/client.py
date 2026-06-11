"""ToolLLM 单例封装。

llm_tools.py 在项目根目录(用户提供,已验证可连)。包内 import 它需要根目录在
sys.path —— 这里用文件位置反推根目录并注入,保证从任何 cwd 跑都能 import。
"""
from __future__ import annotations

import pathlib
import sys

# gaze/gaze/llm/client.py → parents[2] = 项目根(含 llm_tools.py / .env)
_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from llm_tools import ToolLLM  # noqa: E402  (必须在 sys.path 调整后)

_llm: ToolLLM | None = None


def get_llm() -> ToolLLM:
    """获取全局 ToolLLM 单例(从 .env 读 NASCD_LLM_*)。

    review 任务要稳定可复现 → 低 temperature。max_tokens 给足,解释/probe 输出可能长。
    """
    global _llm
    if _llm is None:
        # 显式从项目根加载 .env:from_env 内部的 load_dotenv() 按 cwd 找,
        # server 若从其他目录启动会拿不到凭证(已踩过坑)。不覆盖已有环境变量。
        from dotenv import load_dotenv
        load_dotenv(_ROOT / ".env")
        _llm = ToolLLM.from_env(max_tokens=4096, temperature=0.2)
    return _llm


def reset_llm() -> None:
    """清空单例(换配置 / 测试用)。"""
    global _llm
    _llm = None


def llm_stats() -> dict:
    """累计调用 / token 统计(成本可见)。"""
    if _llm is None:
        return {"calls": 0, "tok_in": 0, "tok_out": 0, "cache_read": 0, "cache_creation": 0}
    return {"calls": _llm.n_calls, "tok_in": _llm.tok_in, "tok_out": _llm.tok_out,
            "cache_read": getattr(_llm, "cache_read", 0), "cache_creation": getattr(_llm, "cache_creation", 0)}
