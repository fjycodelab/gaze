"""验证会话持久化:序列化 round-trip + 陈旧检测 + 列表。不调 LLM。"""
import os
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from gaze import store  # noqa: E402
from gaze.agent import AgentTools, GuidedSession  # noqa: E402


def main() -> None:
    d = tempfile.mkdtemp(prefix="gaze_persist_")

    def git(*a: str) -> None:
        subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, encoding="utf-8")

    git("init"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
    with open(os.path.join(d, "x.py"), "w", encoding="utf-8") as f:
        f.write("def foo():\n    return 1\n")
    git("add", "-A"); git("commit", "-m", "init")

    fp = store.fingerprint(d, "x.py")
    assert fp != "unknown", "fingerprint 应可计算"

    # 构造一个会话(手动填,不调 LLM),含 dict 化的 assistant content
    sess = GuidedSession("sys-prompt", "opening", AgentTools(d),
                         repo=d, phase="read", target="x.py::file", fingerprint=fp)
    sess.messages.append({"role": "assistant", "content": [{"type": "text", "text": "讲解第一步"}]})
    sess.steps.append({"role": "mentor", "text": "讲解第一步"})

    key = store.make_key(d, "read", "x.py::file")
    store.save(key, sess.to_dict())

    # round-trip:存→读→重建,内容应一致
    saved = store.load(key)
    assert saved is not None, "load 失败"
    s2 = GuidedSession.from_dict(saved, AgentTools(d))
    assert s2.messages == sess.messages, "messages round-trip 不一致"
    assert s2.steps == sess.steps, "steps round-trip 不一致"
    assert s2.fingerprint == fp
    print("  round-trip OK: messages/steps/fingerprint 一致")

    # 陈旧检测:改文件 → fingerprint 变
    with open(os.path.join(d, "x.py"), "a", encoding="utf-8") as f:
        f.write("# changed\n")
    assert store.fingerprint(d, "x.py") != fp, "改文件后 fingerprint 应变(陈旧应能检出)"
    print("  stale detect OK: 改文件后指纹变化")

    # 列表
    assert any(x["key"] == key for x in store.list_all()), "list_all 应含该会话"
    print("  list OK")

    store.delete(key)
    assert store.load(key) is None, "delete 后应读不到"
    print("  delete OK")

    print("\n[OK] PERSIST SMOKE PASSED")


if __name__ == "__main__":
    main()
