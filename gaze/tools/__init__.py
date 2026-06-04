"""tools —— 5 个 review 模式。

每个模式 = 一种「给 agent 的任务」:同一套 agent loop + 工具,换不同 system prompt
(存 prompts/)和任务拼装。triage 返回结构化评级,其余返回 markdown 文本(流式)。
"""

from .modes import (
    triage,
    explain,
    probe,
    demo,
    negative_space,
    start_read_session,
    start_critique_session,
    start_global_session,
)

__all__ = [
    "triage", "explain", "probe", "demo", "negative_space",
    "start_read_session", "start_critique_session", "start_global_session",
]
