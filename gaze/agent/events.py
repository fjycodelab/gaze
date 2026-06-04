"""agent 流式事件 —— loop 与 UI 之间的解耦协议。

loop 不知道 UI 长什么样,只往 on_event(AgentEvent) 吐事件;UI 自己决定怎么渲染。
这层解耦让将来换壳(web→vscode)时 loop 不用动。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

EventKind = Literal[
    "status",       # 流程状态(启动/结束/达到上限)
    "thought",      # agent 的文字思考
    "tool_call",    # agent 决定调用某工具
    "tool_result",  # 工具返回
    "final",        # agent 的最终回答
    "error",        # 出错
]


@dataclass
class AgentEvent:
    kind: EventKind
    text: str = ""
    tool_name: str = ""
    tool_input: dict = field(default_factory=dict)
    ok: bool = True

    def short_input(self, limit: int = 120) -> str:
        """工具入参的紧凑单行表示(UI 显示用)。"""
        import json

        try:
            s = json.dumps(self.tool_input, ensure_ascii=False)
        except (TypeError, ValueError):
            s = str(self.tool_input)
        return s if len(s) <= limit else s[:limit] + "…"
