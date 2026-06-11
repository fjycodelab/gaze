"""Dogfood:用 gaze 领读 gaze 自己的代码,观察真实表现/报错/质量。真调 LLM。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gaze.diff import file_as_diffset  # noqa: E402
from gaze.llm import llm_stats  # noqa: E402
from gaze.tools import start_flow_session, start_read_session  # noqa: E402


def on_event(ev) -> None:
    if ev.kind == "tool_call":
        print(f"    [tool] {ev.tool_name} {ev.short_input(70)}")
    elif ev.kind == "tool_result":
        first = (ev.text.strip().splitlines() or ["(empty)"])[0]
        print(f"    [<-] {first[:80]}")
    elif ev.kind in ("status", "error"):
        print(f"    [{ev.kind}] {ev.text}")


def banner(t: str) -> None:
    print("\n" + "=" * 64 + f"\n{t}\n" + "=" * 64)


def main() -> None:
    root = str(ROOT)

    banner("🗺 流程地图 · gaze/server/app.py")
    ds = file_as_diffset(root, "gaze/server/app.py")
    f = start_flow_session(ds, ds.all_hunks()[0].id)
    print("\n[首层]\n" + f.step("", on_event))

    banner("🔬 逐行细读 · gaze/agent/loop.py 第一步")
    ds2 = file_as_diffset(root, "gaze/agent/loop.py")
    r = start_read_session(ds2, ds2.all_hunks()[0].id)
    print("\n[第1步]\n" + r.step("", on_event))

    s = llm_stats()
    print(f"\n[stats] {s['calls']} calls, in {s['tok_in']} / out {s['tok_out']} tok, "
          f"cache_read {s.get('cache_read', 0)}")


if __name__ == "__main__":
    main()
