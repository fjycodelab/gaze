"""5 个 review 模式的调度。

复用同一套 run_agent + AgentTools,差别只在 system prompt 和任务拼装。
triage 额外解析 agent 输出的 JSON → TriageItem;其余直接返回 agent 的 markdown。
"""
from __future__ import annotations

import json
import pathlib
import re

from gaze import store
from gaze.agent import AgentTools, GuidedSession, run_agent
from gaze.diff.model import DiffSet, TriageItem
from gaze.structure import find_def_structured, project_tree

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
    return GuidedSession(
        _load("mentor_read"), opening, AgentTools(diffset.repo_path),
        repo=diffset.repo_path, phase="read", target=hunk_id,
        fingerprint=store.fingerprint(diffset.repo_path, h.file_path),
    )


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
    return GuidedSession(
        _load("critique"), opening, AgentTools(diffset.repo_path),
        repo=diffset.repo_path, phase="critique", target=hunk_id,
        fingerprint=store.fingerprint(diffset.repo_path, h.file_path),
    )


def start_flow_session(diffset: DiffSet, hunk_id: str) -> "GuidedSession | None":
    """流程地图:一次性讲清这一层的执行流程(函数名可点击递归下钻)。"""
    h = diffset.get_hunk(hunk_id)
    if h is None:
        return None
    opening = (
        f"仓库: {diffset.repo_path}\n"
        f"目标代码(file: {h.file_path}, 上下文: {h.section or '无'}):\n\n{h.to_text()}\n\n"
        "请讲解这段代码的实现流程(流程地图格式):先核实代码,再按执行顺序给出"
        "「调用什么 → 得到什么」的编号流程,函数名都用反引号。"
    )
    return GuidedSession(
        _load("flow"), opening, AgentTools(diffset.repo_path),
        repo=diffset.repo_path, phase="flow", target=hunk_id,
        fingerprint=store.fingerprint(diffset.repo_path, h.file_path),
    )


def start_flow_symbol_session(repo_path: str, symbol: str) -> "GuidedSession | None":
    """符号级流程地图(递归下钻的一层):以某个函数/类/变量为根,讲它内部这一层。

    每个符号独立 session(独立持久化 key `sym:{name}`),前端用层级栈+面包屑组织 ——
    这样对同一段代码追问多个函数互不干扰。
    """
    if not repo_path or not symbol:
        return None
    d = find_def_structured(repo_path, symbol)
    if d is None:
        return None
    opening = (
        f"仓库: {repo_path}\n"
        f"目标符号 `{symbol}`(定义于 {d['file']}:{d['line']}):\n\n{d['code']}\n\n"
        f"请用流程地图格式讲解 `{symbol}` 这一层:若是函数/类,讲它内部先调用什么→得到什么;"
        "若是变量/常量,讲它存什么、谁写入、谁读取(用 grep 核实)。必要时 read_file 补上下文。"
    )
    return GuidedSession(
        _load("flow"), opening, AgentTools(repo_path),
        repo=repo_path, phase="flow", target="sym:" + symbol,
        fingerprint=store.fingerprint(repo_path, d["file"]),
    )


def start_overview_session(repo_path: str) -> "GuidedSession | None":
    """项目级「从哪开始读」导读:不针对特定文件,规划整个项目的阅读路线。"""
    if not repo_path:
        return None
    tree = project_tree(repo_path)
    tree_block = f"\n项目文件树:\n{tree}\n" if tree else "\n(拿不到项目树。)\n"
    opening = (
        f"仓库: {repo_path}\n{tree_block}\n"
        "学习者刚接触这个项目。请先用 read_file 核实入口/核心文件,然后**一次性**输出【功能清单】:"
        "第一行一句话说项目整体是干嘛的;接着按重要性编号列出最多 7 个功能,每行格式"
        "「N. **功能名** — 入口 `文件路径` 的 `入口函数` — 一句话它做什么」(入口必须用反引号,学习者会点击);"
        "末尾提示:想读哪个功能,点它的入口或直接说功能名。之后我说「读 X 功能」,你再用流程地图格式讲那条执行线。"
    )
    return GuidedSession(
        _load("mentor_overview"), opening, AgentTools(repo_path),
        repo=repo_path, phase="overview", target="",
        fingerprint=store.fingerprint(repo_path),
    )
