"""GuidedSession —— 可多轮推进的导师对话(导师带读的核心)。

和一次性 run_agent 的区别:它**保留 messages 上下文**,每次 step() 只推进一步(到
end_turn 就停),把控制权交回给人。人回应后用同一上下文继续 —— 这就是「一步步带读」。
"""
from __future__ import annotations

from typing import Callable

from .events import AgentEvent
from .loop import run_turn
from .tools import AgentTools


class GuidedSession:
    def __init__(self, system: str, opening: str, agent_tools: AgentTools) -> None:
        self.system = system
        self.agent_tools = agent_tools
        self.messages: list = [{"role": "user", "content": opening}]

    def step(self, user_msg: str, on_event: Callable[[AgentEvent], None]) -> str:
        """推进一步。user_msg 是人的回应(继续/没懂/具体问题);首步传空字符串。"""
        if user_msg:
            self.messages.append({"role": "user", "content": user_msg})
        return run_turn(self.system, self.messages, self.agent_tools, on_event)
