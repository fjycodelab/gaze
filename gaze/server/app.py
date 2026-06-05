"""FastAPI 后端:REST(加载 diff/commit/结构图) + WebSocket(triage / 领读流式)。

WebSocket 流式:agent 同步阻塞 → 丢线程池跑(run_in_executor);事件经 on_event 用
call_soon_threadsafe 放进 asyncio.Queue,async 端边取边推前端 —— 全程不卡 event loop。
"""
from __future__ import annotations

import asyncio
import pathlib
import uuid

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from gaze.agent.events import AgentEvent
from gaze.diff import (
    file_as_diffset,
    get_commit_diff,
    get_commits,
    get_git_diff,
    list_files,
    parse_unified_diff,
)
from gaze.diff.model import DiffSet
from gaze.llm import llm_stats
from gaze.structure import analyze_local, file_symbols, to_mermaid
from gaze.tools import (
    start_critique_session,
    start_global_session,
    start_overview_session,
    start_read_session,
    triage,
)

from .serialize import commit_to_json, diffset_to_json, triage_to_json

app = FastAPI(title="gaze")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

# 服务端状态(单用户原型,内存即可)。
_DIFFSETS: dict[str, DiffSet] = {}
_SESSIONS: dict[str, object] = {}  # "{diffset}:{hunk}:{phase}" -> GuidedSession


@app.exception_handler(RuntimeError)
async def _runtime_error(_request, exc: RuntimeError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


# ----------------------------- REST -----------------------------
class RepoReq(BaseModel):
    repo: str
    ref: str = ""


class CommitReq(BaseModel):
    repo: str
    hash: str


class PasteReq(BaseModel):
    text: str


class StructReq(BaseModel):
    repo: str
    file: str
    line_start: int
    line_end: int


def _store(ds: DiffSet) -> dict:
    did = uuid.uuid4().hex[:12]
    _DIFFSETS[did] = ds
    out = diffset_to_json(ds)
    out["diffset_id"] = did
    return out


@app.post("/api/load-commits")
def api_load_commits(r: RepoReq):
    return {"commits": [commit_to_json(c) for c in get_commits(r.repo, 80, r.ref)]}


@app.post("/api/commit-diff")
def api_commit_diff(r: CommitReq):
    text, desc = get_commit_diff(r.repo, r.hash)
    return _store(parse_unified_diff(text, repo_path=r.repo, source_desc=desc))


@app.post("/api/load-diff")
def api_load_diff(r: RepoReq):
    text, desc = get_git_diff(r.repo, r.ref)
    return _store(parse_unified_diff(text, repo_path=r.repo, source_desc=desc))


@app.post("/api/paste")
def api_paste(r: PasteReq):
    return _store(parse_unified_diff(r.text, repo_path="", source_desc="pasted diff"))


class OpenFileReq(BaseModel):
    repo: str
    path: str


@app.post("/api/file-tree")
def api_file_tree(r: RepoReq):
    """列出项目文件(供前端建可点击文件树)。"""
    return {"files": list_files(r.repo)}


@app.post("/api/open-file")
def api_open_file(r: OpenFileReq):
    """打开整个文件来带读(包装成全 context 的单 hunk diffset,复用带读机制)。"""
    return _store(file_as_diffset(r.repo, r.path))


@app.post("/api/symbols")
def api_symbols(r: OpenFileReq):
    """文件内函数/类定义名 → 行号(前端用于「点函数名跳到定义」)。"""
    return {"symbols": file_symbols(r.repo, r.path)}


@app.post("/api/structure")
def api_structure(r: StructReq):
    g = analyze_local(r.repo, r.file, r.line_start, r.line_end)
    if g is None:
        return {"mermaid": "", "note": "该文件暂不支持结构图（目前仅 Python，且需文件存在）。"}
    return {"mermaid": to_mermaid(g), "note": g.note}


@app.get("/api/stats")
def api_stats():
    return llm_stats()


# ----------------------------- WebSocket -----------------------------
@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    loop = asyncio.get_event_loop()
    try:
        while True:
            msg = await websocket.receive_json()
            await _handle(websocket, msg, loop)
    except WebSocketDisconnect:
        pass


async def _pump(websocket: WebSocket, q: asyncio.Queue, fut) -> None:
    """fut 跑 agent(线程池),边跑边把队列里的事件推给前端。"""
    while not fut.done() or not q.empty():
        try:
            ev = await asyncio.wait_for(q.get(), timeout=0.1)
            await websocket.send_json(ev)
        except asyncio.TimeoutError:
            pass
    while not q.empty():
        await websocket.send_json(q.get_nowait())


async def _handle(websocket: WebSocket, msg: dict, loop) -> None:
    action = msg.get("action")
    q: asyncio.Queue = asyncio.Queue()

    def on_event(ev: AgentEvent) -> None:
        loop.call_soon_threadsafe(q.put_nowait, {
            "type": "event", "kind": ev.kind, "text": ev.text,
            "tool": ev.tool_name, "input": (ev.short_input(120) if ev.tool_input else ""),
            "ok": ev.ok,
        })

    # 「从哪开始读」项目级导读:不依赖 diffset,单独先处理。
    if action == "overview_step":
        repo = msg.get("repo", "")
        key = f"overview:{repo}"
        if msg.get("restart"):
            _SESSIONS.pop(key, None)
        sess = _SESSIONS.get(key)
        if sess is None:
            sess = start_overview_session(repo)
            if sess is None:
                await websocket.send_json({"type": "error", "message": "无法开始（缺仓库路径）"})
                return
            _SESSIONS[key] = sess
        fut = loop.run_in_executor(None, lambda: sess.step(msg.get("user_msg", ""), on_event))
        await _pump(websocket, q, fut)
        await websocket.send_json({"type": "step", "text": fut.result()})
        await websocket.send_json({"type": "done"})
        return

    ds = _DIFFSETS.get(msg.get("diffset_id", ""))
    if ds is None:
        await websocket.send_json({"type": "error", "message": "diffset 不存在，请重新加载"})
        return

    if action == "triage":
        fut = loop.run_in_executor(None, lambda: triage(ds, on_event))
        await _pump(websocket, q, fut)
        items = fut.result()
        await websocket.send_json(
            {"type": "triage_result", "items": [triage_to_json(it) for it in items]})
        await websocket.send_json({"type": "done"})

    elif action in ("read_step", "critique_step", "global_step"):
        hid = msg.get("hunk_id", "")
        phase = {"read_step": "read", "critique_step": "critique",
                 "global_step": "global"}[action]
        key = f"{msg['diffset_id']}:{hid}:{phase}"
        if msg.get("restart"):
            _SESSIONS.pop(key, None)
        sess = _SESSIONS.get(key)
        if sess is None:
            factory = {"read": start_read_session, "critique": start_critique_session,
                       "global": start_global_session}[phase]
            sess = factory(ds, hid)
            if sess is None:
                await websocket.send_json({"type": "error", "message": "hunk 不存在"})
                return
            _SESSIONS[key] = sess
        user_msg = msg.get("user_msg", "")
        fut = loop.run_in_executor(None, lambda: sess.step(user_msg, on_event))
        await _pump(websocket, q, fut)
        await websocket.send_json({"type": "step", "text": fut.result()})
        await websocket.send_json({"type": "done"})
    else:
        await websocket.send_json({"type": "error", "message": f"未知 action: {action}"})


# ----------------------------- 静态前端(build 后) -----------------------------
_STATIC = pathlib.Path(__file__).parent / "static"
if _STATIC.exists():
    app.mount("/", StaticFiles(directory=str(_STATIC), html=True), name="static")
