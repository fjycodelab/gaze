"""验证流程地图档:首层流程格式(编号+反引号函数名) + 递归下钻一层。真调 LLM。"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gaze.diff import file_as_diffset  # noqa: E402
from gaze.tools import start_flow_session  # noqa: E402


def on_event(ev) -> None:
    if ev.kind == "tool_call":
        print(f"    TOOL: {ev.tool_name} {ev.short_input(60)}")


def main() -> None:
    ds = file_as_diffset(str(ROOT), "gaze/tools/modes.py")
    s = start_flow_session(ds, ds.all_hunks()[0].id)

    print("=== 第一层:triage/领读工厂的流程地图 ===")
    t1 = s.step("", on_event)
    print(t1)
    ticks = re.findall(r"`([A-Za-z_][\w.]*)`", t1)
    numbered = bool(re.search(r"^\s*\d+\.", t1, re.M))
    print(f"\n[检查] 反引号函数名 {len(ticks)} 个: {sorted(set(ticks))[:8]}")
    print(f"[检查] 有编号流程: {numbered}")
    assert ticks and numbered, "流程格式不符(缺反引号函数名或编号)"

    print("\n=== 递归下钻:讲解 run_agent 的流程 ===")
    t2 = s.step("请用同样的流程格式讲解 `run_agent` 的实现流程", on_event)
    print(t2)
    ticks2 = re.findall(r"`([A-Za-z_][\w.]*)`", t2)
    assert ticks2 and re.search(r"^\s*\d+\.", t2, re.M), "递归层格式不符"
    print(f"\n[OK] FLOW SMOKE PASSED | 下钻层函数名: {sorted(set(ticks2))[:8]}")


if __name__ == "__main__":
    main()
