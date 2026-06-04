"""验证 diff 语法高亮渲染(Pygments)不报错且产出高亮 span。不调 LLM。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze.diff import parse_unified_diff  # noqa: E402
from gaze.render import get_highlighter  # noqa: E402
from gaze.ui.app import _diff_html  # noqa: E402

SAMPLE = """diff --git a/x.py b/x.py
--- a/x.py
+++ b/x.py
@@ -1,1 +1,3 @@
 def f(x):
-    return x
+    # double it
+    return x * 2
"""


def main() -> None:
    ds = parse_unified_diff(SAMPLE)
    h = ds.all_hunks()[0]
    html = _diff_html(h)
    assert "gaze-hl" in html and "<span" in html, "diff 高亮 HTML 异常"
    css = get_highlighter().css()
    assert ".gaze-hl" in css and len(css) > 100, "Pygments CSS 异常"
    print(f"[OK] diff_html {len(html)} chars · css {len(css)} chars · 含语法高亮 span")


if __name__ == "__main__":
    main()
