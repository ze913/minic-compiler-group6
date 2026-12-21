"""mini-C 的语义动作：把预测分析器的归约结果拼成 AST。

背景：分析器本身是通用的（predictive_parser 不认识 mini-C），
但"某个产生式该拼出什么 AST 节点"是语言相关的 —— 这里就是 mini-C 的
那一套动作。换语言只需换一份 actions，分析器不动。

键是 (左部, 右部元组)，对应 **transform.prepare_ll1 改写后** 的产生式。
之所以按改写后的形态登记，是因为分析器跑的就是改写后的文法：
消左递归引入 AddExpr'/Term'（承载"一串 (运算符, 操作数)"），提左因子
引入 VarDecl'/IfStmt'/RelExpr'（承载"前缀后面的尾巴"）。这些尾巴不是
真实语法概念，动作里要把它们折回原节点 —— 见 _fold_left 和各处注释。

生产环境的做法是把动作写进文法文件（yacc 的 %{ %} 块）；本项目 mini-C
是唯一目标语言，直接写成 Python 表更直观，也让 C 拿到的 AST 结构
一眼可核对（见 tests/test_parsegen/test_minic_pipeline.py 的黄金样例）。
"""

from __future__ import annotations

from . import ast_nodes as A
from .grammar import Grammar


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def _identity(c):
    """单子节点透传：S -> Program、Statement -> VarDecl 这类只做归类的产生式。"""
    return c[0]


def _cons(c):
    """语句表右递归的拼接：StatementList -> Statement StatementList。"""
    return [c[0]] + c[1]


def _fold_left(c):
    """左结合运算符的折叠。

    改写后的 AddExpr' / Term' 返回的是 [(op, operand), ...]（右递归攒出来的
    尾巴），这里按左结合折成二叉树：1+2+3 → Binary(+, Binary(+,1,2), 3)，
    而不是 1+(2+3)。C 生成 IR 时的运算顺序靠这一步保证。
    """
    result = c[0]
    for op, operand in c[1]:
        result = A.binary(op, result, operand)
    return result


def _rel_tail(op):
    """RelExpr' -> < AddExpr 等 6 条的统一动作：返回 (运算符, 右操作数)。"""

    def action(c):
        return (op, c[1])

    return action


def _add_tail(op):
    """AddExpr' -> + Term AddExpr' 等：往尾巴列表头部记一对 (op, operand)。"""

    def action(c):
        return [(op, c[1])] + c[2]

    return action


def _term_tail(op):
    """Term' -> * Factor Term' 等：同上，乘除尾巴。"""

    def action(c):
        return [(op, c[1])] + c[2]

    return action


# ---------------------------------------------------------------------------
# 动作表
# ---------------------------------------------------------------------------

#: (左部, 右部元组) -> 语义动作。右部为空元组表示 ε 产生式。
MINIC_ACTIONS: dict[tuple[str, tuple[str, ...]], object] = {
    # ---- 程序骨架 ----
    ("S", ("Program",)): _identity,
    ("Program", ("StatementList",)): _identity,
    ("StatementList", ("Statement", "StatementList")): _cons,
    ("StatementList", ()): lambda c: [],

    # ---- 语句的 7 个归类产生式：结果直接透传 ----
    ("Statement", ("VarDecl",)): _identity,
    ("Statement", ("AssignStmt",)): _identity,
    ("Statement", ("IfStmt",)): _identity,
    ("Statement", ("WhileStmt",)): _identity,
    ("Statement", ("ReadStmt",)): _identity,
    ("Statement", ("WriteStmt",)): _identity,
    ("Statement", ("CompoundStmt",)): _identity,

    # ---- 变量声明：VarDecl' 携带"有没有初值" ----
    # 位置取 IDENT 的 line/col（不是关键字 int 的），语义报错要指到名字上。
    ("VarDecl", ("int", "IDENT", "VarDecl'")): lambda c: A.var_decl(
        c[1].lexeme, c[2], c[1].line, c[1].col
    ),
    ("VarDecl'", ("=", "Expr", ";")): lambda c: c[1],   # 有初值：尾部即表达式
    ("VarDecl'", (";",)): lambda c: None,               # 无初值

    # ---- 赋值 / 复合语句 ----
    ("AssignStmt", ("IDENT", "=", "Expr", ";")): lambda c: A.assign(
        c[0].lexeme, c[2], c[0].line, c[0].col
    ),
    ("CompoundStmt", ("{", "StatementList", "}")): lambda c: A.compound(c[1]),

    # ---- 条件分支：IfStmt' 携带"有没有 else 分支" ----
    # then/else 统一存语句列表（契约 2.2），单条语句也包成 1 元素列表。
    ("IfStmt", ("if", "(", "Expr", ")", "Statement", "IfStmt'")): lambda c: A.if_stmt(
        c[2], [c[4]], c[5]
    ),
    ("IfStmt'", ("else", "Statement")): lambda c: [c[1]],   # else 分支（列表）
    ("IfStmt'", ()): lambda c: None,                        # 无 else

    # ---- 循环 / 输入输出 ----
    ("WhileStmt", ("while", "(", "Expr", ")", "Statement")): lambda c: A.while_stmt(
        c[2], [c[4]]
    ),
    ("ReadStmt", ("read", "(", "IDENT", ")", ";")): lambda c: A.read(
        c[2].lexeme, c[2].line, c[2].col
    ),
    ("WriteStmt", ("write", "(", "Expr", ")", ";")): lambda c: A.write(c[2]),

    # ---- 表达式：Expr -> RelExpr 透传 ----
    ("Expr", ("RelExpr",)): _identity,

    # ---- 关系表达式：RelExpr' 携带"比较运算符和右操作数" ----
    # 无 RelExpr' 时（值为 None）说明只是个算术表达式，直接透传 AddExpr。
    ("RelExpr", ("AddExpr", "RelExpr'")): lambda c: (
        c[0] if c[1] is None else A.rel(c[1][0], c[0], c[1][1])
    ),
    ("RelExpr'", ("<", "AddExpr")): _rel_tail("<"),
    ("RelExpr'", (">", "AddExpr")): _rel_tail(">"),
    ("RelExpr'", ("==", "AddExpr")): _rel_tail("=="),
    ("RelExpr'", ("!=", "AddExpr")): _rel_tail("!="),
    ("RelExpr'", ("<=", "AddExpr")): _rel_tail("<="),
    ("RelExpr'", (">=", "AddExpr")): _rel_tail(">="),
    ("RelExpr'", ()): lambda c: None,

    # ---- 算术表达式：AddExpr'/Term' 携带"一串 (运算符, 操作数)" ----
    ("AddExpr", ("Term", "AddExpr'")): _fold_left,
    ("AddExpr'", ("+", "Term", "AddExpr'")): _add_tail("+"),
    ("AddExpr'", ("-", "Term", "AddExpr'")): _add_tail("-"),
    ("AddExpr'", ()): lambda c: [],
    ("Term", ("Factor", "Term'")): _fold_left,
    ("Term'", ("*", "Factor", "Term'")): _term_tail("*"),
    ("Term'", ("/", "Factor", "Term'")): _term_tail("/"),
    ("Term'", ()): lambda c: [],

    # ---- 因子：IDENT/NUMBER 的 Token 直接变叶子节点 ----
    ("Factor", ("IDENT",)): lambda c: A.id_node(
        c[0].lexeme, c[0].line, c[0].col
    ),
    ("Factor", ("NUMBER",)): lambda c: A.num(c[0].value),
    ("Factor", ("(", "Expr", ")")): lambda c: c[1],
}


def verify_minic_shape(grammar: Grammar) -> None:
    """断言改写后的文法形态和动作表对得上。

    动作表的键依赖 transform 的输出形态（哪些尾巴非终结符、右部符号序列）。
    transform 一旦改动，这里会先炸，而不是让分析器在运行时才报
    "缺语义动作"。测试里固定调用。
    """
    expected = set(MINIC_ACTIONS.keys())
    actual = {(p.lhs, p.rhs) for p in grammar.productions}
    missing = expected - actual
    extra = actual - expected
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"动作表有但文法没有：{sorted(missing)}")
        if extra:
            parts.append(f"文法有但动作表没有：{sorted(extra)}")
        raise AssertionError("transform 输出与 MINIC_ACTIONS 不匹配 —— " + "；".join(parts))
