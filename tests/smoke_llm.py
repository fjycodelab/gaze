"""端到端 smoke —— 真调 LLM,验证 agent loop + 工具 + triage JSON 解析 + explain 流式。

会消耗少量 token。跑法: <gaze-python> tests/smoke_llm.py
"""
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze.diff import parse_unified_diff  # noqa: E402
from gaze.llm import llm_stats  # noqa: E402
from gaze.tools import explain, triage  # noqa: E402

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
    elif ev.kind == "thought":
        print(f"    [think] {ev.text[:100].strip()}")
    elif ev.kind in ("status", "error"):
        print(f"    [{ev.kind}] {ev.text}")


def main() -> None:
    repo = tempfile.mkdtemp(prefix="gaze_smoke_")
    ds = parse_unified_diff(SAMPLE, repo_path=repo, source_desc="smoke")
    hunks = ds.all_hunks()
    print(f"diff parsed: {len(hunks)} hunk(s)\n")

    print("=== TRIAGE (real LLM) ===")
    items = triage(ds, on_event)
    print("\n  -- triage result --")
    for it in items:
        print(f"  {it.risk:6} {it.category:12} {it.hunk_id}  | {it.reason}")
    assert items, "triage 返回空"
    assert all(it.hunk_id in {h.id for h in hunks} for it in items), "triage hunk_id 不匹配"
    print(f"  [OK] triage 返回 {len(items)} 项\n")

    print("=== EXPLAIN (real LLM, hunk 0) ===")
    text = explain(ds, hunks[0].id, on_event)
    print("\n  -- explain result (前 300 字) --")
    print("  " + text[:300].replace("\n", "\n  "))
    assert len(text) > 30, "explain 结果太短"
    print(f"\n  [OK] explain 返回 {len(text)} 字")

    s = llm_stats()
    print(f"\n[OK] E2E SMOKE PASSED | LLM {s['calls']} calls, "
          f"in {s['tok_in']} / out {s['tok_out']} tok")


if __name__ == "__main__":
    main()
