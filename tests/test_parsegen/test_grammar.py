"""Issue #8 验收测试：文法输入格式设计 & miniC.g。

验收标准（issue 原文）：
    "CFG 文本格式（如 AddExpr -> AddExpr + Term）；产出 mini-C 完整文法文件。
     验收：可表达 PDF 附录全部 37 条规则。"
"""

from pathlib import Path

import pytest

from src.parsegen.grammar import Grammar, GrammarError, Production

# 仓库根目录下的 rules/minic.g（用绝对路径，测试不依赖运行时工作目录）
MINIC_G = Path(__file__).resolve().parents[2] / "rules" / "minic.g"


# ---------- 基本解析能力 ----------


def test_parse_simple_production():
    g = Grammar.from_text("S -> a b")
    assert len(g.productions) == 1
    assert g.productions[0] == Production("S", ("a", "b"))
    assert g.start == "S"


def test_parse_alternatives_split_by_bar():
    g = Grammar.from_text("A -> x | y z | eps")
    assert len(g.productions) == 3
    assert g.productions[0].rhs == ("x",)
    assert g.productions[1].rhs == ("y", "z")
    assert g.productions[2].is_epsilon  # eps 解析成空元组


def test_epsilon_marker_variants():
    for marker in ("eps", "ε"):
        g = Grammar.from_text(f"A -> {marker}")
        assert g.productions[0].is_epsilon, f"标记 {marker!r} 应解析为空产生式"


def test_comments_and_blank_lines_ignored():
    text = """
    # 这是注释
    S -> a

    # 另一条注释
    A -> b
    """
    g = Grammar.from_text(text)
    assert len(g.productions) == 2


def test_start_symbol_is_first_lhs():
    g = Grammar.from_text("X -> a\nY -> b")
    assert g.start == "X"


def test_nonterminal_and_terminal_classification():
    # A 在左部出现 => 非终结符；b、c 只在右部 => 终结符
    g = Grammar.from_text("A -> b A | c")
    assert g.nonterminals == {"A"}
    assert g.terminals == {"b", "c"}


# ---------- 格式错误必须报错 ----------


def test_missing_arrow_raises():
    with pytest.raises(GrammarError):
        Grammar.from_text("A b c")


def test_two_arrows_raises():
    # "A -> B -> C" 是非法行（左部/右部不唯一）
    with pytest.raises(GrammarError):
        Grammar.from_text("A -> B -> C")


def test_empty_alternative_raises():
    # "A -> | b" 这种空候选必须显式写 eps，不许偷懒
    with pytest.raises(GrammarError):
        Grammar.from_text("A -> | b")


def test_eps_mixed_with_symbols_raises():
    # eps 不能和别的符号混写
    with pytest.raises(GrammarError):
        Grammar.from_text("A -> b eps")


def test_multi_symbol_lhs_raises():
    # 左部必须是单个符号（0 型文法不在范围内）
    with pytest.raises(GrammarError):
        Grammar.from_text("A B -> c")


def test_empty_file_raises():
    with pytest.raises(GrammarError):
        Grammar.from_text("# 只有注释\n")


# ---------- miniC.g 本体的验收 ----------


def test_minic_g_exists():
    assert MINIC_G.is_file(), f"找不到 {MINIC_G}"


def test_minic_g_has_37_productions():
    """PDF 附录共 37 条产生式，一条不能少。"""
    g = Grammar.from_file(MINIC_G)
    assert len(g.productions) == 37, f"实际 {len(g.productions)} 条"


def test_minic_g_start_symbol():
    g = Grammar.from_file(MINIC_G)
    assert g.start == "S"


def test_minic_g_nonterminals():
    """PDF 附录里出现的全部非终结符（14 个）。"""
    g = Grammar.from_file(MINIC_G)
    expected = {
        "S", "Program", "StatementList", "Statement",
        "VarDecl", "AssignStmt", "CompoundStmt", "IfStmt",
        "WhileStmt", "ReadStmt", "WriteStmt",
        "Expr", "RelExpr", "AddExpr", "Term", "Factor",
    }
    assert g.nonterminals == expected


def test_minic_g_terminals():
    """终结符 = 只在右部出现、且不在左部出现的符号。

    注意一个容易搞错的点：词法规格里 ','（逗号）是合法 Token
    （"赋值与界符"那一行），但 PDF 的 37 条产生式里没有任何一条用到它
    —— mini-C 不支持 "int a, b;" 这种逗号分隔的声明。
    所以逗号不属于这套 CFG 的终结符集合 V_T：词法认识它，但语法用不到它，
    源码里出现逗号会被语法分析器报错（这是符合 PDF 定义的正确行为）。
    """
    g = Grammar.from_file(MINIC_G)
    expected = {
        # 关键字
        "int", "if", "else", "while", "read", "write",
        # 词法 Token
        "IDENT", "NUMBER",
        # 算术运算符
        "+", "-", "*", "/",
        # 关系运算符（注意 == != <= >= 是完整符号，不能拆开）
        "<", ">", "==", "!=", "<=", ">=",
        # 赋值与界符（逗号 ',' 不在任何产生式里出现，故不在 V_T 中）
        "=", ";", "(", ")", "{", "}",
    }
    assert g.terminals == expected


def test_minic_g_key_productions():
    """抽查几条关键产生式，确认符号切分正确。"""
    g = Grammar.from_file(MINIC_G)

    # 语句表：StatementList -> Statement StatementList | eps（两条）
    sl = g.productions_of("StatementList")
    assert len(sl) == 2
    assert sl[0].rhs == ("Statement", "StatementList")
    assert sl[1].is_epsilon

    # 变量声明两条候选
    vd = g.productions_of("VarDecl")
    assert len(vd) == 2
    assert vd[0].rhs == ("int", "IDENT", ";")
    assert vd[1].rhs == ("int", "IDENT", "=", "Expr", ";")

    # 关系表达式 7 条候选（6 个比较 + 1 个直通）
    re_ = g.productions_of("RelExpr")
    assert len(re_) == 7

    # 比较运算符必须是完整符号：== 不能被拆成 = =
    assert Production("RelExpr", ("AddExpr", "==", "AddExpr")) in re_
    assert Production("RelExpr", ("AddExpr", "<=", "AddExpr")) in re_


def test_minic_g_left_recursive_productions_present():
    """mini-C 原文法确实含直接左递归（AddExpr / Term），这是 Issue #9 的输入。"""
    g = Grammar.from_file(MINIC_G)
    lr = [p for p in g.productions if p.starts_with_lhs]
    lhs_set = {p.lhs for p in lr}
    assert lhs_set == {"AddExpr", "Term"}
    # AddExpr -> AddExpr + Term / AddExpr - Term 两条
    # Term    -> Term * Factor / Term / Factor    两条
    assert len(lr) == 4


# ---------- Production 自身的小工具 ----------


def test_production_str_shows_eps():
    assert str(Production("A", ())) == "A -> eps"
    assert str(Production("A", ("b", "c"))) == "A -> b c"


def test_production_starts_with_lhs():
    assert Production("A", ("A", "b")).starts_with_lhs
    assert not Production("A", ("b",)).starts_with_lhs
    assert not Production("A", ()).starts_with_lhs      # ε 不算左递归
    assert not Production("A", ("b", "A")).starts_with_lhs  # A 不在开头
