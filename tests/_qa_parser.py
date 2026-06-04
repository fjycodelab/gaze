"""QA: adversarial unified-diff parser tests. NOT modifying source. Pure probing."""
import pathlib
import sys
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze.diff import parse_unified_diff  # noqa: E402


def show(title, text, **kw):
    print("=" * 70)
    print("CASE:", title)
    try:
        ds = parse_unified_diff(text, **kw)
    except Exception as e:
        print("  !!! RAISED:", type(e).__name__, e)
        traceback.print_exc()
        return None
    print(f"  files={len(ds.files)} hunks={len(ds.all_hunks())} "
          f"+{ds.total_added}/-{ds.total_removed} empty={ds.is_empty()}")
    for f in ds.files:
        print(f"   FILE path={f.path!r} old={f.old_path!r} type={f.change_type} "
              f"hunks={len(f.hunks)}")
        for h in f.hunks:
            print(f"      HUNK id={h.id!r} old=({h.old_start},{h.old_count}) "
                  f"new=({h.new_start},{h.new_count}) sec={h.section!r} "
                  f"+{h.added}/-{h.removed} lines={len(h.lines)}")
    return ds


# 1. empty diff
show("empty string", "")
show("whitespace only", "   \n\n  ")
show("garbage non-diff", "hello world\nnot a diff at all\n")

# 2. only deletions (file delete)
show("deleted file", """diff --git a/gone.py b/gone.py
deleted file mode 100644
index 1234567..0000000
--- a/gone.py
+++ /dev/null
@@ -1,3 +0,0 @@
-line one
-line two
-line three
""")

# 3. rename (no content change -> similarity 100%)
show("pure rename no hunk", """diff --git a/old_name.py b/new_name.py
similarity index 100%
rename from old_name.py
rename to new_name.py
""")

# 3b. rename WITH changes
show("rename with edit", """diff --git a/old.py b/new.py
similarity index 80%
rename from old.py
rename to new.py
--- a/old.py
+++ b/new.py
@@ -1,2 +1,2 @@
 def f():
-    return 1
+    return 2
""")

# 4. filename with spaces
show("filename with spaces", """diff --git a/my file.py b/my file.py
--- a/my file.py
+++ b/my file.py
@@ -1,1 +1,1 @@
-x = 1
+x = 2
""")

# 4b. filename with chinese
show("chinese filename", """diff --git a/中文.py b/中文.py
--- a/中文.py
+++ b/中文.py
@@ -1,1 +1,1 @@
-a = 1
+a = 2
""")

# 5. @@ without count (single line form: @@ -1 +1 @@)
show("hunk header no count", """diff --git a/c.py b/c.py
--- a/c.py
+++ b/c.py
@@ -1 +1 @@
-old
+new
""")

# 5b. @@ -0,0 +1 @@ mixes
show("hunk header partial count", """diff --git a/c.py b/c.py
--- a/c.py
+++ b/c.py
@@ -5 +5,3 @@ def foo():
 ctx
+added1
+added2
""")

# 6. \ No newline at end of file
show("no newline at eof", """diff --git a/n.py b/n.py
--- a/n.py
+++ b/n.py
@@ -1,1 +1,1 @@
-x = 1
\\ No newline at end of file
+x = 2
\\ No newline at end of file
""")

# 7. binary file marker
show("binary file", """diff --git a/img.png b/img.png
new file mode 100644
index 0000000..1234567
Binary files /dev/null and b/img.png differ
""")

# 7b. binary with GIT binary patch
show("git binary patch", """diff --git a/data.bin b/data.bin
index 1234567..89abcde 100644
GIT binary patch
literal 8
PcmZ?wbhEHbWMp7u引
""")

# 8. large hunk (synthetic 2000 added lines)
big = "diff --git a/big.py b/big.py\n--- a/big.py\n+++ b/big.py\n"
big += "@@ -1,1 +1,2001 @@\n x = 0\n"
big += "".join(f"+line{i}\n" for i in range(2000))
show("large hunk 2000 lines", big)

# 9. multiple files, mixed
show("multi-file mixed", """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,1 +1,1 @@
-a
+A
diff --git a/b.py b/b.py
new file mode 100644
--- /dev/null
+++ b/b.py
@@ -0,0 +1,1 @@
+new
diff --git a/c.py b/c.py
deleted file mode 100644
--- a/c.py
+++ /dev/null
@@ -1,1 +0,0 @@
-gone
""")

# 10. context line that is genuinely empty (zero-width)
show("empty context lines", "diff --git a/e.py b/e.py\n--- a/e.py\n+++ b/e.py\n@@ -1,3 +1,3 @@\n line1\n\n line3\n")

# 11. malformed @@ (count letters)
show("malformed hunk header", """diff --git a/m.py b/m.py
--- a/m.py
+++ b/m.py
@@ -x,y +z,w @@
-a
+b
""")

# 12. diff --git with no a/ b/ prefix match
show("weird diff --git line", """diff --git foo bar
--- foo
+++ bar
@@ -1,1 +1,1 @@
-a
+b
""")

# 13. hunk lines before any @@ (corrupt)
show("content before hunk header", """diff --git a/x.py b/x.py
--- a/x.py
+++ b/x.py
+orphan line
@@ -1,1 +1,1 @@
-a
+b
""")

# 14. CRLF line endings
show("CRLF endings", "diff --git a/r.py b/r.py\r\n--- a/r.py\r\n+++ b/r.py\r\n@@ -1,1 +1,1 @@\r\n-a\r\n+b\r\n")

# 15. tab in filename, mode change only
show("mode change only", """diff --git a/s.sh b/s.sh
old mode 100644
new mode 100755
""")

# 16. copy (not rename)
show("copy file", """diff --git a/src.py b/dst.py
similarity index 100%
copy from src.py
copy to dst.py
""")

# 17. combined diff (merge, 3-way) -- @@@ markers
show("combined merge diff @@@", """diff --cc merged.py
index 111,222..333
--- a/merged.py
+++ b/merged.py
@@@ -1,1 -1,1 +1,1 @@@
- a
 -b
++c
""")

print("=" * 70)
print("DONE")
