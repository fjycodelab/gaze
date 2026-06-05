"""Dogfood:用 gaze 领读 gaze 自己的代码,观察真实表现/报错/质量。真调 LLM。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gaze.diff import file_as_diffset  # noqa: E402
from gaze.llm import llm_stats  # noqa: E402
from gaze.tools import start_global_session, start_read_session  # noqa: E402


def on_event(ev) -> None:
    if ev.kind == "tool_call":
        print(f"    [tool] {ev.tool_name} {ev.short_input(70)}")
    elif ev.kind == "tool_result":
        first = (ev.text.strip().splitlines() or ["(empty)"])[0]
        print(f"    [<-] {first[:80]}")
    elif ev.kind == "status":
        print(f"    [status] {ev.text}")
    elif ev.kind == "error":
        print(f"    [ERROR] {ev.text}")


def banner(t: str) -> None:
    print("\n" + "=" * 64 + f"\n{t}\n" + "=" * 64)


def main() -> None:
    root = str(ROOT)

    banner("🌍 全局机理导读 · gaze/server/app.py（看它能否讲清 gaze 项目地图 + 定位）")
    ds = file_as_diffset(root, "gaze/server/app.py")
    g = start_global_session(ds, ds.all_hunks()[0].id)
    print("\n[第1步·全貌]\n" + g.step("", on_event))
    print("\n[第2步·缩小]\n" + g.step("继续", on_event))

    banner("🔬 专注逐行 · gaze/agent/loop.py（看它能否逐行带读真实代码）")
    ds2 = file_as_diffset(root, "gaze/agent/loop.py")
    r = start_read_session(ds2, ds2.all_hunks()[0].id)
    print("\n[第1步]\n" + r.step("", on_event))

    s = llm_stats()
    print(f"\n[stats] {s['calls']} calls, in {s['tok_in']} / out {s['tok_out']} tok")
    print("\n[dogfood done] —— 观察上面：是否报错、一步一停是否生效、领读质量、项目地图是否准确")


if __name__ == "__main__":
    main()
