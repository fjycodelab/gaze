"""gaze NiceGUI 界面 —— 导师带读版。

布局:
- 加载区:仓库 → 提交历史(diff 树,点节点看 diff)或 ref 范围;也可粘贴
- 左:当前 diff 的 hunk 列表(triage 后按风险排序)
- 右:选中 hunk → 导师带读对话区(两幕:带读理解 → 弊端审视),一步一停、可互动

人在回路:导师每次只讲一步就停,等你回应;它查阅/跑代码的过程实时可见。
流式:agent 同步阻塞放后台线程,线程安全 Queue 把事件传回主协程渲染。
"""
from __future__ import annotations

import asyncio
import html
import queue
import threading
from typing import Callable

from nicegui import ui

from gaze.agent.events import AgentEvent
from gaze.diff import get_commit_diff, get_commits, get_git_diff, parse_unified_diff
from gaze.diff.model import Commit, DiffSet, Hunk
from gaze.llm import llm_stats
from gaze.render import get_highlighter
from gaze.tools import start_critique_session, start_read_session, triage

_RISK_COLOR = {"high": "#e5484d", "medium": "#f5a524", "low": "#30a46c"}
_RISK_LABEL = {"high": "高", "medium": "中", "low": "低"}


class AppState:
    def __init__(self) -> None:
        self.diffset: DiffSet | None = None
        self.items: dict[str, object] = {}
        self.selected: str | None = None
        self.commits: list[Commit] = []
        self.current_commit: str | None = None
        # hunk_id -> {"read":sess,"critique":sess,"phase":str,"steps":[(role,text)]}
        self.sessions: dict[str, dict] = {}
        self.ui: dict = {}  # 当前 detail 的容器引用


# ------------------------------------------------------------------ 流式
async def _stream_step(process: ui.column, mode_callable: Callable) -> object:
    """后台跑 agent 一步,事件流式渲染到 process,返回结果。"""
    q: "queue.Queue[AgentEvent]" = queue.Queue()
    done = {"finished": False, "result": None, "error": None}

    def on_event(ev: AgentEvent) -> None:
        q.put(ev)

    def work() -> None:
        try:
            done["result"] = mode_callable(on_event)
        except Exception as e:  # noqa: BLE001
            done["error"] = e
        finally:
            done["finished"] = True

    process.clear()
    threading.Thread(target=work, daemon=True).start()
    while not done["finished"] or not q.empty():
        while not q.empty():
            _render_event(process, q.get_nowait())
        await asyncio.sleep(0.08)
    while not q.empty():
        _render_event(process, q.get_nowait())

    if done["error"] is not None:
        with process:
            ui.label(f"⚠️ 出错: {done['error']}").style("color:#e5484d")
        return None
    return done["result"]


def _render_event(process: ui.column, ev: AgentEvent) -> None:
    with process:
        if ev.kind == "status":
            ui.label(f"· {ev.text}").style("color:#888;font-size:0.78rem")
        elif ev.kind == "thought":
            ui.label(f"💭 {ev.text}").style("color:#777;font-size:0.78rem")
        elif ev.kind == "tool_call":
            ui.label(f"🔧 {ev.tool_name}  {ev.short_input()}").style(
                "color:#3b6cf0;font-family:monospace;font-size:0.78rem"
            )
        elif ev.kind == "tool_result":
            color = "#30a46c" if ev.ok else "#e5484d"
            preview = ev.text.strip().splitlines()[0] if ev.text.strip() else "(空)"
            open_default = ev.tool_name == "run_python"  # 跑代码的结果默认展开,免得"显示不全"
            with ui.expansion(f"↳ {ev.tool_name}：{preview[:60]}", value=open_default).style(
                f"width:100%;color:{color};font-size:0.78rem"
            ):
                ui.code(ev.text[:15000]).style(
                    "white-space:pre-wrap;font-size:0.78rem;max-height:360px;"
                    "overflow:auto;width:100%"
                )
        elif ev.kind == "error":
            ui.label(f"⚠️ {ev.text}").style("color:#e5484d")


# ------------------------------------------------------------------ 气泡 / diff
def _bubble(container: ui.column, role: str, text: str) -> None:
    with container:
        if role == "you":
            with ui.row().style("width:100%;justify-content:flex-end"):
                with ui.card().style(
                    "background:#3b6cf0;color:#fff;padding:6px 12px;"
                    "border-radius:12px;max-width:82%"
                ):
                    ui.label(text)
        elif role == "divider":
            ui.label(text).style(
                "width:100%;text-align:center;color:#999;font-size:0.8rem;margin:4px 0"
            )
        else:  # mentor
            with ui.row().style("width:100%;justify-content:flex-start"):
                with ui.card().style(
                    "background:#fff;border:1px solid #e1e4e8;padding:8px 14px;"
                    "border-radius:12px;max-width:92%"
                ):
                    ui.markdown(text)


def _diff_html(hunk: Hunk) -> str:
    """VSCode 暗色风:Pygments 语法高亮 + 行号 + +/- 色条标识。"""
    hl = get_highlighter()
    rows = [
        '<div style="color:#6a9955;padding:3px 10px;background:#252526">'
        f"{html.escape(hunk.header_line())}</div>"
    ]
    for ln in hunk.lines:
        code = hl.highlight_line(ln.text, hunk.file_path)
        if ln.kind == "add":
            bar, bg, mark, mcol, lno = "#487e3a", "rgba(80,170,80,0.16)", "+", "#4ec96a", ln.new_lineno
        elif ln.kind == "del":
            bar, bg, mark, mcol, lno = "#8b3a3a", "rgba(200,70,70,0.15)", "-", "#f06a6a", ln.old_lineno
        else:
            bar, bg, mark, mcol, lno = "transparent", "transparent", " ", "#666", ln.new_lineno
        rows.append(
            f'<div class="gaze-hl" style="display:flex;background:{bg};'
            f'border-left:3px solid {bar};white-space:pre">'
            f'<span style="color:#555;min-width:3em;text-align:right;'
            f'padding:0 8px;user-select:none">{lno or ""}</span>'
            f'<span style="color:{mcol};min-width:1em;user-select:none">{mark}</span>'
            f'<span style="padding-left:6px">{code}</span></div>'
        )
    return (
        '<div class="gaze-hl" style="font-family:JetBrains Mono,Consolas,monospace;'
        "font-size:0.82rem;line-height:1.55;background:#1e1e1e;color:#d4d4d4;"
        'border-radius:8px;overflow:auto;max-height:340px;padding:6px 0">'
        + "".join(rows)
        + "</div>"
    )


# ------------------------------------------------------------------ 页面
@ui.page("/")
def index() -> None:
    state = AppState()
    ui.add_head_html(f"<style>{get_highlighter().css()}</style>")

    with ui.header().style("background:#1f2933;align-items:center"):
        ui.label("gaze").style("font-size:1.4rem;font-weight:700;color:#fff")
        ui.label("看进去 · 陪你一步步读懂每一处改动").style("color:#9aa5b1;margin-left:8px")
        ui.space()
        stats_label = ui.label("LLM: 0 calls").style("color:#9aa5b1;font-size:0.8rem")

    ui.timer(2.0, lambda: stats_label.set_text(
        "LLM: {calls} calls · in {tok_in} / out {tok_out} tok".format(**llm_stats())))

    # ---- 加载区 ----
    with ui.card().style("width:100%"):
        ui.label("1) 加载 diff").style("font-weight:600")
        with ui.row().style("width:100%;align-items:center"):
            repo_in = ui.input("仓库路径").style("width:340px")
            ref_in = ui.input("ref（留空=工作区 vs HEAD；或 main..HEAD）").style("width:270px")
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
        commits_container = ui.column().style("width:100%;gap:2px;max-height:200px;overflow:auto")

    # ---- 主体 ----
    with ui.splitter(value=36).style("width:100%;min-height:62vh") as splitter:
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

    # ============ 提交历史 ============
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
                            "font-family:monospace;color:#3b6cf0;font-size:0.78rem")
                        ui.label(c.subject).style("font-size:0.82rem;flex:1")
                        ui.space()
                        ui.label(f"{c.author} · {c.date}").style("color:#999;font-size:0.72rem")
                row.on("click", lambda _=None, h=c.hash: load_commit(h))

    # ============ hunk 列表 ============
    def render_hunk_list() -> None:
        hunk_list_container.clear()
        ds = state.diffset
        source_label.set_text(f"当前: {ds.source_desc}" if ds else "")
        with hunk_list_container:
            if ds is None or ds.is_empty():
                ui.label("← 先加载 diff（或选一个提交节点）").style("color:#888")
                return
            ui.label(f"{len(ds.files)} 文件 · {len(ds.all_hunks())} hunks · "
                     f"+{ds.total_added} / -{ds.total_removed}").style(
                "color:#666;font-size:0.8rem")
            hunks = ds.all_hunks()
            if state.items:
                hunks = sorted(hunks, key=lambda h: (
                    state.items[h.id].sort_key() if h.id in state.items else 3))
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
            + ("opacity:0.55;" if (item and item.mechanical) else ""))
        with card:
            with ui.row().style("align-items:center;gap:6px;width:100%"):
                if risk:
                    ui.label(_RISK_LABEL[risk]).style(
                        f"background:{color};color:#fff;border-radius:4px;"
                        "padding:0 6px;font-size:0.72rem")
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

    # ============ 详情:导师带读 ============
    def render_detail() -> None:
        detail_container.clear()
        with detail_container:
            if state.diffset is None or state.selected is None:
                ui.label("← 选一个 hunk，开始代码领读").style("color:#888")
                return
            h = state.diffset.get_hunk(state.selected)
            if h is None:
                ui.label("hunk 不存在").style("color:#e5484d")
                return
            hid = state.selected

            with ui.expansion(f"{h.file_path}　{h.section}", value=True).style("width:100%"):
                ui.html(_diff_html(h))

            st = state.sessions.setdefault(
                hid, {"read": None, "critique": None, "phase": "idle", "steps": []})

            if st["phase"] == "idle":
                ui.label("准备好了就让领读员带你一步步读懂这段改动 —— 它每次只讲一步，"
                         "你可以随时说「没懂」或追问。").style("color:#555;font-size:0.86rem")
                ui.button("📖 开始代码领读",
                          on_click=lambda: start_reading(hid)).props("color=primary")
                return

            phase_txt = "第一幕 · 带读理解" if st["phase"] == "reading" else "第二幕 · 弊端审视"
            ui.label(phase_txt).style("font-weight:600;color:#3b6cf0")

            transcript = ui.column().style(
                "width:100%;gap:6px;max-height:44vh;overflow:auto;"
                "background:#f7f8fa;border-radius:8px;padding:8px")
            for role, text in st["steps"]:
                _bubble(transcript, role, text)

            with ui.expansion("领读过程（它读了什么 / 跑了什么）", value=True).style("width:100%"):
                process = ui.column().style("width:100%;gap:2px")

            controls = ui.column().style("width:100%")
            state.ui = {"transcript": transcript, "process": process, "controls": controls}
            _render_controls(hid)

    def _render_controls(hid: str) -> None:
        controls = state.ui["controls"]
        controls.clear()
        st = state.sessions[hid]
        with controls:
            if st["phase"] == "reading":
                with ui.row():
                    ui.button("✅ 懂了，继续",
                              on_click=lambda: _do_step(hid, "继续", "懂了，继续"))
                    ui.button("🤔 没懂，换种讲法", on_click=lambda: _do_step(
                        hid, "这步我没太懂，请换个更简单的角度、或打个比方，把这一步再讲一遍",
                        "没懂，换种讲法"))
                    ui.button("▶ 跑个例子看看", on_click=lambda: _do_step(
                        hid, "能不能跑一个具体的小例子，让我直观看到这一步的输入和输出？",
                        "跑个例子看看"))
                with ui.row().style("width:100%;align-items:center"):
                    q = ui.input("问一个问题…").style("flex:1")
                    ui.button("问", on_click=lambda: _ask(hid, q))
                ui.button("🎯 我理解了 → 看看它有什么问题",
                          on_click=lambda: enter_critique(hid)).props("color=secondary")
            elif st["phase"] == "critiquing":
                with ui.row():
                    ui.button("➡ 继续下一个问题",
                              on_click=lambda: _do_step(hid, "继续下一个问题", "继续"))
                    ui.button("🔍 这个细说", on_click=lambda: _do_step(
                        hid, "这个问题再展开讲讲，最好跑个例子证明", "这个细说"))
                with ui.row().style("width:100%;align-items:center"):
                    q = ui.input("追问…").style("flex:1")
                    ui.button("问", on_click=lambda: _ask(hid, q))
                ui.button("🏁 够了，收个尾", on_click=lambda: _do_step(
                    hid, "够了，给我一句总结：整体风险水平 + 最该先改的一两点", "够了，收尾"))

    async def start_reading(hid: str) -> None:
        st = state.sessions[hid]
        st["read"] = start_read_session(state.diffset, hid)
        st["phase"] = "reading"
        st["steps"] = []
        render_detail()
        await _do_step(hid, "", None)

    async def enter_critique(hid: str) -> None:
        st = state.sessions[hid]
        st["critique"] = start_critique_session(state.diffset, hid)
        st["phase"] = "critiquing"
        st["steps"].append(("divider", "—— 进入第二幕 · 弊端审视 ——"))
        render_detail()
        await _do_step(hid, "", None)

    async def _ask(hid: str, inp) -> None:
        q = (inp.value or "").strip()
        if not q:
            ui.notify("先写下你的问题", type="warning")
            return
        inp.value = ""
        await _do_step(hid, q, "我问：" + q)

    async def _do_step(hid: str, user_msg: str, display_msg: str | None) -> None:
        st = state.sessions[hid]
        sess = st["read"] if st["phase"] == "reading" else st["critique"]
        if sess is None:
            return
        transcript = state.ui["transcript"]
        process = state.ui["process"]
        controls = state.ui["controls"]
        if display_msg:
            st["steps"].append(("you", display_msg))
            _bubble(transcript, "you", display_msg)
        controls.clear()
        with controls:
            ui.label("领读中…").style("color:#888")
        text = await _stream_step(process, lambda oe: sess.step(user_msg, oe))
        if not text:
            text = "(这一步没出结果，可以再点一次继续)"
        st["steps"].append(("mentor", text))
        _bubble(transcript, "mentor", text)
        _render_controls(hid)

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
        state.sessions = {}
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
                "border:1px solid #eee;border-radius:6px;padding:6px")
        items = await _stream_step(tl, lambda oe: triage(state.diffset, oe))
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


def main() -> None:
    ui.run(title="gaze", port=8080, reload=False, show=True, favicon="🔍")


if __name__ in {"__main__", "__mp_main__"}:
    main()
