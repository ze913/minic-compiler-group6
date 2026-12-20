"""mini-C AST → LLVM IR：C1 的变量/作用域纵切片，以及 C2 的语义入口。

对应 Issue #17、#18。IR 部分目前只实现“变量声明 + 复合语句作用域”，
并提供后续 #19 全量翻译所需的最小入口：

    * ``Program`` 是一个语句列表，全部代码生成到零参数 ``i32 @main()``；
    * 支持 ``VarDecl`` / ``Compound``，以及初始化表达式所需的 ``Num``、``Id``；
    * 其他 AST 节点暂未实现，将在依赖它的后续 Issue 中逐个加入，不能把
      这里的 ``NotImplementedError`` 当作对用户的语义诊断。

变量统一采用 **llvmlite alloca + load/store**（不生成 phi）：
    * 每个声明在 ``main`` 的入口块得到一个 i32 栈槽；
    * 符号表记录变量名到 alloca 指针的映射，内层同名声明对应另一条 alloca；
    * 初始化在该声明所在的运行路径上 store，之后的读取从对应槽 load。
    入口块 alloca 是后面 D 用 mem2reg 等优化时的常规形态；本模块自身不做优化。

公开入口是 ``generate_ir``。内部先构造 ``llvmlite.ir.Module``，再解析为
``llvmlite.binding.ModuleRef``、调用 ``verify()`` 后才交给 D（C-D 接口规划）。
"""

from __future__ import annotations

from llvmlite import binding, ir

from .semantic import analyze_program
from .symbols import SymbolTable


class IRGenerator:
    """单次编译使用的生成器；每次 ``generate_ir`` 都新建一个实例。"""

    _STMT_EMITTERS = {
        "VarDecl": "_emit_var_decl",
        "Compound": "_emit_compound",
    }
    _EXPR_EMITTERS = {
        "Num": "_emit_num",
        "Id": "_emit_id",
    }

    def __init__(self) -> None:
        self.module = ir.Module(name="miniC")
        self.i32 = ir.IntType(32)
        self.symbols: SymbolTable[ir.AllocaInstr] = SymbolTable()

        self.main = ir.Function(
            self.module,
            ir.FunctionType(self.i32, []),
            name="main",
        )
        self.entry_block = self.main.append_basic_block(name="entry")
        self.start_block = self.main.append_basic_block(name="start")
        # 两个 builder 分工：entry_builder 只向入口块追加 alloca；
        # builder 始终位于当前运行路径的基本块，负责 store/load。
        self.entry_builder = ir.IRBuilder(self.entry_block)
        self.builder = ir.IRBuilder(self.start_block)

    def generate(self, program: list[dict]) -> ir.Module:
        """翻译一份 AST，返回尚未解析的 llvmlite 内存模块。"""

        self._emit_statements(program)
        self.builder.ret(ir.Constant(self.i32, 0))
        # 最后才封口入口块：此时所有声明已完成登记，所有 alloca 都排在
        # entry 的尾部，且 entry 只有 alloca 和这一条跳到 start 的指令。
        self.entry_builder.branch(self.start_block)
        return self.module

    # ------------------------------------------------------------------
    # 语句与作用域
    # ------------------------------------------------------------------

    def _emit_statements(self, statements: list[dict]) -> None:
        for statement in statements:
            self._emit_stmt(statement)

    def _emit_stmt(self, node: dict) -> None:
        kind = node.get("node")
        method_name = self._STMT_EMITTERS.get(kind)
        if method_name is None:
            raise NotImplementedError(
                f"当前只实现 #17 的变量声明与复合语句，尚不支持语句节点 {kind!r}"
            )
        getattr(self, method_name)(node)

    def _emit_compound(self, node: dict) -> None:
        """进入代码块时压栈，离开（包括中途异常）时弹栈。"""

        with self.symbols.scope():
            self._emit_statements(node["stmts"])

    def _emit_var_decl(self, node: dict) -> None:
        """创建独立栈槽，在当前作用域登记，然后按需执行初始化。"""

        name = node["name"]
        slot = self.entry_builder.alloca(self.i32, name=f"{name}.addr")
        # declare 只检查当前层；外层同名绑定留在更低层，不受影响。
        self.symbols.declare(name, slot)
        init = node.get("init")
        if init is not None:
            self.builder.store(self._emit_expr(init), slot)

    # ------------------------------------------------------------------
    # 表达式（当前只含变量声明初始化所需的最小子集）
    # ------------------------------------------------------------------

    def _emit_expr(self, node: dict):
        kind = node.get("node")
        method_name = self._EXPR_EMITTERS.get(kind)
        if method_name is None:
            raise NotImplementedError(
                f"当前只实现 #17 初始化所需的 Num/Id，尚不支持表达式节点 {kind!r}"
            )
        return getattr(self, method_name)(node)

    def _emit_num(self, node: dict):
        return ir.Constant(self.i32, node["value"])

    def _emit_id(self, node: dict):
        slot = self.symbols.lookup(node["name"])
        return self.builder.load(slot)


def generate_ir(ast: list[dict]) -> binding.ModuleRef:
    """C 的公开入口：AST → 语义检查 → 已通过 LLVM 验证的模块。

    每次调用都新建独立的 ``IRGenerator``，因此模块、符号表、变量槽和
    块名计数器不在两次编译之间共享。返回的 ``ModuleRef`` 的文本表示
    ``str(mod)`` 是纯 LLVM IR，D 可以保存它作为未优化 IR 或再做优化。

    若 AST 含未声明变量或同作用域重复声明，在产生 IR 前按源码顺序抛出
    首个 :class:`SemanticError`。尚未实现的语句/表达式的合法程序，在语义
    检查通过后仍会以 ``NotImplementedError`` 表示 #19 的翻译还没接入。
    """

    analyze_program(ast)
    raw_module = IRGenerator().generate(ast)
    module_ref = binding.parse_assembly(str(raw_module))
    module_ref.verify()
    return module_ref
