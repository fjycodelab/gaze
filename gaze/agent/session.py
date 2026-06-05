"""GuidedSession —— 可多轮推进、可持久化的导师对话。

和一次性 run_agent 的区别:保留 messages 上下文,每次 step() 推进一步。
持久化:to_dict/from_dict 序列化(messages 已是 jsonable dict,见 loop._block_to_dict);
steps 是给前端恢复显示的对话；fingerprint 记录会话基于的代码版本(陈旧检测)。
"""
from __future__ import annotations

from typing import Callable

from .events import AgentEvent
from .loop import run_turn
from .tools import AgentTools


class GuidedSession:
    def __init__(self, system: str, opening: str, agent_tools: AgentTools, *,
                 repo: str = "", phase: str = "", target: str = "", fingerprint: str = "") -> None:
        self.system = system
        self.opening = opening
        self.agent_tools = agent_tools
        self.messages: list = [{"role": "user", "content": opening}]
        self.steps: list[dict] = []   # 显示用:[{role: you/mentor/divider, text}]
        self.repo = repo
        self.phase = phase
        self.target = target
        self.fingerprint = fingerprint

    def step(self, user_msg: str, on_event: Callable[[AgentEvent], None],
             display: "str | None" = None) -> str:
        """推进一步。user_msg 给 LLM;display 是前端展示文案(如「懂了，继续」),首步传空。"""
        if user_msg:
            self.messages.append({"role": "user", "content": user_msg})
            self.steps.append({"role": "you", "text": display or user_msg})
        text = run_turn(self.system, self.messages, self.agent_tools, on_event)
        self.steps.append({"role": "mentor", "text": text})
        return text

    def note_stale(self) -> None:
        """恢复陈旧存档时调:注入提示,让 LLM 以当前实际代码为准、必要时重新核对。"""
        self.messages.append({"role": "user", "content":
            "【系统提示】自上次会话以来，这个项目/文件的代码可能已经更新。继续时请以**当前实际代码**为准，"
            "涉及具体代码处主动用 read_file / grep 重新核对，不要照搬之前可能已过时的内容。"})
        self.steps.append({"role": "divider",
                           "text": "—— ⚠️ 代码自上次会话后可能已变化，已提醒 agent 重新核对 ——"})

    def to_dict(self) -> dict:
        return {
            "repo": self.repo, "phase": self.phase, "target": self.target,
            "fingerprint": self.fingerprint, "system": self.system, "opening": self.opening,
            "messages": self.messages, "steps": self.steps,
        }

    @classmethod
    def from_dict(cls, d: dict, agent_tools: AgentTools) -> "GuidedSession":
        s = cls(d.get("system", ""), d.get("opening", ""), agent_tools,
                repo=d.get("repo", ""), phase=d.get("phase", ""),
                target=d.get("target", ""), fingerprint=d.get("fingerprint", ""))
        s.messages = d.get("messages") or s.messages
        s.steps = d.get("steps", [])
        return s
