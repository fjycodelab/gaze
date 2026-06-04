"""验证 commit 树链路(get_commits -> get_commit_diff -> parse),不调 LLM。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze.diff import get_commit_diff, get_commits, parse_unified_diff  # noqa: E402

REPO = r"D:\code\codex_2\cc\cc-haha"


def main() -> None:
    commits = get_commits(REPO, max_count=5)
    assert commits, "没读到提交"
    print(f"commits: {len(commits)}")
    for c in commits[:3]:
        print(f"  {c.short} {c.date} {c.author[:12]:12} | {c.subject[:48]}")
    found = False
    for c in commits:
        text, desc = get_commit_diff(REPO, c.hash)
        ds = parse_unified_diff(text, repo_path=REPO, source_desc=desc)
        print(f"  {c.short}: {len(ds.files)} files, {len(ds.all_hunks())} hunks")
        if ds.all_hunks():
            found = True
            break
    assert found, "前几个提交都没解析出 hunk(get_commit_diff 可能有问题)"
    print("\n[OK] COMMIT-TREE SMOKE PASSED")


if __name__ == "__main__":
    main()
