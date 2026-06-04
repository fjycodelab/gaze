"""验证局部结构图(ast → LocalGraph → mermaid)。不调 LLM。用 gaze 自身代码测。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gaze.structure import analyze_local, to_mermaid  # noqa: E402


def main() -> None:
    # 用 modes.py(里面 triage 调用了 _load/_parse_triage_json 等,有调用关系)
    g = analyze_local(str(ROOT), "gaze/tools/modes.py", 1, 400)
    assert g is not None, "analyze_local 返回 None"
    print(f"note: {g.note}")
    print(f"nodes={len(g.nodes)} edges={len(g.edges)}")
    focus = [n.label for n in g.nodes if n.kind == "focus"]
    print(f"focus(改动函数)示例: {focus[:5]}")
    m = to_mermaid(g)
    assert "graph LR" in m, "mermaid 缺 graph 声明"
    assert "classDef focus" in m, "mermaid 缺样式"
    print("--- mermaid 片段 ---")
    print("\n".join(m.splitlines()[:8]))
    print("\n[OK] STRUCTURE SMOKE PASSED")


if __name__ == "__main__":
    main()
