"""验证问题2:领读调用了别文件函数的代码时,agent 是否真用 find_definition 跨文件。真调 LLM。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gaze.diff import file_as_diffset  # noqa: E402
from gaze.tools import start_read_session  # noqa: E402

used: list[str] = []


def on_event(ev) -> None:
    if ev.kind == "tool_call":
        print(f"    TOOL: {ev.tool_name} {ev.short_input(60)}")
        used.append(ev.tool_name)


def main() -> None:
    # modes.py 调用了 GuidedSession / AgentTools / project_tree(都在别的文件)
    ds = file_as_diffset(str(ROOT), "gaze/tools/modes.py")
    s = start_read_session(ds, ds.all_hunks()[0].id)
    for i, msg in enumerate(["", "继续", "继续"]):
        print(f"\n步{i + 1}:", s.step(msg, on_event)[:70].replace("\n", " "))
    print(f"\n用到的工具: {sorted(set(used))}")
    print("find_definition 被用:", "find_definition" in used)


if __name__ == "__main__":
    main()
