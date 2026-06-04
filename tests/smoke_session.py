"""验证导师带读 GuidedSession:多轮推进 + 一步一停 + 上下文保持。真调 LLM。"""
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze.diff import parse_unified_diff  # noqa: E402
from gaze.tools import start_read_session  # noqa: E402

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
        print(f"      [tool] {ev.tool_name} {ev.short_input(60)}")
    elif ev.kind == "tool_result":
        first = (ev.text.strip().splitlines() or ["(empty)"])[0]
        print(f"      [<-] {first[:70]}")
    elif ev.kind == "status":
        print(f"      [status] {ev.text}")


def main() -> None:
    repo = tempfile.mkdtemp(prefix="gaze_sess_")
    ds = parse_unified_diff(SAMPLE, repo_path=repo, source_desc="smoke")
    hid = ds.all_hunks()[0].id
    sess = start_read_session(ds, hid)
    assert sess is not None

    print("=== 首步（鸟瞰 + 第一个关注点，应当短、且停下）===")
    s1 = sess.step("", on_event)
    print(s1)
    msgs_after_1 = len(sess.messages)

    print("\n=== 第二步（继续，应基于上下文推进）===")
    s2 = sess.step("继续", on_event)
    print(s2)

    assert len(s1) > 10 and len(s2) > 10, "带读步骤输出过短"
    assert len(sess.messages) > msgs_after_1, "messages 未累积（上下文没保持）"
    print(f"\n[OK] SESSION SMOKE PASSED | messages={len(sess.messages)} "
          f"(多轮上下文保持)")


if __name__ == "__main__":
    main()
