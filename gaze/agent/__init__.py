"""agent —— while-tool_use 循环 + agent 工具 + 流式事件。

人在回路的关键:loop 每一步(thought / tool_call / tool_result)都通过 on_event
回调流式吐出,让 UI 实时显示 agent「在 read 什么、跑什么」,而不是只给最终结论。
"""

from .events import AgentEvent, EventKind
from .tools import AgentTools
from .loop import run_agent, run_turn
from .session import GuidedSession

__all__ = ["AgentEvent", "EventKind", "AgentTools", "run_agent", "run_turn", "GuidedSession"]
