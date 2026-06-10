"""git diff 获取 + unified diff 解析。

自己写 parser(不加 unidiff 依赖,CLAUDE.md:保持轻量)。解析目标是 git 的标准
unified diff 输出,处理:普通修改 / 新增文件 / 删除文件 / 重命名 / 二进制文件(跳过)。
"""
from __future__ import annotations

import os
import re
import subprocess

from .model import ChangeType, Commit, DiffLine, DiffSet, FileDiff, Hunk

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def get_git_diff(repo_path: str, ref_spec: str = "") -> tuple[str, str]:
    """跑 git diff 拿原始文本。

    ref_spec 为空 → `git diff HEAD`(工作区相对最近提交的全部改动,最常用的「我刚改了啥」)。
    传 "main..HEAD" / "abc123 def456" 等 → 比较两个 ref。
    返回 (diff_text, source_desc)。git 不在 / 非仓库 → 抛 RuntimeError(不静默)。
    """
    args = ["git", "-c", "core.quotepath=false", "-C", repo_path,
            "diff", "--no-color", "--unified=3"]
    if ref_spec.strip():
        args += ref_spec.split()
        desc = ref_spec.strip()
    else:
        args.append("HEAD")
        desc = "working tree (vs HEAD)"
    try:
        proc = subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30,
        )
    except FileNotFoundError as e:
        raise RuntimeError(f"git 未安装或不在 PATH: {e}") from e
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"git diff 超时(30s): {repo_path}") from e
    if proc.returncode != 0:
        raise RuntimeError(f"git diff 失败({proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout, desc


def get_commits(repo_path: str, max_count: int = 80, range_spec: str = "") -> list[Commit]:
    """列出提交历史(diff 树的节点),最新在前。

    range_spec 可选(如 'main..HEAD' 只看某范围);留空看最近 max_count 个。
    """
    fmt = "%H%x1f%h%x1f%an%x1f%ad%x1f%s"
    args = ["git", "-c", "core.quotepath=false", "-C", repo_path, "log", f"-n{max_count}",
            "--date=short", f"--pretty=format:{fmt}"]
    if range_spec.strip():
        args += range_spec.split()
    try:
        proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30)
    except FileNotFoundError as e:
        raise RuntimeError(f"git 未安装或不在 PATH: {e}") from e
    if proc.returncode != 0:
        raise RuntimeError(f"git log 失败({proc.returncode}): {proc.stderr.strip()}")
    commits: list[Commit] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\x1f")
        if len(parts) == 5:
            commits.append(Commit(parts[0], parts[1], parts[2], parts[3], parts[4]))
    return commits


def get_commit_diff(repo_path: str, commit_hash: str) -> tuple[str, str]:
    """单个提交引入的 diff(与其父对比)。返回 (diff_text, desc)。"""
    # --first-parent: merge commit 也能显示(相对第一父的)diff;普通 commit 不受影响。
    args = ["git", "-c", "core.quotepath=false", "-C", repo_path, "show", commit_hash,
            "--first-parent", "--no-color", "-U3", "--format="]
    try:
        proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30)
    except FileNotFoundError as e:
        raise RuntimeError(f"git 未安装或不在 PATH: {e}") from e
    if proc.returncode != 0:
        raise RuntimeError(f"git show 失败({proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout, f"commit {commit_hash[:8]}"


def _parse_file_header(lines: list[str], i: int, fd: FileDiff) -> tuple[int, FileDiff]:
    """消费 'diff --git' 之后、第一个 '@@' 之前的文件头部行,填充 change_type / 路径。"""
    while i < len(lines):
        line = lines[i]
        if line.startswith("@@") or line.startswith("diff --git"):
            break
        if line.startswith("new file"):
            fd.change_type = "added"
        elif line.startswith("deleted file"):
            fd.change_type = "deleted"
        elif line.startswith("rename from "):
            fd.old_path = line[len("rename from "):].strip()
            fd.change_type = "renamed"
        elif line.startswith("rename to "):
            fd.path = line[len("rename to "):].strip()
        elif line.startswith("--- "):
            p = line[4:].strip()
            if p != "/dev/null":
                fd.old_path = p[2:] if p.startswith(("a/", "b/")) else p
        elif line.startswith("+++ "):
            p = line[4:].strip()
            if p != "/dev/null":
                fd.path = p[2:] if p.startswith(("a/", "b/")) else p
        i += 1
    return i, fd


def parse_unified_diff(
    text: str, repo_path: str = "", source_desc: str = "pasted diff"
) -> DiffSet:
    """解析 unified diff 文本 → DiffSet。"""
    lines = text.splitlines()
    files: list[FileDiff] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        if not line.startswith("diff --git"):
            i += 1
            continue

        # "diff --git a/X b/X" —— 先用这里的路径兜底,后续 header 行可能覆盖。
        m = re.match(r"diff --git a/(.*) b/(.*)$", line)
        guess_old = m.group(1) if m else ""
        guess_new = m.group(2) if m else ""
        fd = FileDiff(path=guess_new, old_path=guess_old, change_type="modified")
        i += 1
        i, fd = _parse_file_header(lines, i, fd)

        # 解析该文件下的所有 hunk。
        hunk_idx = 0
        while i < n and lines[i].startswith("@@"):
            hm = _HUNK_RE.match(lines[i])
            if not hm:
                i += 1
                continue
            old_start = int(hm.group(1))
            old_count = int(hm.group(2)) if hm.group(2) else 1
            new_start = int(hm.group(3))
            new_count = int(hm.group(4)) if hm.group(4) else 1
            section = hm.group(5).strip()
            hunk = Hunk(
                id=f"{fd.path}::h{hunk_idx}",
                file_path=fd.path,
                old_start=old_start,
                old_count=old_count,
                new_start=new_start,
                new_count=new_count,
                section=section,
            )
            i += 1
            old_ln, new_ln = old_start, new_start
            # 消费 hunk 内容行,直到下一个 @@ / diff --git / 文件结束。
            while i < n and not lines[i].startswith(("@@", "diff --git")):
                raw = lines[i]
                if raw.startswith("\\"):  # "\ No newline at end of file"
                    i += 1
                    continue
                if raw.startswith("+"):
                    hunk.lines.append(DiffLine("add", raw[1:], None, new_ln))
                    new_ln += 1
                elif raw.startswith("-"):
                    hunk.lines.append(DiffLine("del", raw[1:], old_ln, None))
                    old_ln += 1
                else:  # 上下文行(以空格开头,或空行)
                    txt = raw[1:] if raw.startswith(" ") else raw
                    hunk.lines.append(DiffLine("context", txt, old_ln, new_ln))
                    old_ln += 1
                    new_ln += 1
                i += 1
            hunk_idx += 1
            fd.hunks.append(hunk)

        # 只收有实际 hunk 的文件(跳过纯二进制/模式变更)。
        if fd.hunks:
            files.append(fd)

    return DiffSet(files=files, repo_path=repo_path, source_desc=source_desc)


_FILE_MAX_LINES = 2000


_WALK_SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea",
              "dist", "build", ".next", ".nuxt", "target", ".mypy_cache",
              ".pytest_cache", ".ruff_cache", ".gaze", ".cache", "vendor", "coverage"}


def _walk_repo_files(repo_path: str, max_files: int) -> list[str]:
    """文件系统遍历兜底(非 git 仓库时用),跳过常见无关目录与隐藏目录。"""
    out: list[str] = []
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in _WALK_SKIP and not d.startswith(".")]
        for fn in files:
            rel = os.path.relpath(os.path.join(root, fn), repo_path).replace(os.sep, "/")
            out.append(rel)
            if len(out) >= max_files:
                return sorted(out)
    return sorted(out)


def list_files(repo_path: str, max_files: int = 3000) -> list[str]:
    """列出项目文件(供前端建文件树)。优先 git ls-files(尊重 .gitignore);非 git / 空则文件系统兜底。"""
    try:
        proc = subprocess.run(["git", "-c", "core.quotepath=false", "-C", repo_path, "ls-files"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=20)
        if proc.returncode == 0:
            files = [f for f in proc.stdout.splitlines() if f.strip()]
            if files:
                return files[:max_files]
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return _walk_repo_files(repo_path, max_files)  # 非 git 仓库兜底


def file_as_diffset(repo_path: str, rel_path: str) -> DiffSet:
    """把整个文件包装成「全是 context 行的单 hunk」DiffSet —— 复用 diff 带读机制来读文件。"""
    full = os.path.join(repo_path, rel_path) if repo_path else rel_path
    try:
        with open(full, encoding="utf-8", errors="replace") as f:
            raw = f.read().splitlines()
    except OSError as e:
        raise RuntimeError(f"读不到文件 {rel_path}: {e}") from e
    truncated = len(raw) > _FILE_MAX_LINES
    if truncated:
        raw = raw[:_FILE_MAX_LINES]
    lines = [DiffLine("context", ln, i + 1, i + 1) for i, ln in enumerate(raw)]
    n = len(lines)
    section = f"(整个文件{f'，前 {_FILE_MAX_LINES} 行' if truncated else ''})"
    hunk = Hunk(id=f"{rel_path}::file", file_path=rel_path, old_start=1, old_count=n,
                new_start=1, new_count=n, section=section, lines=lines)
    fd = FileDiff(path=rel_path, old_path=rel_path, change_type="modified", hunks=[hunk])
    return DiffSet(files=[fd], repo_path=repo_path, source_desc=f"file: {rel_path}")
