"""Issue #12 验收测试：LL(1) 分析表构造 + 冲突检测。

验收标准（issue 原文）：
    "minic.g 建表无冲突；构造人为冲突文法，断言报错并指出冲突位置"
"""

import pytest

from src.parsegen.first_follow import compute_first_follow
from src.parsegen.grammar import Grammar
from src.parsegen.ll1_table import LL1Conflict, build_ll1_table
from src.parsegen.transform import prepare_ll1


# ---------- 课本 G[E] 的表（课件例 4-18）----------


def _g_e() -> Grammar:
    return Grammar.from_text(
        """
        E  -> T E'
        E' -> + T E' | eps
        T  -> F T'
        T' -> * F T' | eps
        F  -> ( E ) | i
        """
    )


def test_g_e_table_matches_textbook():
    """逐格核对课件例 4-18 的表。"""
    g = _g_e()
    table = build_ll1_table(g)
    m = table.lookup

    assert str(m("E", "(")) == "E -> T E'"
    assert str(m("E", "i")) == "E -> T E'"
    assert m("E", ")") is None
    assert m("E", "+") is None

    assert str(m("E'", "+")) == "E' -> + T E'"
    assert m("E'", ")").rhs == ()
    assert m("E'", "#").rhs == ()
    assert m("E'", "i") is None

    assert str(m("T", "(")) == "T -> F T'"
    assert str(m("T", "i")) == "T -> F T'"

    assert str(m("T'", "*")) == "T' -> * F T'"
    assert m("T'", "+").rhs == ()
    assert m("T'", ")").rhs == ()
    assert m("T'", "#").rhs == ()

    assert str(m("F", "(")) == "F -> ( E )"
    assert str(m("F", "i")) == "F -> i"

    # G[E] 本身无任何冲突（连悬挂 else 那种也没有）
    assert table.resolved == []


def test_g_e_is_ll1():
    """G[E] 建表成功即 LL(1)（课件结论）。"""
    build_ll1_table(_g_e())   # 不抛异常即可


# ---------- 冲突检测 ----------


def test_first_first_conflict_raises():
    """A -> aB | aC：两个显式候选撞 FIRST，属真二义，必须报错。"""
    g = Grammar.from_text("A -> a B | a C\nB -> b\nC -> c")
    with pytest.raises(LL1Conflict) as exc:
        build_ll1_table(g)
    assert "A" in str(exc.value) and "a" in str(exc.value)


def test_epsilon_vs_first_conflict_raises_in_strict_mode():
    """A -> a | ε 且 a ∈ FOLLOW(A)：严格模式下报错。

    这就是"悬挂 else"的抽象形态。开 prefer_explicit 后会被消解，
    关掉就必须报错 —— 本条测严格模式。
    """
    g = Grammar.from_text("S -> A a\nA -> a | eps")
    with pytest.raises(LL1Conflict):
        build_ll1_table(g, prefer_explicit=False)


def test_conflict_message_names_cell():
    g = Grammar.from_text("A -> a B | a C\nB -> b\nC -> c")
    with pytest.raises(LL1Conflict) as exc:
        build_ll1_table(g)
    # 报错必须指明冲突位置（哪个非终结符、哪个列）
    assert "M[A, a]" in str(exc.value)


# ---------- mini-C：默认模式建表成功，悬挂 else 被消解 ----------


def test_minic_table_builds_without_unresolved_conflicts():
    """验收原文「minic.g 建表无冲突」。

    默认 prefer_explicit=True 下建表成功。唯一的"冲突"是悬挂 else，
    按团队口径（Issue #36）消解为"显式 else 候选优先"，不是遗留问题。
    """
    g = prepare_ll1(Grammar.from_file("rules/minic.g")).transformed
    table = build_ll1_table(g)

    # 全表每一格要么是产生式要么是空（出错位），不存在"未决冲突"
    for nt, row in table.table.items():
        for col, prod in row.items():
            assert prod is None or prod.lhs == nt


def test_minic_dangling_else_is_the_only_resolved_conflict():
    """悬挂 else 是唯一被消解的冲突，位置钉死在 M[IfStmt', else]。"""
    g = prepare_ll1(Grammar.from_file("rules/minic.g")).transformed
    table = build_ll1_table(g)

    assert len(table.resolved) == 1
    rc = table.resolved[0]
    assert rc.nonterminal == "IfStmt'"
    assert rc.terminal == "else"
    assert rc.kept.rhs == ("else", "Statement")   # 显式候选保留
    assert rc.dropped.rhs == ()                   # ε 候选放弃


def test_minic_strict_mode_reports_dangling_else():
    """严格模式下 mini-C 必然报冲突 —— 证明悬挂 else 确实是文法二义性。"""
    g = prepare_ll1(Grammar.from_file("rules/minic.g")).transformed
    with pytest.raises(LL1Conflict) as exc:
        build_ll1_table(g, prefer_explicit=False)
    assert "IfStmt'" in str(exc.value) and "else" in str(exc.value)


def test_minic_key_table_cells():
    """抽查关键表项，确认填表方向正确。"""
    g = prepare_ll1(Grammar.from_file("rules/minic.g")).transformed
    table = build_ll1_table(g)

    # 面临 int 只能是 VarDecl；面临 IDENT 只能是 AssignStmt
    assert str(table.lookup("Statement", "int")) == "Statement -> VarDecl"
    assert str(table.lookup("Statement", "IDENT")) == "Statement -> AssignStmt"
    # 面临 else：显式候选（消解后）
    assert str(table.lookup("IfStmt'", "else")) == "IfStmt' -> else Statement"
    # IfStmt' 的 ε 候选填在 FOLLOW(IfStmt') 的列上。
    # 注意 ";" 不在 FOLLOW(IfStmt') 里 —— if 语句后面只能接下一条语句
    # 或块结束，mini-C 没有空语句。所以这里查 "}"（块结束）。
    assert table.lookup("IfStmt'", "}").rhs == ()
    assert table.lookup("IfStmt'", "#").rhs == ()
    assert table.lookup("IfStmt'", ";") is None
    # Factor 面临 NUMBER
    assert str(table.lookup("Factor", "NUMBER")) == "Factor -> NUMBER"


def test_table_render_contains_headers():
    g = prepare_ll1(Grammar.from_file("rules/minic.g")).transformed
    text = build_ll1_table(g).render()
    assert "M[A,a]" in text
    assert "IfStmt'" in text
    assert "else" in text
