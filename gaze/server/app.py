"""FastAPI 后端:REST(加载 diff/commit/结构图) + WebSocket(triage / 领读流式)。

WebSocket 流式:agent 同步阻塞 → 丢线程池跑(run_in_executor);事件经 on_event 用
call_soon_threadsafe 放进 asyncio.Queue,async 端边取边推前端 —— 全程不卡 event loop。
"""
from __future__ import annotations

import asyncio
import pathlib
import uuid
from collections import OrderedDict

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from gaze import store
from gaze.agent import AgentTools, GuidedSession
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
from gaze.structure import file_symbols, find_def_structured
from gaze.tools import (
    start_critique_session,
    start_flow_session,
    start_flow_symbol_session,
    start_overview_session,
    start_read_session,
    triage,
)

from .serialize import commit_to_json, diffset_to_json, triage_to_json

app = FastAPI(title="gaze")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

# 服务端状态:内存 LRU 缓存 + 硬盘后备。会话已持久化到 .gaze/sessions(淘汰后可 load 回);
# diffset 可由前端重新加载(淘汰后前端收到「diffset 不存在」会自动重载)。
_MAX_DIFFSETS = 60
_MAX_SESSIONS = 60
_DIFFSETS: "OrderedDict[str, DiffSet]" = OrderedDict()
_SESSIONS: "OrderedDict[str, object]" = OrderedDict()


def _lru_put(d: OrderedDict, key: str, val, cap: int) -> None:
    d[key] = val
    d.move_to_end(key)
    while len(d) > cap:
        d.popitem(last=False)  # 淘汰最久未访问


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


def _store(ds: DiffSet) -> dict:
    did = uuid.uuid4().hex[:12]
    _lru_put(_DIFFSETS, did, ds, _MAX_DIFFSETS)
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


class FindDefReq(BaseModel):
    repo: str
    name: str


@app.post("/api/find-def")
def api_find_def(r: FindDefReq):
    """跨文件找符号定义(前端「点函数名看实现」抽屉)。"""
    d = find_def_structured(r.repo, r.name)
    if d is None:
        return {"found": False}
    return {"found": True, **d}


@app.get("/api/stats")
def api_stats():
    return llm_stats()


class SessionReq(BaseModel):
    repo: str
    phase: str
    target: str = ""


@app.post("/api/session-steps")
def api_session_steps(r: SessionReq):
    """前端恢复:返回某会话已存的对话步骤 + 是否陈旧(代码自上次后是否变了)。"""
    key = store.make_key(r.repo, r.phase, r.target)
    saved = store.load(key)
    if not saved:
        return {"exists": False, "steps": [], "stale": False}
    # sym: 目标不是文件路径,只比对 git HEAD 部分(fp_compatible 做前缀兼容)
    target_file = ""
    if r.target and not r.target.startswith("sym:"):
        target_file = r.target.split("::")[0]
    stale = not store.fp_compatible(
        saved.get("fingerprint", ""), store.fingerprint(r.repo, target_file))
    return {"exists": True, "steps": saved.get("steps", []), "stale": stale}


@app.get("/api/sessions")
def api_sessions():
    """所有存档摘要(会话历史)。"""
    return {"sessions": store.list_all()}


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


def _get_session(key: str, repo: str, target_file: str, factory, restart: bool):
    """取/恢复会话:内存 → 存档(陈旧检测) → 工厂新建。restart 则清旧重开。"""
    if restart:
        _SESSIONS.pop(key, None)
        store.delete(key)
    sess = _SESSIONS.get(key)
    if sess is not None:
        _SESSIONS.move_to_end(key)
        return sess
    saved = store.load(key)
    if saved:
        sess = GuidedSession.from_dict(saved, AgentTools(repo))
        cur = store.fingerprint(repo, target_file)
        if not store.fp_compatible(sess.fingerprint, cur):  # 代码真变了才提示重新核对
            sess.note_stale()
            sess.fingerprint = cur
        _lru_put(_SESSIONS, key, sess, _MAX_SESSIONS)
        return sess
    sess = factory()
    if sess is not None:
        _lru_put(_SESSIONS, key, sess, _MAX_SESSIONS)
    return sess


async def _handle(websocket: WebSocket, msg: dict, loop) -> None:
    action = msg.get("action")
    q: asyncio.Queue = asyncio.Queue()

    def on_event(ev: AgentEvent) -> None:
        loop.call_soon_threadsafe(q.put_nowait, {
            "type": "event", "kind": ev.kind, "text": ev.text,
            "tool": ev.tool_name, "input": (ev.short_input(120) if ev.tool_input else ""),
            "ok": ev.ok,
        })

    async def run_and_save(sess, key: str) -> None:
        if sess is None:
            await websocket.send_json({"type": "error", "message": "会话无法创建（缺仓库 / hunk 不存在）"})
            return
        fut = loop.run_in_executor(
            None, lambda: sess.step(msg.get("user_msg", ""), on_event, msg.get("display")))
        await _pump(websocket, q, fut)
        text = fut.result()
        try:
            store.save(key, sess.to_dict())
        except OSError as e:  # 持久化尽力而为,失败不影响本次交互
            on_event(AgentEvent("status", f"（会话存档失败，不影响本次：{e}）"))
        await websocket.send_json({"type": "step", "text": text})
        await websocket.send_json({"type": "done"})

    # 符号级流程地图(递归下钻的一层):按 repo+symbol 取会话,不依赖 diffset。
    if action == "flow_step" and msg.get("symbol"):
        repo = msg.get("repo", "")
        symbol = str(msg.get("symbol", ""))
        key = store.make_key(repo, "flow", "sym:" + symbol)
        sess = _get_session(key, repo, "",
                            lambda: start_flow_symbol_session(repo, symbol),
                            bool(msg.get("restart")))
        if sess is None:
            await websocket.send_json(
                {"type": "error", "message": f"未找到 `{symbol}` 的定义，无法下钻"})
            return
        await run_and_save(sess, key)
        return

    # 「从哪开始读」项目级导读:不依赖 diffset。
    if action == "overview_step":
        repo = msg.get("repo", "")
        key = store.make_key(repo, "overview", "")
        sess = _get_session(key, repo, "", lambda: start_overview_session(repo), bool(msg.get("restart")))
        await run_and_save(sess, key)
        return

    did = msg.get("diffset_id", "")
    ds = _DIFFSETS.get(did)
    if ds is None:
        await websocket.send_json({"type": "error", "message": "diffset 不存在，请重新加载"})
        return
    _DIFFSETS.move_to_end(did)  # 标记活跃(LRU)

    if action == "triage":
        fut = loop.run_in_executor(None, lambda: triage(ds, on_event))
        await _pump(websocket, q, fut)
        items = fut.result()
        await websocket.send_json(
            {"type": "triage_result", "items": [triage_to_json(it) for it in items]})
        await websocket.send_json({"type": "done"})

    elif action in ("read_step", "critique_step", "flow_step"):
        hid = msg.get("hunk_id", "")
        phase = {"read_step": "read", "critique_step": "critique", "flow_step": "flow"}[action]
        key = store.make_key(ds.repo_path, phase, hid)
        target_file = hid.split("::")[0]
        fac = {"read": start_read_session, "critique": start_critique_session,
               "flow": start_flow_session}[phase]
        sess = _get_session(key, ds.repo_path, target_file, lambda: fac(ds, hid), bool(msg.get("restart")))
        await run_and_save(sess, key)

    else:
        await websocket.send_json({"type": "error", "message": f"未知 action: {action}"})


# ----------------------------- 静态前端(build 后) -----------------------------
_STATIC = pathlib.Path(__file__).parent / "static"
if _STATIC.exists():
    app.mount("/", StaticFiles(directory=str(_STATIC), html=True), name="static")
