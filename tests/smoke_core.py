"""核心 smoke test —— 不依赖 nicegui / 不调 LLM。

验证 diff 解析 + 沙箱执行这两个纯逻辑层。可在 pip 装完 nicegui 之前就跑。
跑法: <gaze-python> tests/smoke_core.py
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze.diff import parse_unified_diff  # noqa: E402
from gaze.sandbox import run_python  # noqa: E402

SAMPLE = """diff --git a/calc.py b/calc.py
index 1234567..89abcde 100644
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,4 @@
 def divide(a, b):
-    return a / b
+    if b == 0:
+        return None
+    return a / b
diff --git a/new.py b/new.py
new file mode 100644
--- /dev/null
+++ b/new.py
@@ -0,0 +1,2 @@
+def hello():
+    return "hi"
"""


def test_parse() -> None:
    ds = parse_unified_diff(SAMPLE, source_desc="test")
    assert len(ds.files) == 2, [f.path for f in ds.files]
    f0 = ds.files[0]
    assert f0.path == "calc.py", f0.path
    assert f0.change_type == "modified", f0.change_type
    h = ds.all_hunks()[0]
    assert h.id == "calc.py::h0", h.id
    assert h.added == 3, h.added
    assert h.removed == 1, h.removed
    assert "return a / b" in h.code_after()
    assert "if b == 0" in h.to_text()
    # 新文件
    f1 = ds.files[1]
    assert f1.path == "new.py", f1.path
    assert f1.change_type == "added", f1.change_type
    print(f"  parse: 2 files, calc.py +{h.added}/-{h.removed}, new.py={f1.change_type}")


def test_sandbox() -> None:
    r = run_python("print(2 + 2)")
    assert r.ok, r.summary()
    assert "4" in r.stdout, r.stdout
    r2 = run_python("while True:\n    pass", timeout=2)
    assert r2.timed_out, r2.summary()
    r3 = run_python("raise ValueError('boom')")
    assert not r3.ok and "boom" in r3.stderr, r3.summary()
    print("  sandbox: print OK, timeout OK, error-capture OK")


if __name__ == "__main__":
    print("test_parse ..."); test_parse()
    print("test_sandbox ..."); test_sandbox()
    print("\n[OK] CORE SMOKE PASSED")
