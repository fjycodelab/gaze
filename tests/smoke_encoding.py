"""验证中文路径不乱码(git core.quotepath=false)。建临时仓库带中文文件名测。"""
import os
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze.diff import file_as_diffset, get_git_diff, list_files, parse_unified_diff  # noqa: E402


def main() -> None:
    d = tempfile.mkdtemp(prefix="gaze_enc_")

    def git(*a: str) -> None:
        subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, encoding="utf-8")

    git("init")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    fp = os.path.join(d, "你好世界.py")
    with open(fp, "w", encoding="utf-8") as f:
        f.write("# 中文注释\ndef 函数():\n    return 1\n")
    git("add", "-A")
    git("commit", "-m", "init")
    with open(fp, "a", encoding="utf-8") as f:
        f.write("值 = 2  # 新增\n")

    fl = list_files(d)
    print("list_files:", fl)
    assert any("你好世界" in x for x in fl), "list_files 中文乱码!"

    text, _ = get_git_diff(d, "")
    assert "你好世界.py" in text, f"diff 路径中文乱码! 实际:\n{text[:200]}"
    ds = parse_unified_diff(text, repo_path=d)
    assert ds.files and "你好世界" in ds.files[0].path, "解析后路径乱码!"
    print("diff/parse 路径:", ds.files[0].path)

    dsf = file_as_diffset(d, "你好世界.py")
    h = dsf.all_hunks()[0]
    assert "你好世界" in h.file_path
    print("open-file:", h.file_path, "lines:", len(h.lines))

    print("\n[OK] ENCODING SMOKE PASSED")


if __name__ == "__main__":
    main()
