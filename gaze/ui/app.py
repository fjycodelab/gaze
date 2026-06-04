"""gaze NiceGUI 界面。

布局:
- 加载区:仓库路径 → 加载「提交历史」(diff 树,点任意提交节点看它的 diff)或加载某个 ref 范围;也可粘贴 diff
- 左侧:当前 diff 的 hunk 列表(triage 后按风险排序)
- 右侧:选中 hunk 的 diff + 4 个理解功能 + agent 流式过程 + 结果

人在回路:每个功能由人点触发,agent 过程实时可见。
流式实现:agent loop 同步阻塞,放后台线程;线程安全 Queue 传事件回主协程渲染。
"""
from __future__ import annotations

import asyncio
import html
import queue
import threading
from typing import Callable

from nicegui import ui

from gaze.agent.events import AgentEvent
from gaze.diff import (
    get_commit_diff,
    get_commits,
    get_git_diff,
    parse_unified_diff,
)
from gaze.diff.model import Commit, DiffSet, Hunk
from gaze.llm import llm_stats
from gaze.tools import demo, explain, negative_space, probe, triage

_RISK_COLOR = {"high": "#e5484d", "medium": "#f5a524", "low": "#30a46c"}
_RISK_LABEL = {"high": "高", "medium": "中", "low": "低"}

# 四个理解功能的说明(UI 上让用户一眼看懂区别)
_FEATURES = [
    ("📖 Explain 讲解", "讲清这段在做什么，并自动下钻到它调用的函数"),
    ("🎬 Demo 演示", "喂几组正常输入真跑给你看输出，你心里对照预期"),
    ("🧪 Probe 探针", "用边界/异常输入去试，看它哪里会崩或出错（找 bug）"),
    ("🕳 Negative-space 负空间", "不跑代码，找它「该有却没写」的防御：错误处理/边界/并发/回滚"),
]


class AppState:
    def __init__(self) -> None:
        self.diffset: DiffSet | None = None
        self.items: dict[str, object] = {}  # hunk_id -> TriageItem
        self.selected: str | None = None
        self.commits: list[Commit] = []
        self.current_commit: str | None = None


# ------------------------------------------------------------------ 流式
async def _stream_agent(
    timeline: ui.column,
    result_box: ui.column,
    mode_callable: Callable[[Callable[[AgentEvent], None]], object],
) -> object:
    q: "queue.Queue[AgentEvent]" = queue.Queue()
    done = {"finished": False, "result": None, "error": None}

    def on_event(ev: AgentEvent) -> None:
        q.put(ev)

    def work() -> None:
        try:
            done["result"] = mode_callable(on_event)
        except Exception as e:  # noqa: BLE001  原型:异常带回主协程显示,不让线程静默死
            done["error"] = e
        finally:
            done["finished"] = True

    timeline.clear()
    result_box.clear()
    threading.Thread(target=work, daemon=True).start()

    while not done["finished"] or not q.empty():
        while not q.empty():
            _render_event(timeline, q.get_nowait())
        await asyncio.sleep(0.08)
    while not q.empty():
        _render_event(timeline, q.get_nowait())

    if done["error"] is not None:
        with result_box:
            ui.label(f"⚠️ 出错: {done['error']}").style("color:#e5484d")
        return None
    return done["result"]


def _render_event(timeline: ui.column, ev: AgentEvent) -> None:
    with timeline:
        if ev.kind == "status":
            ui.label(f"· {ev.text}").style("color:#888;font-size:0.8rem")
        elif ev.kind == "thought":
            with ui.card().style("background:#f8f9fb;width:100%;padding:8px"):
                ui.markdown(ev.text)
        elif ev.kind == "tool_call":
            ui.label(f"🔧 {ev.tool_name}  {ev.short_input()}").style(
                "color:#3b6cf0;font-family:monospace;font-size:0.82rem"
            )
        elif ev.kind == "tool_result":
            color = "#30a46c" if ev.ok else "#e5484d"
            preview = ev.text.strip().splitlines()[0] if ev.text.strip() else "(空)"
            with ui.expansion(f"↳ 结果: {preview[:80]}").style(
                f"width:100%;color:{color};font-size:0.8rem"
            ):
                ui.code(ev.text[:6000]).style("white-space:pre-wrap;font-size:0.78rem")
        elif ev.kind == "error":
            ui.label(f"⚠️ {ev.text}").style("color:#e5484d")


# ------------------------------------------------------------------ diff 渲染
def _diff_html(hunk: Hunk) -> str:
    rows = [f'<div style="color:#888;padding:2px 6px">{html.escape(hunk.header_line())}</div>']
    for ln in hunk.lines:
        if ln.kind == "add":
            bg, mark = "#e6ffec", "+"
        elif ln.kind == "del":
            bg, mark = "#ffebe9", "-"
        else:
            bg, mark = "transparent", " "
        rows.append(
            f'<div style="background:{bg};padding:0 6px;white-space:pre">'
            f"{mark}{html.escape(ln.text)}</div>"
        )
    return (
        '<div style="font-family:JetBrains Mono,Consolas,monospace;font-size:0.8rem;'
        'border:1px solid #e1e4e8;border-radius:6px;overflow:auto;max-height:340px">'
        + "".join(rows)
        + "</div>"
    )


# ------------------------------------------------------------------ 页面
@ui.page("/")
def index() -> None:
    state = AppState()

    with ui.header().style("background:#1f2933;align-items:center"):
        ui.label("gaze").style("font-size:1.4rem;font-weight:700;color:#fff")
        ui.label("看进去 · AI 代码 review 助手").style("color:#9aa5b1;margin-left:8px")
        ui.space()
        stats_label = ui.label("LLM: 0 calls").style("color:#9aa5b1;font-size:0.8rem")

    ui.timer(
        2.0,
        lambda: stats_label.set_text(
            "LLM: {calls} calls · in {tok_in} / out {tok_out} tok".format(**llm_stats())
        ),
    )

    # ---- 加载区 ----
    with ui.card().style("width:100%"):
        ui.label("1) 加载 diff").style("font-weight:600")
        with ui.row().style("width:100%;align-items:center"):
            repo_in = ui.input("仓库路径").style("width:360px")
            ref_in = ui.input("ref（留空=工作区 vs HEAD；或 main..HEAD）").style("width:280px")
            commits_btn = ui.button("📜 加载提交历史")
            load_btn = ui.button("加载当前 diff")
        with ui.expansion("或直接粘贴 unified diff").style("width:100%"):
            paste_area = ui.textarea("粘贴 diff 文本").style("width:100%;font-family:monospace")
            paste_btn = ui.button("解析粘贴的 diff")

    # ---- 提交历史（diff 树）----
    commits_card = ui.card().style("width:100%")
    commits_card.visible = False
    with commits_card:
        ui.label("提交历史（点一个节点看它的 diff）").style("font-weight:600")
        commits_container = ui.column().style(
            "width:100%;gap:2px;max-height:220px;overflow:auto"
        )

    # ---- 主体:左 hunk 列表 / 右 详情 ----
    with ui.splitter(value=38).style("width:100%;min-height:62vh") as splitter:
        with splitter.before:
            with ui.column().style("padding:8px;width:100%"):
                with ui.row().style("align-items:center;width:100%"):
                    ui.label("2) Hunk 列表").style("font-weight:600")
                    ui.space()
                    triage_btn = ui.button("⚖ Triage 分诊", color="primary")
                source_label = ui.label("").style("color:#666;font-size:0.78rem")
                hunk_list_container = ui.column().style("width:100%;gap:4px")
        with splitter.after:
            detail_container = ui.column().style("padding:8px;width:100%")

    # ============ 渲染:提交历史 ============
    def render_commits() -> None:
        commits_card.visible = bool(state.commits)
        commits_container.clear()
        with commits_container:
            for c in state.commits:
                sel = state.current_commit == c.hash
                row = ui.card().style(
                    "width:100%;padding:4px 8px;cursor:pointer;"
                    + ("background:#eef4ff;border-left:3px solid #3b6cf0;" if sel else "")
                )
                with row:
                    with ui.row().style("align-items:center;gap:8px;width:100%"):
                        ui.label(c.short).style(
                            "font-family:monospace;color:#3b6cf0;font-size:0.78rem"
                        )
                        ui.label(c.subject).style("font-size:0.82rem").style("flex:1")
                        ui.space()
                        ui.label(f"{c.author} · {c.date}").style(
                            "color:#999;font-size:0.72rem"
                        )
                row.on("click", lambda _=None, h=c.hash: load_commit(h))

    # ============ 渲染:hunk 列表 ============
    def render_hunk_list() -> None:
        hunk_list_container.clear()
        ds = state.diffset
        source_label.set_text(f"当前: {ds.source_desc}" if ds else "")
        with hunk_list_container:
            if ds is None or ds.is_empty():
                ui.label("← 先加载 diff（或选一个提交节点）").style("color:#888")
                return
            ui.label(
                f"{len(ds.files)} 文件 · {len(ds.all_hunks())} hunks · "
                f"+{ds.total_added} / -{ds.total_removed}"
            ).style("color:#666;font-size:0.8rem")
            hunks = ds.all_hunks()
            if state.items:
                hunks = sorted(
                    hunks,
                    key=lambda h: state.items[h.id].sort_key() if h.id in state.items else 3,
                )
            for h in hunks:
                _render_hunk_row(h)

    def _render_hunk_row(h: Hunk) -> None:
        item = state.items.get(h.id)
        risk = item.risk if item else None
        color = _RISK_COLOR.get(risk, "#c1c8cd") if risk else "#c1c8cd"
        selected = state.selected == h.id
        card = ui.card().style(
            f"width:100%;padding:6px 8px;cursor:pointer;border-left:4px solid {color};"
            + ("background:#eef4ff;" if selected else "")
            + ("opacity:0.55;" if (item and item.mechanical) else "")
        )
        with card:
            with ui.row().style("align-items:center;gap:6px;width:100%"):
                if risk:
                    ui.label(_RISK_LABEL[risk]).style(
                        f"background:{color};color:#fff;border-radius:4px;"
                        "padding:0 6px;font-size:0.72rem"
                    )
                    ui.label(item.category).style("color:#666;font-size:0.72rem")
                ui.space()
                ui.label(f"+{h.added}/-{h.removed}").style("color:#999;font-size:0.72rem")
            ui.label(f"{h.file_path}").style("font-size:0.82rem;font-weight:600")
            if h.section:
                ui.label(h.section).style("color:#888;font-size:0.74rem;font-family:monospace")
            if item and item.reason:
                ui.label(item.reason).style("color:#555;font-size:0.76rem")
        card.on("click", lambda _=None, hid=h.id: select_hunk(hid))

    def select_hunk(hid: str) -> None:
        state.selected = hid
        render_hunk_list()
        render_detail()

    # ============ 渲染:详情面板 ============
    def render_detail() -> None:
        detail_container.clear()
        with detail_container:
            if state.diffset is None or state.selected is None:
                ui.label("← 选一个 hunk 开始 review").style("color:#888")
                return
            h = state.diffset.get_hunk(state.selected)
            if h is None:
                ui.label("hunk 不存在").style("color:#e5484d")
                return

            ui.label(f"{h.file_path}").style("font-weight:700;font-size:1rem")
            if h.section:
                ui.label(h.section).style("color:#888;font-family:monospace;font-size:0.8rem")
            ui.html(_diff_html(h))

            with ui.card().style("width:100%;background:#fafbfc"):
                ui.label("3) 选一种方式理解它（人在回路：每步都看得见）").style(
                    "font-weight:600;font-size:0.9rem"
                )
                btns: list[ui.button] = []
                for label, desc in _FEATURES:
                    with ui.row().style("align-items:center;gap:10px;width:100%"):
                        b = ui.button(label).style("width:210px")
                        ui.label(desc).style("color:#666;font-size:0.78rem")
                        btns.append(b)
            btn_explain, btn_demo, btn_probe, btn_neg = btns

            ui.label("agent 过程").style("color:#666;font-size:0.8rem;margin-top:6px")
            timeline = ui.column().style(
                "width:100%;gap:3px;max-height:340px;overflow:auto;"
                "border:1px solid #eee;border-radius:6px;padding:6px"
            )
            ui.label("结果").style("color:#666;font-size:0.8rem;margin-top:6px")
            result_box = ui.column().style("width:100%")

            hid = state.selected

            def make_handler(mode_fn, btn):
                async def handler() -> None:
                    _busy(btn, True)
                    res = await _stream_agent(
                        timeline, result_box, lambda oe: mode_fn(state.diffset, hid, oe)
                    )
                    _show_result(result_box, res)
                    _busy(btn, False)
                return handler

            btn_explain.on("click", make_handler(explain, btn_explain))
            btn_demo.on("click", make_handler(demo, btn_demo))
            btn_probe.on("click", make_handler(probe, btn_probe))
            btn_neg.on("click", make_handler(negative_space, btn_neg))

    # ============ 加载动作 ============
    async def do_load_commits() -> None:
        repo = (repo_in.value or "").strip()
        if not repo:
            ui.notify("请填仓库路径", type="warning")
            return
        commits_btn.props("loading")
        try:
            commits = await asyncio.to_thread(get_commits, repo, 80, ref_in.value or "")
        except Exception as e:  # noqa: BLE001
            ui.notify(f"读取提交历史失败: {e}", type="negative", timeout=8000)
            commits_btn.props(remove="loading")
            return
        state.commits = commits
        render_commits()
        commits_btn.props(remove="loading")
        ui.notify(f"{len(commits)} 个提交，点一个看它的 diff", type="positive")

    def load_commit(h: str) -> None:
        repo = (repo_in.value or "").strip()
        try:
            text, desc = get_commit_diff(repo, h)
        except Exception as e:  # noqa: BLE001
            ui.notify(f"加载提交 diff 失败: {e}", type="negative", timeout=8000)
            return
        ds = parse_unified_diff(text, repo_path=repo, source_desc=desc)
        state.current_commit = h
        _set_diffset(ds)
        render_commits()
        ui.notify(f"已加载 {desc}：{len(ds.all_hunks())} 个 hunk", type="positive")

    async def do_load() -> None:
        repo = (repo_in.value or "").strip()
        if not repo:
            ui.notify("请填仓库路径", type="warning")
            return
        load_btn.props("loading")
        try:
            text, desc = await asyncio.to_thread(get_git_diff, repo, ref_in.value or "")
            ds = parse_unified_diff(text, repo_path=repo, source_desc=desc)
        except Exception as e:  # noqa: BLE001
            ui.notify(f"加载失败: {e}", type="negative", timeout=8000)
            load_btn.props(remove="loading")
            return
        state.current_commit = None
        _set_diffset(ds)
        load_btn.props(remove="loading")
        if ds.is_empty():
            ui.notify("没有改动（工作区可能干净，试试 ref 如 HEAD~1..HEAD）", type="info")
        else:
            ui.notify(f"加载 {len(ds.all_hunks())} 个 hunk", type="positive")

    def do_paste() -> None:
        text = paste_area.value or ""
        if not text.strip():
            ui.notify("粘贴框是空的", type="warning")
            return
        ds = parse_unified_diff(text, repo_path="", source_desc="pasted diff")
        state.current_commit = None
        _set_diffset(ds)
        ui.notify(f"解析出 {len(ds.all_hunks())} 个 hunk", type="positive")

    def _set_diffset(ds: DiffSet) -> None:
        state.diffset = ds
        state.items = {}
        state.selected = None
        render_hunk_list()
        render_detail()

    async def do_triage() -> None:
        if state.diffset is None or state.diffset.is_empty():
            ui.notify("先加载 diff", type="warning")
            return
        triage_btn.props("loading")
        detail_container.clear()
        with detail_container:
            ui.label("⚖ 正在分诊所有 hunk…").style("font-weight:600")
            tl = ui.column().style(
                "width:100%;gap:3px;max-height:420px;overflow:auto;"
                "border:1px solid #eee;border-radius:6px;padding:6px"
            )
            rb = ui.column()
        items = await _stream_agent(tl, rb, lambda oe: triage(state.diffset, oe))
        if items:
            state.items = {it.hunk_id: it for it in items}
            ui.notify("分诊完成，已按风险排序", type="positive")
        render_hunk_list()
        render_detail()
        triage_btn.props(remove="loading")

    commits_btn.on("click", do_load_commits)
    load_btn.on("click", do_load)
    paste_btn.on("click", do_paste)
    triage_btn.on("click", do_triage)

    render_hunk_list()
    render_detail()


def _busy(btn: ui.button, on: bool) -> None:
    btn.props("loading") if on else btn.props(remove="loading")


def _show_result(result_box: ui.column, res: object) -> None:
    if not res:
        return
    with result_box:
        ui.markdown(str(res))


def main() -> None:
    ui.run(title="gaze", port=8080, reload=False, show=True, favicon="🔍")


if __name__ in {"__main__", "__mp_main__"}:
    main()
