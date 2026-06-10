"""验证本轮修复:非git文件树兜底 + 跨文件find_definition + read_file分页通知 + 沙箱安全。不调 LLM。"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gaze.agent.tools import AgentTools  # noqa: E402
from gaze.diff import list_files  # noqa: E402
from gaze.sandbox.runner import check_python_safety, run_bash, run_python  # noqa: E402


def main() -> None:
    root = str(ROOT)

    # 1) 非 git 仓库:文件系统兜底(问题1)
    d = tempfile.mkdtemp(prefix="gaze_nogit_")
    os.makedirs(os.path.join(d, "sub"))
    open(os.path.join(d, "a.py"), "w").write("x=1\n")
    open(os.path.join(d, "sub", "b.py"), "w").write("y=2\n")
    os.makedirs(os.path.join(d, "node_modules"))
    open(os.path.join(d, "node_modules", "junk.js"), "w").write("//\n")
    fl = list_files(d)
    assert "a.py" in fl and "sub/b.py" in fl, f"非 git 兜底失败: {fl}"
    assert not any("node_modules" in f for f in fl), "node_modules 应被跳过"
    print(f"  1) 非git文件树兜底 OK: {fl}")

    at = AgentTools(root)

    # 2) 跨文件 find_definition(问题2)
    fd = at.dispatch("find_definition", {"name": "file_as_diffset"})
    assert "file_as_diffset" in fd and "parser.py" in fd, f"find_definition 失败: {fd[:160]}"
    print("  2) find_definition 跨文件找到 file_as_diffset@parser.py OK")

    # 3) read_file 分页 + 截断通知(问题4)
    r = at.dispatch("read_file", {"path": "gaze/store.py", "limit": 8})
    assert "共" in r and "行" in r, "read_file 未报告总行数"
    assert ("还有" in r and "offset" in r), "截断未告知如何续读"
    print("  3) read_file 分页+续读通知 OK")

    # 4) 沙箱安全(问题3)
    assert check_python_safety("import os\nos.system('x')") is not None, "os.system 未拦"
    assert check_python_safety("import subprocess") is not None, "subprocess 未拦"
    assert check_python_safety("open('x','w')") is not None, "open写 未拦"
    assert check_python_safety("import requests") is not None, "网络 未拦"
    assert check_python_safety("import gaze.diff\nprint(sum([1,2]))") is None, "安全代码被误拦"
    rp = run_python("import os; os.system('echo hi')")
    assert (not rp.ok) and ("拒绝" in rp.stderr), f"run_python 未拒危险: {rp.stderr[:80]}"
    rb = run_bash("rm -rf foo")
    assert (not rb.ok) and ("拒绝" in rb.stderr), f"run_bash 未拒 rm: {rb.stderr[:80]}"
    rb2 = run_bash("git log --oneline -3")  # 合法只读应放行(不在仓库也只是命令通过校验)
    assert "拒绝" not in rb2.stderr, "合法 git 命令被误拦"
    print("  4) 沙箱:危险拦截 + 安全/只读放行 OK")

    print("\n[OK] TOOLS+SAFETY SMOKE PASSED")


if __name__ == "__main__":
    main()
