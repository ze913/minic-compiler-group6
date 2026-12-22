"""mini-C AST → LLVM IR 代码生成（成员 C，Issue #17–#19）。

公开入口 ``generate_ir`` 先做 #18 的语义检查，再把全部 11 种 AST 节点
翻译成 LLVM IR，最后解析并验证为 ``llvmlite.binding.ModuleRef``。

变量表示：采用 **alloca + load/store，不手写 phi**。
    * 每个变量声明在 ``main`` 入口块（entry）分配一个 ``i32`` 栈槽；
    * 符号表记录“变量名 → 该 alloca 指针”，同名遮蔽对应不同栈槽；
    * 声明处按需求值并用 store 写槽（无初值声明按团队口径 store 0），
      Id 用 load 读槽，赋值用 store 写槽；
    * 入口块的 alloca 便于 D 后续用 mem2reg 等 pass 提升，本模块自身不优化。

表达式结果统一为 i32：
    * 算术直接产生 i32（加/减/乘/有符号除）；
    * 每条除法在 sdiv 前检查除数是否为 0；为零时直接让 main 返回保留
      状态码（Issue #49），非零才执行 sdiv；
    * Rel 的 ``icmp`` 先得到 i1，再 ``zext`` 为 i32 的 0/1，因此比较结果
      可以初始化变量、赋值或传给 write；
    * if/while 的条件用 ``icmp ne i32 值, 0`` 转成 i1 后交给 ``cbr``。

运行库约定（与 D 的接口规划）：零参数 ``i32 @main()`` 正常返回 0；
write 调 ``printf("%d\\n", value)``，read 调 ``scanf("%d", &slot)``。
外部函数和格式串只在源码实际用到时才加入模块。
"""

from __future__ import annotations

from llvmlite import binding, ir

from .errors import DIVIDE_BY_ZERO_EXIT_CODE
from .semantic import analyze_program
from .symbols import SymbolTable


class IRGenerator:
    """单次编译使用的生成器；每次 ``generate_ir`` 都新建一个实例。"""

    _STMT_EMITTERS = {
        "VarDecl": "_emit_var_decl",
        "Assign": "_emit_assign",
        "If": "_emit_if",
        "While": "_emit_while",
        "Read": "_emit_read",
        "Write": "_emit_write",
        "Compound": "_emit_compound",
    }
    _EXPR_EMITTERS = {
        "Binary": "_emit_binary",
        "Rel": "_emit_rel",
        "Id": "_emit_id",
        "Num": "_emit_num",
    }
    _BINARY_INSTRUCTIONS = {
        "+": "add",
        "-": "sub",
        "*": "mul",
        "/": "sdiv",
    }
    # 仅用于校验 AST 运算符并记录其预期的 LLVM 谓词；llvmlite 的
    # ``icmp_signed`` 接收的是 AST 中的比较符，会按版本自动补 s 前缀
    # （< → slt、> → sgt、<= → sle、>= → sge；==、!= 不带符号前缀）。
    _REL_PREDICATES = {
        "<": "slt",
        ">": "sgt",
        "==": "eq",
        "!=": "ne",
        "<=": "sle",
        ">=": "sge",
    }

    def __init__(self) -> None:
        self.module = ir.Module(name="miniC")
        self.i8 = ir.IntType(8)
        self.i32 = ir.IntType(32)
        self.i8_ptr = self.i8.as_pointer()
        self.symbols: SymbolTable[ir.AllocaInstr] = SymbolTable()

        self.main = ir.Function(
            self.module,
            ir.FunctionType(self.i32, []),
            name="main",
        )
        self.entry_block = self.main.append_basic_block(name="entry")
        self.start_block = self.main.append_basic_block(name="start")
        # 两个 builder 分工：entry_builder 只向入口块追加 alloca；
        # builder 始终位于当前运行路径的基本块，负责其余指令。
        self.entry_builder = ir.IRBuilder(self.entry_block)
        self.builder = ir.IRBuilder(self.start_block)

        self._block_index = 0
        self._printf: ir.Function | None = None
        self._scanf: ir.Function | None = None
        self._write_format: ir.GlobalVariable | None = None
        self._read_format: ir.GlobalVariable | None = None

    def generate(self, program: list[dict]) -> ir.Module:
        """翻译一份 AST，返回尚未解析的 llvmlite 内存模块。"""

        self._emit_statements(program)
        self.builder.ret(self._const(0))
        # 最后才封口入口块：此时所有声明已完成登记，所有 alloca 都排在
        # entry 尾部，且 entry 只有 alloca 和这一条跳到 start 的指令。
        self.entry_builder.branch(self.start_block)
        return self.module

    def _const(self, value: int) -> ir.Constant:
        return ir.Constant(self.i32, value)

    def _new_block(self, prefix: str) -> ir.Block:
        """为 if/while 创建一个名字唯一、尚不定位的基本块。"""

        index = self._block_index
        self._block_index += 1
        return self.main.append_basic_block(name=f"{prefix}.{index}")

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
            raise ValueError(f"未知语句节点：{kind!r}")
        getattr(self, method_name)(node)

    def _emit_compound(self, node: dict) -> None:
        """进入代码块时压栈，离开（包括中途异常）时弹栈。"""

        with self.symbols.scope():
            self._emit_statements(node["stmts"])

    def _emit_var_decl(self, node: dict) -> None:
        """创建独立入口栈槽，登记到当前作用域并完成初始化。

        ``init is None``（源码 ``int x;``）按团队确认的 #36 口径统一
        ``store i32 0``；有初始化表达式时只存表达式的结果，不重复清零。
        """

        name = node["name"]
        slot = self.entry_builder.alloca(self.i32, name=f"{name}.addr")
        # declare 只检查当前层；外层同名绑定留在更低层，不受影响。
        self.symbols.declare(name, slot)
        init = node.get("init")
        value = self._const(0) if init is None else self._emit_expr(init)
        self.builder.store(value, slot)

    def _emit_assign(self, node: dict) -> None:
        slot = self.symbols.lookup(node["name"])
        value = self._emit_expr(node["expr"])
        self.builder.store(value, slot)

    def _emit_if(self, node: dict) -> None:
        """条件分支：then / else 各自成块，最后汇合到 merge。

        没有任何基本块使用 phi；跨分支存在的变量都在入口 alloca 中，
        分支内只做 store，汇合后按需 load，因此不需要维护入边 phi 列表。
        """

        condition = self._emit_condition(node["cond"])
        then_block = self._new_block("if.then")
        else_block = self._new_block("if.else") if node.get("else") is not None else None
        merge_block = self._new_block("if.end")
        self.builder.cbranch(condition, then_block, else_block or merge_block)

        self.builder.position_at_end(then_block)
        self._emit_statements(node["then"])
        if not self.builder.block.is_terminated:
            self.builder.branch(merge_block)

        if else_block is not None:
            self.builder.position_at_end(else_block)
            self._emit_statements(node["else"])
            if not self.builder.block.is_terminated:
                self.builder.branch(merge_block)

        # 无论从哪条路径到达，后续语句都生成在 merge 块中。
        self.builder.position_at_end(merge_block)

    def _emit_while(self, node: dict) -> None:
        """循环：cond 每次重新求值；body 结束回边到 cond，假则去 exit。"""

        condition_block = self._new_block("while.cond")
        body_block = self._new_block("while.body")
        exit_block = self._new_block("while.exit")
        self.builder.branch(condition_block)

        self.builder.position_at_end(condition_block)
        condition = self._emit_condition(node["cond"])
        self.builder.cbranch(condition, body_block, exit_block)

        self.builder.position_at_end(body_block)
        self._emit_statements(node["body"])
        if not self.builder.block.is_terminated:
            self.builder.branch(condition_block)

        self.builder.position_at_end(exit_block)

    def _emit_condition(self, node: dict) -> ir.Value:
        """求值 i32 条件并转为 i1：非零为真，零为假。"""

        value = self._emit_expr(node)
        return self.builder.icmp_signed("!=", value, self._const(0))

    # ------------------------------------------------------------------
    # 表达式（全部返回 i32）
    # ------------------------------------------------------------------

    def _emit_expr(self, node: dict) -> ir.Value:
        kind = node.get("node")
        method_name = self._EXPR_EMITTERS.get(kind)
        if method_name is None:
            raise ValueError(f"未知表达式节点：{kind!r}")
        return getattr(self, method_name)(node)

    def _emit_num(self, node: dict) -> ir.Constant:
        return self._const(node["value"])

    def _emit_id(self, node: dict) -> ir.LoadInstr:
        slot = self.symbols.lookup(node["name"])
        return self.builder.load(slot)

    def _emit_binary(self, node: dict) -> ir.Value:
        op = node["op"]
        instruction = self._BINARY_INSTRUCTIONS.get(op)
        if instruction is None:
            raise ValueError(f"未知算术运算符：{op!r}")
        # 先左后右：既是源码求值顺序，也让报错/IR 顺序与源码一致。
        left = self._emit_expr(node["left"])
        right = self._emit_expr(node["right"])
        # 使用 LLVM 的普通 add/sub/mul 与有符号 sdiv；不附加 nsw/nuw，
        # 除法还必须先检查除数是否为 0，避免执行未定义的 sdiv（Issue #49）。
        if op == "/":
            return self._emit_checked_sdiv(left, right)
        return getattr(self.builder, instruction)(left, right)

    def _emit_checked_sdiv(self, left: ir.Value, right: ir.Value) -> ir.Value:
        """先判断除数是否为 0，仅非零路径执行 sdiv，除零时让 main 返回错误码。

        控制流如下::

            当前块: %is_zero = icmp eq i32 %right, 0
                    br i1 %is_zero, label %div.zero.N, label %div.ok.N

            div.zero.N: ret i32 DIVIDE_BY_ZERO_EXIT_CODE   ; 不执行 sdiv
            div.ok.N:   %quotient = sdiv i32 %left, %right ; 安全路径

        ``right`` 是已经求值完成的 i32，只计算一次，不会重复求值副作用。
        错误块直接 return 是安全的：mini-C 的全部代码都在 main 内，且错误块
        无后继；后续表达式/语句都在 ok 块继续生成。D 的 CLI 将保留码转为
        用户可见的运行时诊断并返回 1（正常程序仍只有 ret i32 0）。
        """

        is_zero = self.builder.icmp_signed("==", right, self._const(0))
        ok_block = self._new_block("div.ok")
        zero_block = self._new_block("div.zero")
        # 真（除数为零）→ 错误块；假 → 正常计算块。
        self.builder.cbranch(is_zero, zero_block, ok_block)
        # 错误块不能执行 sdiv，而是直接结束 main，返回保留状态码。
        self.builder.position_at_end(zero_block)
        self.builder.ret(self._const(DIVIDE_BY_ZERO_EXIT_CODE))
        # 只有非零除数才会到达这里，因此 sdiv 不会因零除数为未定义。
        self.builder.position_at_end(ok_block)
        return self.builder.sdiv(left, right)

    def _emit_rel(self, node: dict) -> ir.Value:
        op = node["op"]
        if op not in self._REL_PREDICATES:
            raise ValueError(f"未知关系运算符：{op!r}")
        left = self._emit_expr(node["left"])
        right = self._emit_expr(node["right"])
        compared = self.builder.icmp_signed(op, left, right)  # i1
        # 语言没有 bool 类型：比较结果作为 i32 的 0/1 参与后续赋值/输出。
        return self.builder.zext(compared, self.i32)

    # ------------------------------------------------------------------
    # 运行库调用（只在用到 read/write 时向模块加入相应声明）
    # ------------------------------------------------------------------

    def _make_format(self, name: str, data: bytes) -> ir.GlobalVariable:
        array_type = ir.ArrayType(self.i8, len(data))
        fmt = ir.GlobalVariable(self.module, array_type, name=name)
        fmt.linkage = "internal"
        fmt.global_constant = True
        fmt.initializer = ir.Constant(array_type, bytearray(data))
        return fmt

    def _format_pointer(self, fmt: ir.GlobalVariable) -> ir.Value:
        zero = self._const(0)
        return self.builder.gep(fmt, [zero, zero], inbounds=True)

    def _get_printf(self) -> tuple[ir.Function, ir.GlobalVariable]:
        if self._printf is None:
            function_type = ir.FunctionType(
                self.i32, [self.i8_ptr], var_arg=True
            )
            self._printf = ir.Function(self.module, function_type, name="printf")
            self._write_format = self._make_format("fmt.write", b"%d\n\x00")
        assert self._write_format is not None
        return self._printf, self._write_format

    def _get_scanf(self) -> tuple[ir.Function, ir.GlobalVariable]:
        if self._scanf is None:
            function_type = ir.FunctionType(
                self.i32, [self.i8_ptr], var_arg=True
            )
            self._scanf = ir.Function(self.module, function_type, name="scanf")
            self._read_format = self._make_format("fmt.read", b"%d\x00")
        assert self._read_format is not None
        return self._scanf, self._read_format

    def _emit_write(self, node: dict) -> None:
        value = self._emit_expr(node["expr"])
        printf, fmt = self._get_printf()
        fmt_pointer = self._format_pointer(fmt)
        # 每次 write 恰好一个带符号十进制整数及一个换行；返回的 i32 忽略。
        self.builder.call(printf, [fmt_pointer, value])

    def _emit_read(self, node: dict) -> None:
        slot = self.symbols.lookup(node["name"])
        scanf, fmt = self._get_scanf()
        fmt_pointer = self._format_pointer(fmt)
        # 传变量的 alloca 地址让 scanf 写入；不检查返回值、不打印提示。
        self.builder.call(scanf, [fmt_pointer, slot])


def generate_ir(ast: list[dict]) -> binding.ModuleRef:
    """C 的公开入口：AST → 语义检查 → 全量 IR 翻译 → 已验证的模块。

    每次调用都新建独立的 ``IRGenerator``，因此模块、符号表、变量槽和
    块名计数器不在两次编译之间共享。返回的 ``ModuleRef`` 的文本表示
    ``str(mod)`` 是纯 LLVM IR，D 可以保存它作为未优化 IR 或再做优化。

    若 AST 含未声明变量或同作用域重复声明，在产生 IR 前按源码顺序抛出
    首个 :class:`SemanticError`；语义合法时返回已通过 ``verify()`` 的模块。
    """

    analyze_program(ast)
    raw_module = IRGenerator().generate(ast)
    module_ref = binding.parse_assembly(str(raw_module))
    module_ref.verify()
    return module_ref
