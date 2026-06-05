"""端到端 smoke —— 真调 LLM,验证 triage + 领读 session。跑法: <gaze-python> tests/smoke_llm.py"""
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze.diff import parse_unified_diff  # noqa: E402
from gaze.llm import llm_stats  # noqa: E402
from gaze.tools import start_read_session, triage  # noqa: E402

SAMPLE = """diff --git a/auth.py b/auth.py
--- a/auth.py
+++ b/auth.py
@@ -1,5 +1,8 @@
 def get_user(users, name):
-    return users[name]
+    return users.get(name)
+
+def is_admin(users, name):
+    return get_user(users, name)["role"] == "admin"
"""


def on_event(ev) -> None:
    if ev.kind == "tool_call":
        print(f"    [tool] {ev.tool_name} {ev.short_input(80)}")
    elif ev.kind == "tool_result":
        first = (ev.text.strip().splitlines() or ["(empty)"])[0]
        print(f"    [<-]  {first[:80]}")
    elif ev.kind in ("status", "error"):
        print(f"    [{ev.kind}] {ev.text}")


def main() -> None:
    repo = tempfile.mkdtemp(prefix="gaze_smoke_")
    ds = parse_unified_diff(SAMPLE, repo_path=repo, source_desc="smoke")
    hunks = ds.all_hunks()
    print(f"diff parsed: {len(hunks)} hunk(s)\n")

    print("=== TRIAGE (real LLM) ===")
    items = triage(ds, on_event)
    for it in items:
        print(f"  {it.risk:6} {it.category:12} {it.hunk_id}  | {it.reason}")
    assert items, "triage 返回空"
    assert all(it.hunk_id in {h.id for h in hunks} for it in items), "triage hunk_id 不匹配"
    print(f"  [OK] triage 返回 {len(items)} 项\n")

    print("=== 领读 read session · 第一步 (real LLM) ===")
    sess = start_read_session(ds, hunks[0].id)
    assert sess is not None
    text = sess.step("", on_event)
    print("  " + text[:300].replace("\n", "\n  "))
    assert len(text) > 30, "领读首步结果太短"
    print(f"\n  [OK] 领读首步返回 {len(text)} 字")

    s = llm_stats()
    print(f"\n[OK] E2E SMOKE PASSED | LLM {s['calls']} calls, in {s['tok_in']} / out {s['tok_out']}, "
          f"cache_read {s.get('cache_read', 0)} / cache_create {s.get('cache_creation', 0)} tok")


if __name__ == "__main__":
    main()
