"""Issue #11 验收测试：FIRST/FOLLOW 集合计算。

验收标准（issue 原文）："与课本例题结果一致"。
"""

from src.parsegen.first_follow import EPS, compute_first_follow
from src.parsegen.grammar import Grammar


# ---------- 课本 G[E]（课件例 4-11 / 4-14）----------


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


def test_first_of_g_e():
    """课件例 4-11 的 FIRST 表。"""
    ff = compute_first_follow(_g_e())
    assert ff.first["E"] == {"(", "i"}
    assert ff.first["E'"] == {"+", EPS}
    assert ff.first["T"] == {"(", "i"}
    assert ff.first["T'"] == {"*", EPS}
    assert ff.first["F"] == {"(", "i"}
    # 终结符的 FIRST 就是自身
    assert ff.first["+"] == {"+"}
    assert ff.first["i"] == {"i"}


def test_follow_of_g_e():
    """课件例 4-14 的 FOLLOW 表（含迭代传播）。

    关键点：E' 可空且在右部最右端 ⇒ FOLLOW(E') 会随 FOLLOW(E) 的
    扩大而回填 ")"，第 1 轮拿不全，必须迭代到不动点。
    """
    ff = compute_first_follow(_g_e())
    assert ff.follow["E"] == {"#", ")"}
    assert ff.follow["E'"] == {"#", ")"}
    assert ff.follow["T"] == {"+", "#", ")"}
    assert ff.follow["T'"] == {"+", "#", ")"}
    assert ff.follow["F"] == {"*", "+", "#", ")"}


def test_first_of_seq():
    """右部符号串的 FIRST（建表要用）。"""
    ff = compute_first_follow(_g_e())
    assert ff.first_of_seq(("T", "E'")) == {"(", "i"}
    assert ff.first_of_seq(("+", "T", "E'")) == {"+"}
    assert ff.first_of_seq(()) == {EPS}
    # 全部可空的串：FIRST 含 EPS
    assert ff.first_of_seq(("E'",)) == {"+", EPS}


def test_nullable_detection():
    ff = compute_first_follow(_g_e())
    assert ff.nullable == {"E'", "T'"}


# ---------- 边界与易错点 ----------


def test_epsilon_production_marks_nullable():
    g = Grammar.from_text("A -> B | eps\nB -> b")
    ff = compute_first_follow(g)
    assert EPS in ff.first["A"]
    assert ff.nullable == {"A"}


def test_follow_of_start_symbol_has_endmarker():
    g = Grammar.from_text("S -> a")
    ff = compute_first_follow(g)
    assert ff.follow["S"] == {"#"}


def test_chain_propagates_first_through_nullable_symbols():
    """X -> Y Z，Y 可空时 FIRST(Z) 要进 FIRST(X)。

    这是课件点名的易错点：Y1 可空才继续看 Y2，不可空必须停。
    """
    g = Grammar.from_text("X -> Y Z\nY -> y | eps\nZ -> z")
    ff = compute_first_follow(g)
    assert ff.first["X"] == {"y", "z"}


def test_stops_at_first_nonnullable():
    """Y1 不可空时不许把 Y2 的 FIRST 算进来。"""
    g = Grammar.from_text("X -> Y Z\nY -> y\nZ -> z")
    ff = compute_first_follow(g)
    assert ff.first["X"] == {"y"}   # 不含 z


def test_follow_propagates_when_tail_nullable():
    """B -> α A β 且 β 可空 ⇒ FOLLOW(A) 收 FOLLOW(B)。"""
    g = Grammar.from_text("S -> A B\nA -> a\nB -> b | eps")
    ff = compute_first_follow(g)
    # B 可空 ⇒ FOLLOW(A) 含 FOLLOW(S) = {#}，还含 FIRST(B)-{ε} = {b}
    assert ff.follow["A"] == {"b", "#"}


# ---------- mini-C 关键集合抽查 ----------


def test_minic_expression_first():
    from src.parsegen.transform import prepare_ll1

    g = prepare_ll1(Grammar.from_file("rules/minic.g")).transformed
    ff = compute_first_follow(g)

    # Factor 只能以 IDENT / NUMBER / ( 开头
    assert ff.first["Factor"] == {"IDENT", "NUMBER", "("}
    # Term'/AddExpr' 可空
    assert EPS in ff.first["Term'"]
    assert EPS in ff.first["AddExpr'"]
    # IfStmt' 可空（悬挂 else 的 ε 候选），且 else 在 FIRST 里
    assert EPS in ff.first["IfStmt'"]
    assert "else" in ff.first["IfStmt'"]


def test_minic_follow_contains_else_for_if_tail():
    """嵌套 if ⇒ else ∈ FOLLOW(IfStmt')，这正是悬挂 else 冲突的来源。

    这条测试把冲突的成因钉死：FIRST(IfStmt') 含 else（显式候选），
    FOLLOW(IfStmt') 也含 else（嵌套 if 传下来），两个 SELECT 才撞上。
    """
    from src.parsegen.transform import prepare_ll1

    g = prepare_ll1(Grammar.from_file("rules/minic.g")).transformed
    ff = compute_first_follow(g)

    assert "else" in ff.follow["IfStmt'"]
