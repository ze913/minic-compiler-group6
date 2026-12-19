"""AST 节点定义、构造与 JSON 序列化。

对应 Issue #15（AST 节点设计）＋ 接口缺口 #1（AST 位置信息）。

== 接口契约（分工.md 2.2）原文要点 ==
    AST 用 JSON 可序列化的 dict 表示，每个节点含 "node" 字段标明类型。
    整棵程序树是一个语句列表（list）：Program = [Stmt, ...]

== 本模块的职责 ==
    1. 提供全部 11 种节点的构造函数（保证字段齐全、类型正确）
    2. 提供 JSON 序列化 / 反序列化（round-trip 是 #15 的验收项）
    3. 在「带名字」的节点上提供 line / col 位置信息

== 为什么加位置信息（响应 C 的接口缺口 #1）==
    C 的语义错误格式要求 "[语义错误] line L[, col C]: 描述"，
    但原契约的 AST 节点只有名字没有位置，C 无法知道变量出现在第几行。
    经与 C 对齐，约定：
      * 只在「带名字」的节点上加 line、col：
        VarDecl / Assign / Read / Id
      * line、col 是该节点「名字」Token 的起始位置，
        1-based，与 Token 契约（分工.md 2.1）的 line/col 口径完全一致
      * 其余节点（Binary/Rel/If/While/Write/Compound/Num）暂不加位置
        ——最小改动原则；若 C 后续需要，再走 Issue 流程补充，不私下加字段

== 关于「重复声明 vs 同名遮蔽」（接口缺口 #2）==
    本模块不决定语义，只保证结构：Compound 节点是作用域边界。
    C 的符号表把「同一作用域内重名」判为重复声明、
    「嵌套块内重名」判为合法遮蔽，AST 结构上完全支持这种区分。
    具体语义以团队 Issue 确认结论为准。

== 关于「未初始化语义」（接口缺口 #3）==
    VarDecl 的 init 字段为 None 表示 "int x;" 这种不带初值的声明。
    默认值语义由团队约定（建议：统一初始化为 0），本模块不擅自决定。
"""

from __future__ import annotations

import json
from typing import Any

# ---------------------------------------------------------------------------
# 常量：合法的运算符集合（与词法/语法规格对齐）
# ---------------------------------------------------------------------------

# 算术运算符（Binary 节点的 op 取值）
BINARY_OPS = frozenset({"+", "-", "*", "/"})

# 关系运算符（Rel 节点的 op 取值）
REL_OPS = frozenset({"<", ">", "==", "!=", "<=", ">="})


class AstError(ValueError):
    """AST 节点构造/校验失败。"""


# ---------------------------------------------------------------------------
# 节点构造函数
#
# 每个函数返回一个普通 dict——契约要求 AST 是 JSON 可序列化的 dict，
# 用 dict 而不是 dataclass/class 的原因：跨模块传参、json.dumps 落盘、
# 测试对拍都零成本，C 拿到后直接按 "node" 字段分发即可。
# ---------------------------------------------------------------------------


def _check_name(name: str) -> str:
    """名字字段必须是非空字符串。"""
    if not isinstance(name, str) or not name:
        raise AstError(f"name 必须是非空字符串，实际为 {name!r}")
    return name


def _check_pos(line: int, col: int) -> tuple[int, int]:
    """位置必须是 1-based 正整数（与 Token 契约 2.1 的 line/col 口径一致）。"""
    if not isinstance(line, int) or line < 1:
        raise AstError(f"line 必须是 ≥1 的整数，实际为 {line!r}")
    if not isinstance(col, int) or col < 1:
        raise AstError(f"col 必须是 ≥1 的整数，实际为 {col!r}")
    return line, col


def _check_expr(node: dict) -> dict:
    """表达式字段必须是 Expr 节点。"""
    if not isinstance(node, dict):
        raise AstError(f"表达式必须是 dict，实际为 {type(node).__name__}")
    if node.get("node") not in EXPR_TYPES:
        raise AstError(f"不是合法的 Expr 节点：{node.get('node')!r}")
    return node


def _check_stmts(stmts: list) -> list:
    """语句列表字段必须是 list[Stmt]。"""
    if not isinstance(stmts, list):
        raise AstError(f"语句列表必须是 list，实际为 {type(stmts).__name__}")
    for s in stmts:
        if not isinstance(s, dict) or s.get("node") not in STMT_TYPES:
            raise AstError(f"不是合法的 Stmt 节点：{s!r}")
    return stmts


# ---- 带名字的节点：必须带 line/col（C 的语义报错靠它们定位）----


def var_decl(name: str, init: dict | None, line: int, col: int) -> dict:
    """变量声明：int x;  或  int x = Expr;

    init 为 None 表示不带初值（"int x;"）。
    line/col 是名字 x 的位置，不是关键字 int 的位置——
    C 报「重复声明」时要指到名字上。
    """
    return {
        "node": "VarDecl",
        "name": _check_name(name),
        "init": init if init is None else _check_expr(init),
        "line": _check_pos(line, col)[0],
        "col": _check_pos(line, col)[1],
    }


def assign(name: str, expr: dict, line: int, col: int) -> dict:
    """赋值语句：name = Expr;

    line/col 是赋值目标 name 的位置。
    """
    return {
        "node": "Assign",
        "name": _check_name(name),
        "expr": _check_expr(expr),
        "line": _check_pos(line, col)[0],
        "col": _check_pos(line, col)[1],
    }


def read(name: str, line: int, col: int) -> dict:
    """输入语句：read( name );

    line/col 是 name 的位置。
    """
    return {
        "node": "Read",
        "name": _check_name(name),
        "line": _check_pos(line, col)[0],
        "col": _check_pos(line, col)[1],
    }


def id_node(name: str, line: int, col: int) -> dict:
    """标识符引用（表达式里的变量）。

    line/col 是该标识符的位置。
    C 报「未声明的变量 'x'」时用的就是这两个字段。
    """
    return {
        "node": "Id",
        "name": _check_name(name),
        "line": _check_pos(line, col)[0],
        "col": _check_pos(line, col)[1],
    }


# ---- 不带名字的节点：按最小改动原则不加位置 ----


def num(value: int) -> dict:
    """整型常数。"""
    if not isinstance(value, int):
        raise AstError(f"Num.value 必须是 int，实际为 {type(value).__name__}")
    return {"node": "Num", "value": value}


def binary(op: str, left: dict, right: dict) -> dict:
    """算术运算：left op right，op ∈ {+,-,*,/}。"""
    if op not in BINARY_OPS:
        raise AstError(f"Binary.op 必须是 {sorted(BINARY_OPS)} 之一，实际为 {op!r}")
    return {
        "node": "Binary",
        "op": op,
        "left": _check_expr(left),
        "right": _check_expr(right),
    }


def rel(op: str, left: dict, right: dict) -> dict:
    """关系运算：left op right，op ∈ {<,>,==,!=,<=,>=}。"""
    if op not in REL_OPS:
        raise AstError(f"Rel.op 必须是 {sorted(REL_OPS)} 之一，实际为 {op!r}")
    return {
        "node": "Rel",
        "op": op,
        "left": _check_expr(left),
        "right": _check_expr(right),
    }


def if_stmt(cond: dict, then: list, else_: list | None = None) -> dict:
    """条件分支：if (cond) then else else_。

    then / else_ 统一存「语句列表」（list）——哪怕只有一条语句也包成 list。
    原因：契约 2.2 规定 then/else/body 字段统一存语句列表，
    形状统一比省事重要，C 遍历时不用区分"单条还是多条"。
    else_ 为 None 表示没有 else 分支。
    """
    return {
        "node": "If",
        "cond": _check_expr(cond),
        "then": _check_stmts(then),
        "else": None if else_ is None else _check_stmts(else_),
    }


def while_stmt(cond: dict, body: list) -> dict:
    """循环：while (cond) body。"""
    return {
        "node": "While",
        "cond": _check_expr(cond),
        "body": _check_stmts(body),
    }


def write(expr: dict) -> dict:
    """输出语句：write(Expr)。"""
    return {"node": "Write", "expr": _check_expr(expr)}


def compound(stmts: list) -> dict:
    """复合语句（代码块）：{ stmts }。

    这是 C 的符号表做作用域压栈/弹栈的边界（接口缺口 #2：
    同一块内重名=重复声明，嵌套块内重名=合法遮蔽）。
    """
    return {"node": "Compound", "stmts": _check_stmts(stmts)}


# 节点类型集合（供校验/分发用）
STMT_TYPES = frozenset({"VarDecl", "Assign", "If", "While", "Read", "Write", "Compound"})
EXPR_TYPES = frozenset({"Binary", "Rel", "Id", "Num"})
ALL_TYPES = STMT_TYPES | EXPR_TYPES

# 带位置信息的节点类型（接口缺口 #1 的落点）
POSITIONED_TYPES = frozenset({"VarDecl", "Assign", "Read", "Id"})


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------


def validate(node: Any, *, expect: str | None = None) -> dict:
    """递归校验一个 AST 节点是否符合契约。

    expect 可选传 "Stmt" 或 "Expr"，额外约束节点类别。
    校验通过返回节点本身，失败抛 AstError。
    """
    if not isinstance(node, dict):
        raise AstError(f"节点必须是 dict，实际为 {type(node).__name__}")

    kind = node.get("node")
    if kind not in ALL_TYPES:
        raise AstError(f"未知节点类型：{kind!r}")

    if expect == "Stmt" and kind not in STMT_TYPES:
        raise AstError(f"期望 Stmt，实际是 {kind!r}")
    if expect == "Expr" and kind not in EXPR_TYPES:
        raise AstError(f"期望 Expr，实际是 {kind!r}")

    # 带位置的节点必须有 line/col（C 的报错依赖它，缺了就是接口违约）
    if kind in POSITIONED_TYPES:
        if "line" not in node or "col" not in node:
            raise AstError(f"{kind} 节点缺少 line/col 位置字段：{node}")
        _check_pos(node["line"], node["col"])

    # 按类型逐个检查字段
    if kind == "VarDecl":
        _check_name(node.get("name"))
        if node.get("init") is not None:
            _check_expr(node["init"])
    elif kind == "Assign":
        _check_name(node.get("name"))
        _check_expr(node.get("expr"))
    elif kind == "Read":
        _check_name(node.get("name"))
    elif kind == "Id":
        _check_name(node.get("name"))
    elif kind == "Num":
        if not isinstance(node.get("value"), int):
            raise AstError(f"Num.value 必须是 int：{node}")
    elif kind == "Binary":
        if node.get("op") not in BINARY_OPS:
            raise AstError(f"非法 Binary.op：{node.get('op')!r}")
        _check_expr(node.get("left"))
        _check_expr(node.get("right"))
    elif kind == "Rel":
        if node.get("op") not in REL_OPS:
            raise AstError(f"非法 Rel.op：{node.get('op')!r}")
        _check_expr(node.get("left"))
        _check_expr(node.get("right"))
    elif kind == "If":
        _check_expr(node.get("cond"))
        _check_stmts(node.get("then"))
        if node.get("else") is not None:
            _check_stmts(node["else"])
    elif kind == "While":
        _check_expr(node.get("cond"))
        _check_stmts(node.get("body"))
    elif kind == "Write":
        _check_expr(node.get("expr"))
    elif kind == "Compound":
        _check_stmts(node.get("stmts"))

    return node


def validate_program(program: Any) -> list:
    """校验整棵程序树 = 语句列表 list[Stmt]。"""
    return _check_stmts(program)


# ---------------------------------------------------------------------------
# JSON 序列化 / 反序列化（#15 验收：round-trip）
# ---------------------------------------------------------------------------


def to_json(node: Any, *, indent: int | None = 2) -> str:
    """AST → JSON 文本。默认缩进 2，方便人眼看（答辩展示用）。"""
    return json.dumps(node, ensure_ascii=False, indent=indent)


def from_json(text: str) -> Any:
    """JSON 文本 → AST，并递归校验。

    round-trip 保证：from_json(to_json(x)) == x
    （dict 里只有 str/int/None/list，json 往返是无损的）
    """
    data = json.loads(text)
    if isinstance(data, list):
        return validate_program(data)
    return validate(data)


def to_json_compact(node: Any) -> str:
    """紧凑单行 JSON（测试对拍、日志场景用）。"""
    return json.dumps(node, ensure_ascii=False, separators=(",", ":"))
