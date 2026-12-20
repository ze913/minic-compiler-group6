"""符号表：按词法作用域分层的“变量名 → 绑定值”映射。

对应 Issue #17（C1 符号表）；#18 的语义检查复用同一作用域规则。

为什么要用栈：
    mini-C 允许在内层块里再次声明外层已有的变量名。查找时必须先找到
    最内层的声明；退出内层块后，这个名字又应当指向外层的声明。
    因此每个 ``Compound`` 使用独立的一层字典，进入压栈、退出弹栈。

代码生成时绑定的是 llvmlite alloca 指针；语义检查时只需要判断名字
是否存在，可绑定 ``None``。两侧共用这个栈，保证作用域规则一致。

本类只负责“保存和查找指针”这一基础操作：
    * 重名/未找到时抛出内部符号表异常，由 #18 的语义检查转换为
      ``SemanticError`` 并附上 AST 的 line/col；
    * 这里不拼用户可见的错误文本，也不了解 LLVM 指令或 AST 结构。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Generic, TypeVar

from llvmlite import ir

BoundValue = TypeVar("BoundValue")


class SymbolTableError(Exception):
    """符号表基础操作失败的内部基类，不属于公开的用户诊断接口。"""


class DuplicateSymbolError(SymbolTableError):
    """同一个作用域里已经声明过同名变量。"""

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(name)


class UndefinedSymbolError(SymbolTableError):
    """从最内层到最外层都找不到某个变量。"""

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(name)


class ScopeUnderflowError(SymbolTableError):
    """试图弹出程序最外层的基准作用域。"""


class SymbolTable(Generic[BoundValue]):
    """词法作用域的符号栈。

    初始化时已有一个基准作用域，对应整棵 ``Program``（顶层语句不在
    ``Compound`` 里，但也需要地方保存声明的变量）。
    """

    def __init__(self) -> None:
        # 每一层只保存当前块直接声明的名字；同名内层变量位于更靠后的字典。
        self._scopes: list[dict[str, BoundValue]] = [{}]

    @property
    def depth(self) -> int:
        """当前作用域层数，包含基准作用域，因此初始为 1。"""

        return len(self._scopes)

    def enter_scope(self) -> None:
        """进入一个 ``Compound``：压入全新的空作用域。"""

        self._scopes.append({})

    def leave_scope(self) -> None:
        """退出一个 ``Compound``：丢弃该层所有绑定。

        基准作用域永远保留；误弹基准层属于代码生成器自身的逻辑错误。
        """

        if len(self._scopes) == 1:
            raise ScopeUnderflowError("不能退出最外层作用域")
        self._scopes.pop()

    @contextmanager
    def scope(self) -> Iterator[None]:
        """``with symbols.scope(): ...`` 形式的成对进入/退出。

        ``finally`` 确保翻译块内语句抛异常时也会弹栈，内层绑定不会泄漏。
        """

        self.enter_scope()
        try:
            yield
        finally:
            self.leave_scope()

    def declare(self, name: str, value: BoundValue) -> None:
        """在当前最内层作用域登记 ``name -> value``。

        只检查当前层：即使外层同名，本层也允许声明并得到一条独立绑定。
        重复声明时保持原绑定不变，由调用方决定如何报告源码位置。
        代码生成传入 alloca 指针；语义检查传入 ``None`` 作为占位。
        """

        current = self._scopes[-1]
        if name in current:
            raise DuplicateSymbolError(name)
        current[name] = value

    def lookup(self, name: str) -> BoundValue:
        """从最内层向外查找并返回该名字绑定的值。"""

        for scope in reversed(self._scopes):
            if name in scope:
                return scope[name]
        raise UndefinedSymbolError(name)
