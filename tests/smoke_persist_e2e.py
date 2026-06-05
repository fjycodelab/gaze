"""端到端:含工具调用的会话 存档→模拟重启恢复→继续。真调 LLM。

验证最易出 bug 处:tool_use/tool_result 序列化成 dict 后,恢复的会话还能继续(配对正确)。
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gaze import store  # noqa: E402
from gaze.agent import AgentTools, GuidedSession  # noqa: E402
from gaze.diff import file_as_diffset  # noqa: E402
from gaze.tools import start_read_session  # noqa: E402


def on_event(ev) -> None:
    if ev.kind == "tool_call":
        print(f"    [tool] {ev.tool_name}")


def main() -> None:
    root = str(ROOT)
    ds = file_as_diffset(root, "gaze/store.py")
    hid = ds.all_hunks()[0].id

    print("=== 首步(可能含 read_file 工具) ===")
    sess = start_read_session(ds, hid)
    t1 = sess.step("", on_event)
    print("  首步:", t1[:80].replace("\n", " "))
    has_tool = any(
        isinstance(m.get("content"), list)
        and any(isinstance(b, dict) and b.get("type") == "tool_use" for b in m["content"])
        for m in sess.messages
    )
    print(f"  messages={len(sess.messages)}, 含 tool_use={has_tool}")

    key = store.make_key(root, "read", hid)
    store.save(key, sess.to_dict())

    print("\n=== 模拟 server 重启:从存档恢复 ===")
    saved = store.load(key)
    assert saved is not None
    s2 = GuidedSession.from_dict(saved, AgentTools(root))
    print(f"  恢复 messages={len(s2.messages)}")

    print("\n=== 用恢复的会话继续(验证 dict 化的 tool 配对仍被 API 接受) ===")
    t2 = s2.step("继续", on_event)
    print("  继续步:", t2[:80].replace("\n", " "))
    assert len(t2) > 20 and not t2.startswith("[错误]"), f"恢复后继续失败: {t2[:120]}"

    store.delete(key)
    print("\n[OK] 持久化「存档→重启恢复→继续」端到端通过"
          + ("（且验证了含工具会话的配对）" if has_tool else ""))


if __name__ == "__main__":
    main()
