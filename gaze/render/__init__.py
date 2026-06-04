"""render —— 对「现成渲染工具」的抽象(不造轮子,但不绑死)。

理念(用户提的):能用现成工具就用,但通过统一接口调用,将来能换实现。
当前接了 Pygments 做语法高亮;只有一个实现 ≈ 暂时绑定,可接受。
"""

from .highlight import Highlighter, PygmentsHighlighter, get_highlighter

__all__ = ["Highlighter", "PygmentsHighlighter", "get_highlighter"]
