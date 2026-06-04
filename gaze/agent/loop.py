"""agent loop —— gaze 的心脏。

就是 learn-claude-code s01/s02 那个模式:while stop_reason == 'tool_use' 反复
调 LLM、执行工具、回灌结果。区别只在:每一步都 on_event 流式吐给 UI(人在回路)。
"""
from __future__ import annotations

import time
from typing import Callable

from gaze.llm import get_llm

from .events import AgentEvent
from .tools import AgentTools

OnEvent = Callable[[AgentEvent], None]

_RATE_KEYS = ("频繁", "rate", "Rate", "429", "too many", "Too Many",
              "overloaded", "Overloaded", "限流", "稍后")


def _call_with_retry(llm, system, messages, tools, on_event, max_retries: int = 5):
    """调 LLM,遇限流类错误指数退避重试。返回 ToolResponse 或 None(彻底失败)。

    在后台线程里跑(见 ui._stream_agent),time.sleep 不阻塞 UI 主协程;
    退避期间发 status 事件,用户能看到「被限流，等待重试」而不是直接失败。
    """
    delay = 3
    for attempt in range(max_retries):
        try:
            return llm.call(system=system, messages=messages, tools=tools)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            is_rate = any(k in msg for k in _RATE_KEYS)
            if is_rate and attempt < max_retries - 1:
                on_event(AgentEvent(
                    "status", f"被限流，{delay}s 后重试（{attempt + 1}/{max_retries - 1}）…"))
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            on_event(AgentEvent("error", f"LLM 调用失败: {e}", ok=False))
            return None
    return None


def run_agent(
    *,
    system: str,
    task: str,
    agent_tools: AgentTools,
    on_event: OnEvent,
    max_turns: int = 16,
) -> str:
    """跑一轮 agent 任务,返回 agent 的最终文字。

    on_event 在每个关键节点被调用 —— UI 靠它实时显示过程。
    这是同步阻塞函数(ToolLLM.call 同步);UI 层应在后台线程跑它,避免卡界面。
    """
    llm = get_llm()
    tools = agent_tools.schemas()
    messages = [{"role": "user", "content": task}]
    on_event(AgentEvent("status", "agent 启动…"))

    for turn in range(max_turns):
        resp = _call_with_retry(llm, system, messages, tools, on_event)
        if resp is None:
            return "[错误] LLM 调用反复失败（多为限流），请稍等片刻再试。"

        messages.append({"role": "assistant", "content": resp.raw_content})

        if resp.text.strip():
            on_event(AgentEvent("thought", resp.text))

        if resp.stop_reason != "tool_use":
            on_event(AgentEvent("final", resp.text))
            return resp.text

        # 执行本轮所有工具调用,回灌结果。
        results = []
        for tu in resp.tool_use_blocks:
            on_event(AgentEvent("tool_call", "", tu["name"], tu["input"]))
            try:
                output = agent_tools.dispatch(tu["name"], tu["input"])
            except Exception as e:  # noqa: BLE001
                output = f"[tool error] {e}"
            on_event(
                AgentEvent("tool_result", output, tu["name"],
                           ok=not output.startswith(("[tool error]", "[error]", "[denied]"))),
            )
            results.append(
                {"type": "tool_result", "tool_use_id": tu["id"], "content": output[:20000]},
            )
        messages.append({"role": "user", "content": results})

    on_event(AgentEvent("status", f"达到最大轮数 {max_turns},停止。"))
    return "[达到最大轮数,未得出最终结论]"
