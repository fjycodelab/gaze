"""structure —— 代码结构关系(局部)。

用 Python 标准库 ast 提取「当前 diff 牵动的函数关系」:这个 hunk 落在哪个函数、
它调用了谁、本文件里谁又调用了它。再转成 mermaid 图给 UI(NiceGUI 内置)渲染。

先支持 Python(ast);多语言后续可换 tree-sitter(同一 analyze_local 接口,不绑死)。
"""

from .analyzer import (
    GraphEdge, GraphNode, LocalGraph, analyze_local, file_symbols,
    find_def_structured, project_tree, to_mermaid,
)

__all__ = [
    "GraphNode", "GraphEdge", "LocalGraph",
    "analyze_local", "to_mermaid", "project_tree", "file_symbols",
    "find_def_structured",
]
