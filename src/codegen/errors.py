"""C 模块的用户可见语义诊断。"""

from __future__ import annotations


class SemanticError(Exception):
    """mini-C 源程序的语义错误。

    ``str(exc)`` 就是团队统一格式的完整单行，不带末尾换行：

        [语义错误] line L, col C: 描述

    行、列来自 B 在带名字节点上提供的 1-based ``line`` / ``col``。
    C 只抛出异常，不打印也不退出进程；由 D 的 CLI 决定输出流和退出码。
    """

    def __init__(
        self,
        message: str,
        *,
        line: int,
        col: int | None = None,
        name: str | None = None,
    ) -> None:
        self.message = message
        self.line = line
        self.col = col
        self.name = name
        location = f"line {line}"
        if col is not None:
            location += f", col {col}"
        super().__init__(f"[语义错误] {location}: {message}")
