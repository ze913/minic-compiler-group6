"""mini-C 语义检查：按源码顺序遍历 AST，遇到首个语义错误即停止。

对应 Issue #18（C2）。本阶段只检查契约列出的两类错误：

    * 使用了从当前作用域栈中找不到的变量；
    * 同一个作用域内重复声明同名变量（嵌套块同名是合法遮蔽）。

检查与 IR 生成分开进行：这样即使某个语句节点的翻译要到 #19 才实现，
它内部的未声明变量也会在这里被完整检查。检查只消费 B 的 AST，不输出
LLVM 指令，也不打印诊断；公开的 ``generate_ir`` 在翻译前调用本 pass。
"""

from __future__ import annotations

from .errors import SemanticError
from .symbols import DuplicateSymbolError, SymbolTable, UndefinedSymbolError


class SemanticAnalyzer:
    """单次语义检查使用的遍历器；每次检查新建实例。"""

    def __init__(self) -> None:
        # 值只是是否存在的占位；此时还没有 alloca，真正的指针映射由
        # IRGenerator 的符号表在代码生成阶段建立。
        self.symbols: SymbolTable[None] = SymbolTable()

    def analyze(self, program: list[dict]) -> None:
        """检查整棵程序树；合法时正常返回，否则抛首个 ``SemanticError``。"""

        self._check_statements(program)

    # ------------------------------------------------------------------
    # 语句
    # ------------------------------------------------------------------

    def _check_statements(self, statements: list[dict]) -> None:
        for statement in statements:
            self._check_stmt(statement)

    def _check_stmt(self, node: dict) -> None:
        kind = node.get("node")

        if kind == "VarDecl":
            name = node["name"]
            try:
                self.symbols.declare(name, None)
            except DuplicateSymbolError:
                raise self._error(
                    node, f"重复声明的变量 '{name}'"
                ) from None
            # 声明先进入当前作用域，再检查初始化表达式。初始化里的引用
            # 因而可以看见刚声明的变量（例如 int y = y; 不是未声明）。
            init = node.get("init")
            if init is not None:
                self._check_expr(init)

        elif kind == "Assign":
            # 赋值目标在源码中位于右侧表达式之前，先检查目标。
            self._require_declared(node)
            self._check_expr(node["expr"])

        elif kind == "Read":
            self._require_declared(node)

        elif kind == "Write":
            self._check_expr(node["expr"])

        elif kind == "Compound":
            # 只由 Compound 引入新的词法作用域；退出（包括检查中途
            # 抛语义错误）时一定弹栈，绑定不能泄漏到外层。
            with self.symbols.scope():
                self._check_statements(node["stmts"])

        elif kind == "If":
            # 契约 2.2：then/else 已是语句列表；这里不再做 else 配对。
            self._check_expr(node["cond"])
            self._check_statements(node["then"])
            if node.get("else") is not None:
                self._check_statements(node["else"])

        elif kind == "While":
            self._check_expr(node["cond"])
            self._check_statements(node["body"])

        else:
            raise ValueError(f"语义检查遇到未知语句节点：{kind!r}")

    # ------------------------------------------------------------------
    # 表达式
    # ------------------------------------------------------------------

    def _check_expr(self, node: dict) -> None:
        kind = node.get("node")

        if kind == "Num":
            return
        if kind == "Id":
            self._require_declared(node)
            return
        if kind in ("Binary", "Rel"):
            # 按源码中从左到右的顺序检查，保证报告的是首个错误。
            self._check_expr(node["left"])
            self._check_expr(node["right"])
            return
        raise ValueError(f"语义检查遇到未知表达式节点：{kind!r}")

    def _require_declared(self, node: dict) -> None:
        """要求带名字的 AST 节点引用了一个当前可见的变量。"""

        name = node["name"]
        try:
            self.symbols.lookup(name)
        except UndefinedSymbolError:
            raise self._error(node, f"未声明的变量 '{name}'") from None

    @staticmethod
    def _error(node: dict, message: str) -> SemanticError:
        return SemanticError(
            message,
            line=node["line"],
            col=node["col"],
            name=node["name"],
        )


def analyze_program(program: list[dict]) -> None:
    """语义检查的函数式入口：合法返回 ``None``，否则抛 ``SemanticError``。"""

    SemanticAnalyzer().analyze(program)
