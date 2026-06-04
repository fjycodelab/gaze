"""代码语法高亮 —— 抽象接口 + Pygments 实现。

Highlighter 是接口,gaze 其余代码只依赖它;PygmentsHighlighter 是当前实现。
将来想换 tree-sitter / highlight.js,只需再写一个实现,不动调用方(不绑死)。
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class Highlighter(ABC):
    @abstractmethod
    def highlight_line(self, code: str, filename: str) -> str:
        """把一行代码高亮成行内 HTML(<span class=...>)。"""

    @abstractmethod
    def css(self) -> str:
        """高亮所需的 CSS(注入页面一次);作用域 .gaze-hl。"""


class PygmentsHighlighter(Highlighter):
    """基于 Pygments。逐行高亮(丢失跨行结构,但对 diff 显示足够),按文件名选语言。"""

    def __init__(self, style: str = "monokai") -> None:
        from pygments.formatters import HtmlFormatter

        self.style = style
        self._fmt = HtmlFormatter(style=style, nowrap=True)
        self._lexers: dict = {}

    def _lexer_for(self, filename: str):
        from pygments.lexers import get_lexer_for_filename
        from pygments.lexers.special import TextLexer
        from pygments.util import ClassNotFound

        key = filename.rsplit(".", 1)[-1] if "." in filename else filename
        if key not in self._lexers:
            try:
                self._lexers[key] = get_lexer_for_filename(filename, stripnl=False)
            except ClassNotFound:
                self._lexers[key] = TextLexer(stripnl=False)
        return self._lexers[key]

    def highlight_line(self, code: str, filename: str) -> str:
        if not code:
            return "&nbsp;"
        from pygments import highlight

        out = highlight(code, self._lexer_for(filename), self._fmt).rstrip("\n")
        return out or "&nbsp;"

    def css(self) -> str:
        from pygments.formatters import HtmlFormatter

        return HtmlFormatter(style=self.style).get_style_defs(".gaze-hl")


_default: "Highlighter | None" = None


def get_highlighter() -> Highlighter:
    global _default
    if _default is None:
        _default = PygmentsHighlighter()
    return _default
