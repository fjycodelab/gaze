"""会话持久化 —— JSON 文件存 .gaze/sessions/，按稳定 key 区分。

稳定 key = repo|phase|target（不含每次重载就变的随机 diffset_id），所以同一文件、
同一档重开能恢复上次会话。指纹(fingerprint)记录会话基于的代码版本,重载时对比,
变了就提示 LLM「代码可能已更新」(见 GuidedSession.note_stale)。
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import time

_ROOT = pathlib.Path(__file__).resolve().parents[1]  # 项目根
_DIR = _ROOT / ".gaze" / "sessions"


def make_key(repo: str, phase: str, target: str = "") -> str:
    return f"{repo}|{phase}|{target}"


def _path(key: str) -> pathlib.Path:
    name = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16] + ".json"
    return _DIR / name


def save(key: str, data: dict) -> None:
    _DIR.mkdir(parents=True, exist_ok=True)
    payload = {**data, "key": key, "updated": time.time()}
    p = _path(key)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)  # 原子替换,避免写一半被读到


def load(key: str) -> "dict | None":
    p = _path(key)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def delete(key: str) -> None:
    try:
        _path(key).unlink(missing_ok=True)
    except OSError:
        pass


def list_all() -> list[dict]:
    """列出所有存档的摘要(供前端「会话历史」)。最近更新在前。"""
    if not _DIR.exists():
        return []
    out: list[dict] = []
    for p in _DIR.glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        out.append({
            "key": d.get("key"), "repo": d.get("repo"), "phase": d.get("phase"),
            "target": d.get("target"), "updated": d.get("updated", 0),
            "n_steps": len(d.get("steps", [])),
        })
    return sorted(out, key=lambda x: x.get("updated", 0), reverse=True)


def fp_compatible(saved: str, cur: str) -> bool:
    """指纹兼容判断(防误报陈旧)。

    符号会话存档时指纹含文件 hash(`h:HEAD|f:xxx`),恢复时只知道 repo 算出 `h:HEAD` ——
    前缀一致即视为未变。信息不足(unknown/空)时不报陈旧(宁可漏报不误报)。
    """
    if not saved or not cur or saved == "unknown" or cur == "unknown":
        return True
    return saved == cur or saved.startswith(cur + "|") or cur.startswith(saved + "|")


def fingerprint(repo_path: str, target_file: str = "") -> str:
    """代码版本指纹:git HEAD + 目标文件内容 hash。变了 = 代码动过。"""
    parts: list[str] = []
    if repo_path:
        try:
            r = subprocess.run(["git", "-C", repo_path, "rev-parse", "HEAD"],
                               capture_output=True, text=True, timeout=10)
            if r.returncode == 0:
                parts.append("h:" + r.stdout.strip()[:12])
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            pass
    if target_file and repo_path:
        fp = os.path.join(repo_path, target_file)
        try:
            with open(fp, "rb") as f:
                parts.append("f:" + hashlib.sha1(f.read()).hexdigest()[:12])
        except OSError:
            pass
    return "|".join(parts) or "unknown"
