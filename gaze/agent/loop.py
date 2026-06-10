"""agent loop —— gaze 的心脏。

就是 learn-claude-code s01/s02 那个模式:while stop_reason == 'tool_use' 反复
调 LLM、执行工具、回灌结果。区别只在:每一步都 on_event 流式吐给 UI(人在回路)。
"""
from __future__ import annotations

import json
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


# ---- 持久化序列化 + 上下文压缩 ----
_MAX_CTX_CHARS = 360000  # 约 ~120k token;超过则压缩较早的工具结果(防超限/控成本)


def _block_to_dict(b) -> dict:
    """LLM 返回的 content block(SDK 对象)→ 可 JSON 序列化的 dict(供持久化;API 也接受 dict)。"""
    t = getattr(b, "type", None)
    if t == "text":
        return {"type": "text", "text": getattr(b, "text", "")}
    if t == "tool_use":
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": dict(b.input)}
    try:
        return b.model_dump()
    except Exception:  # noqa: BLE001
        return {"type": t or "text", "text": str(b)}


def _approx_chars(messages: list) -> int:
    return sum(len(json.dumps(m, ensure_ascii=False, default=str)) for m in messages)


def _compress(messages: list) -> None:
    """超长时:把较早的 tool_result 内容截断成占位(保留配对 id 与对话文本)。"""
    cutoff = max(0, len(messages) - 6)  # 最近 6 条不动
    for m in messages[:cutoff]:
        if m.get("role") == "user" and isinstance(m.get("content"), list):
            for block in m["content"]:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    c = block.get("content", "")
                    if isinstance(c, str) and len(c) > 200:
                        block["content"] = c[:150] + " …[较早的工具结果已省略以控制上下文长度]"


def run_turn(
    system: str,
    messages: list,
    agent_tools: AgentTools,
    on_event: OnEvent,
    max_turns: int = 14,
) -> str:
    """跑 agent 到一次 end_turn(= 推进「一步」),messages 被原地累积,返回这步文本。

    导师带读靠它:每步跑到 end_turn 就停,把控制权交回给人;人回应后用同一 messages
    再调一次继续。一次性任务(triage/explain 等,见 run_agent)也复用它。
    同步阻塞(ToolLLM.call 同步);UI 应在后台线程跑,避免卡界面。
    """
    llm = get_llm()
    tools = agent_tools.schemas()

    for _ in range(max_turns):
        if _approx_chars(messages) > _MAX_CTX_CHARS:
            _compress(messages)
            on_event(AgentEvent("status", "上下文较长，已压缩较早的工具结果以控制长度"))
        resp = _call_with_retry(llm, system, messages, tools, on_event)
        if resp is None:
            return "[错误] LLM 调用反复失败（多为限流），请稍等片刻再试。"
        messages.append({"role": "assistant", "content": [_block_to_dict(b) for b in resp.raw_content]})

        if resp.stop_reason != "tool_use":
            return resp.text  # 这一步讲完,停下

        # end_turn 之前的文字当作「过程思考」显示;真正的「这步结论」是上面的 return。
        if resp.text.strip():
            on_event(AgentEvent("thought", resp.text))

        results = []
        for tu in resp.tool_use_blocks:
            on_event(AgentEvent("tool_call", "", tu["name"], tu["input"]))
            try:
                output = agent_tools.dispatch(tu["name"], tu["input"])
            except Exception as e:  # noqa: BLE001
                output = f"[tool error] {e}"
            on_event(AgentEvent(
                "tool_result", output, tu["name"],
                ok=not output.startswith(("[tool error]", "[error]", "[denied]"))))
            content = output if len(output) <= 20000 else (
                output[:20000]
                + "\n…[工具输出过长已截断;请用更精确的查询，或 read_file 的 offset 分页获取后续内容]")
            results.append(
                {"type": "tool_result", "tool_use_id": tu["id"], "content": content})
        messages.append({"role": "user", "content": results})

    return "[这一步推进过长，已暂停。可以让我继续。]"


def run_agent(
    *,
    system: str,
    task: str,
    agent_tools: AgentTools,
    on_event: OnEvent,
    max_turns: int = 16,
) -> str:
    """一次性任务(triage 等):建消息 → 跑到 end_turn → 返回最终文本。"""
    on_event(AgentEvent("status", "agent 启动…"))
    messages = [{"role": "user", "content": task}]
    text = run_turn(system, messages, agent_tools, on_event, max_turns)
    on_event(AgentEvent("final", text))
    return text
