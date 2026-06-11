"""本轮 UX 改版验证:功能清单格式 / 风险清单格式 / 符号级flow(含变量)。真调 LLM。"""
import pathlib
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gaze.diff import parse_unified_diff  # noqa: E402
from gaze.tools import (  # noqa: E402
    start_critique_session, start_flow_symbol_session, start_overview_session,
)

AUTH = """diff --git a/auth.py b/auth.py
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


def ev(e) -> None:
    if e.kind == "tool_call":
        print(f"    TOOL: {e.tool_name} {e.short_input(60)}")


def main() -> None:
    print("=== 1) 🧭 功能清单(新 overview, gaze 仓库) ===")
    o = start_overview_session(str(ROOT))
    t = o.step("", ev)
    print(t)
    assert re.search(r"^\s*\d+\.", t, re.M), "缺编号功能清单"
    assert re.findall(r"`[^`]+`", t), "缺反引号入口(点击靠它)"
    print("[OK] 功能清单格式 ✓\n")

    print("=== 2) 🎯 风险清单(新 critique, auth样例) ===")
    ds = parse_unified_diff(AUTH, repo_path=tempfile.mkdtemp(prefix="gaze_ux_"), source_desc="t")
    c = start_critique_session(ds, ds.all_hunks()[0].id)
    t2 = c.step("", ev)
    print(t2)
    assert re.search(r"[🔴🟡🟢]", t2), "缺严重度标记"
    assert re.search(r"^\s*\d+\.", t2, re.M), "缺编号清单"
    print("[OK] 风险清单格式 ✓\n")

    print("=== 3) 🗺 符号级flow · 变量 _SESSIONS ===")
    s = start_flow_symbol_session(str(ROOT), "_SESSIONS")
    assert s is not None, "变量符号 session 创建失败(find_def bug?)"
    t3 = s.step("", ev)
    print(t3)
    assert len(t3) > 50, "符号讲解过短"
    print("\n[OK] ROUND-UX SMOKE PASSED")


if __name__ == "__main__":
    main()
