"""5 个 review 模式的调度。

复用同一套 run_agent + AgentTools,差别只在 system prompt 和任务拼装。
triage 额外解析 agent 输出的 JSON → TriageItem;其余直接返回 agent 的 markdown。
"""
from __future__ import annotations

import json
import pathlib
import re

from gaze.agent import AgentTools, GuidedSession, run_agent
from gaze.agent.events import AgentEvent
from gaze.diff.model import DiffSet, TriageItem
from gaze.structure import project_tree

_PROMPTS = pathlib.Path(__file__).resolve().parents[2] / "prompts"


def _load(name: str) -> str:
    return (_PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def _hunk_block(h) -> str:
    return f"hunk_id: {h.id}\nfile: {h.file_path}  ({h.section or 'no section'})\n{h.to_text()}"


# ---------------------------------------------------------------- triage
def triage(diffset: DiffSet, on_event, max_turns: int = 24) -> list[TriageItem]:
    """给所有 hunk 分诊评级。返回 TriageItem 列表(已按风险排序)。"""
    hunks = diffset.all_hunks()
    if not hunks:
        return []
    listing = "\n\n".join(_hunk_block(h) for h in hunks)
    task = (
        f"仓库: {diffset.repo_path}\n来源: {diffset.source_desc}\n"
        f"共 {len(hunks)} 个 hunk 需要分诊:\n\n{listing}\n\n"
        "请评级并在最后输出 JSON 数组。"
    )
    final = run_agent(
        system=_load("triage"), task=task,
        agent_tools=AgentTools(diffset.repo_path), on_event=on_event, max_turns=max_turns,
    )
    valid = {h.id for h in hunks}
    items = _parse_triage_json(final, valid)
    # agent 漏掉的 hunk 兜底成 medium/unknown,保证每个 hunk 都有评级。
    seen = {it.hunk_id for it in items}
    for h in hunks:
        if h.id not in seen:
            items.append(TriageItem(h.id, "medium", "unknown", "(分诊未覆盖,默认中风险)", False))
    items.sort(key=lambda it: it.sort_key())
    return items


def _parse_triage_json(text: str, valid_ids: set[str]) -> list[TriageItem]:
    """从 agent 最终文本里抽 JSON 数组,容错解析成 TriageItem。"""
    raw = _extract_json_array(text)
    if raw is None:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    items: list[TriageItem] = []
    for d in data if isinstance(data, list) else []:
        if not isinstance(d, dict):
            continue
        hid = d.get("hunk_id", "")
        if hid not in valid_ids:
            continue
        risk = d.get("risk", "medium")
        if risk not in ("high", "medium", "low"):
            risk = "medium"
        items.append(
            TriageItem(
                hunk_id=hid,
                risk=risk,
                category=str(d.get("category", "unknown")),
                reason=str(d.get("reason", "")),
                mechanical=bool(d.get("mechanical", False)),
            )
        )
    return items


def _extract_json_array(text: str) -> str | None:
    """优先取 ```json 块;否则取第一个 '[' 到与之配对的 ']'。"""
    m = re.search(r"```json\s*(.+?)```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return None


# --------------------------------------------------- explain / probe / etc.
def _single_hunk_task(diffset: DiffSet, hunk_id: str, extra: str = "") -> tuple[str, AgentTools] | None:
    h = diffset.get_hunk(hunk_id)
    if h is None:
        return None
    task = (
        f"仓库: {diffset.repo_path}\n"
        f"选中的 hunk(file: {h.file_path}, 上下文: {h.section or '无'}):\n\n{h.to_text()}\n"
    )
    if extra:
        task += f"\n{extra}\n"
    return task, AgentTools(diffset.repo_path)


def explain(diffset: DiffSet, hunk_id: str, on_event, focus: str = "", max_turns: int = 16) -> str:
    built = _single_hunk_task(
        diffset, hunk_id,
        extra=(f"用户特别想深入理解:{focus}" if focus else ""),
    )
    if built is None:
        return f"[找不到 hunk: {hunk_id}]"
    task, tools = built
    return run_agent(system=_load("explain"), task=task, agent_tools=tools,
                     on_event=on_event, max_turns=max_turns)


def probe(diffset: DiffSet, hunk_id: str, on_event, max_turns: int = 18) -> str:
    built = _single_hunk_task(diffset, hunk_id)
    if built is None:
        return f"[找不到 hunk: {hunk_id}]"
    task, tools = built
    return run_agent(system=_load("probe"), task=task, agent_tools=tools,
                     on_event=on_event, max_turns=max_turns)


def demo(diffset: DiffSet, hunk_id: str, on_event, max_turns: int = 18) -> str:
    """输入输出演示:喂几组代表性输入真跑,展示输出,用户心里对照预期(替代旧 predict)。"""
    built = _single_hunk_task(diffset, hunk_id)
    if built is None:
        return f"[找不到 hunk: {hunk_id}]"
    task, tools = built
    return run_agent(system=_load("demo"), task=task, agent_tools=tools,
                     on_event=on_event, max_turns=max_turns)


def negative_space(diffset: DiffSet, hunk_id: str, on_event, max_turns: int = 16) -> str:
    built = _single_hunk_task(diffset, hunk_id)
    if built is None:
        return f"[找不到 hunk: {hunk_id}]"
    task, tools = built
    return run_agent(system=_load("negative_space"), task=task, agent_tools=tools,
                     on_event=on_event, max_turns=max_turns)


# --------------------------------------------------- 导师带读 session 工厂
def start_read_session(diffset: DiffSet, hunk_id: str) -> "GuidedSession | None":
    """第一幕·带读理解:返回可多轮推进的 session(每次 step 推进一步)。"""
    h = diffset.get_hunk(hunk_id)
    if h is None:
        return None
    opening = (
        f"仓库: {diffset.repo_path}\n"
        f"要带读的 hunk(file: {h.file_path}, 上下文: {h.section or '无'}):\n\n{h.to_text()}\n\n"
        "请开始带读:先用一两句给整体鸟瞰,再抛出第一个关注点。记住每次只讲一步,然后停下等我。"
    )
    return GuidedSession(_load("mentor_read"), opening, AgentTools(diffset.repo_path))


def start_critique_session(diffset: DiffSet, hunk_id: str) -> "GuidedSession | None":
    """第二幕·弊端审视:返回可多轮推进的 session。"""
    h = diffset.get_hunk(hunk_id)
    if h is None:
        return None
    opening = (
        f"仓库: {diffset.repo_path}\n"
        f"这个 hunk(file: {h.file_path}, 上下文: {h.section or '无'}):\n\n{h.to_text()}\n\n"
        "我已经理解了它的功能。现在请带我逐步看它值得警惕的地方,每次只讲一个问题,先讲最危险的那个。"
    )
    return GuidedSession(_load("critique"), opening, AgentTools(diffset.repo_path))


def start_global_session(diffset: DiffSet, hunk_id: str) -> "GuidedSession | None":
    """全局机理导读:像导游展开地图——先讲整个项目全貌,再不断缩小到本次改动的位置。"""
    h = diffset.get_hunk(hunk_id)
    if h is None:
        return None
    tree = project_tree(diffset.repo_path) if diffset.repo_path else ""
    tree_block = (
        f"\n项目文件树(地图·概览):\n{tree}\n" if tree
        else "\n(此 diff 无关联仓库,拿不到项目树;请基于改动本身做尽量宏观的说明。)\n"
    )
    opening = (
        f"仓库: {diffset.repo_path}\n"
        f"{tree_block}\n"
        f"本次改动涉及文件: {h.file_path}\n"
        f"改动的那一段(供你定位):\n\n{h.to_text()}\n\n"
        "请做【全局机理导读】:像导游介绍景点——先用上面的项目文件树把整个项目这张'地图'"
        "讲清楚(整体是做什么的、分成哪几大块、入口在哪、大致架构),再带我一步步'走近',"
        f"缩小到本次改动的文件 `{h.file_path}` 在地图上的位置(属于哪块、起什么作用),"
        "最后落到这次具体改动。每次只讲一步,从大到小、不断缩小。"
    )
    return GuidedSession(_load("mentor_global"), opening, AgentTools(diffset.repo_path))
