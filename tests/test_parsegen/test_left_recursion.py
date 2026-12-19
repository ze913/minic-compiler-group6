"""Issue #9 验收测试：自动消除直接左递归。

验收标准（issue 原文）：
    "改写后文法无直接左递归且语言不变（样例对拍）"
"""

from pathlib import Path

import pytest

from src.parsegen.grammar import Grammar, Production
from src.parsegen.left_recursion import (
    EliminationRecord,
    LeftRecursionError,
    eliminate_direct_left_recursion,
    has_direct_left_recursion,
)

MINIC_G = Path(__file__).resolve().parents[2] / "rules" / "minic.g"


# ---------- 教课书标准例子 ----------


def test_textbook_pattern():
    """课件 4.3.2 的标准改写：P -> Pα | β  ⇒  P -> βP'、P' -> αP' | ε

    原文法：S -> S a | b        （语言 = b a*）
    """
    g = Grammar.from_text("S -> S a | b")
    new_g, records = eliminate_direct_left_recursion(g)

    assert len(records) == 1
    rec = records[0]
    assert rec.nonterminal == "S"
    assert rec.new_nonterminal == "S'"

    # S -> b S'
    assert Production("S", ("b", "S'")) in new_g.productions
    # S' -> a S' | ε
    assert Production("S'", ("a", "S'")) in new_g.productions
    assert Production("S'", ()) in new_g.productions
    # 旧的左递归产生式必须消失
    assert not has_direct_left_recursion(new_g)


def test_expression_grammar_full_rewrite():
    """课件例 4-4：E -> E+T | T、T -> T*F | F  ⇒  标准 LL(1) 表达式文法。"""
    g = Grammar.from_text(
        """
        E  -> E + T | T
        T  -> T * F | F
        F  -> ( E ) | i
        """
    )
    new_g, records = eliminate_direct_left_recursion(g)

    # 应记录两次改写（E 和 T），F 不用改
    assert [r.nonterminal for r in records] == ["E", "T"]

    # E -> T E'、E' -> + T E' | ε
    assert Production("E", ("T", "E'")) in new_g.productions
    assert Production("E'", ("+", "T", "E'")) in new_g.productions
    assert Production("E'", ()) in new_g.productions

    # T -> F T'、T' -> * F T' | ε
    assert Production("T", ("F", "T'")) in new_g.productions
    assert Production("T'", ("*", "F", "T'")) in new_g.productions
    assert Production("T'", ()) in new_g.productions

    # F 保持原样
    assert Production("F", ("(", "E", ")")) in new_g.productions
    assert Production("F", ("i",)) in new_g.productions

    assert not has_direct_left_recursion(new_g)


def test_multiple_left_recursive_alphas():
    """P 有多个左递归候选：P -> P a | P b | c  ⇒  P -> c P'、P' -> a P' | b P' | ε。"""
    g = Grammar.from_text("P -> P a | P b | c")
    new_g, _ = eliminate_direct_left_recursion(g)

    assert Production("P", ("c", "P'")) in new_g.productions
    assert Production("P'", ("a", "P'")) in new_g.productions
    assert Production("P'", ("b", "P'")) in new_g.productions
    assert Production("P'", ()) in new_g.productions
    assert not has_direct_left_recursion(new_g)


def test_epsilon_beta_case():
    """普通候选里含 ε：P -> P a | ε  ⇒  P -> P'、P' -> a P' | ε。

    这里最容易出 bug：β = ε 时结果是 "P -> P'"，
    不能写成 "P -> eps P'"（那会把 eps 当成普通符号）。
    """
    g = Grammar.from_text("P -> P a | eps")
    new_g, _ = eliminate_direct_left_recursion(g)

    assert Production("P", ("P'",)) in new_g.productions      # β=ε ⇒ 只接 P'
    assert Production("P'", ("a", "P'")) in new_g.productions
    assert Production("P'", ()) in new_g.productions
    assert not has_direct_left_recursion(new_g)


def test_grammar_without_left_recursion_untouched():
    """无左递归的文法应该原样保留，一条不改。"""
    g = Grammar.from_text("A -> b A | c\nB -> d")
    new_g, records = eliminate_direct_left_recursion(g)

    assert records == []
    assert new_g.productions == g.productions
    assert new_g.nonterminals == g.nonterminals
    assert new_g.terminals == g.terminals


def test_degenerate_unit_recursion_raises():
    """退化产生式 P -> P（α = ε）无意义，必须报错而不是生成垃圾。"""
    g = Grammar.from_text("P -> P | a")
    with pytest.raises(LeftRecursionError):
        eliminate_direct_left_recursion(g)


# ---------- 语言等价性（样例对拍）----------


def _derive_strings(grammar: Grammar, max_steps: int, max_len: int = 6) -> set[str]:
    """暴力枚举文法能推出的终结符串（有界搜索）。

    这是测试专用的小工具，不是产品代码：
    用它对拍"改写前后推出的终结符串集合是否一致"，即 issue 要求的"语言不变"。

    限界用「终结符长度 ≤ max_len」而不是「推导步数」：
    同一个串，左递归文法和右递归文法需要的推导步数不一样
    （左递归 S=>Sa=>Saa=>baa 是 3 步，右递归 S=>bS'=>baS'=>baaS'=>baa 是 4 步），
    按步数截断会把两边截在不同深度，比出假差异。按最终串的长度截断才是公平的。
    """
    results: set[str] = set()

    # 状态 = 当前句型（符号元组）。用集合去重防重复扩展
    seen: set[tuple[str, ...]] = set()
    frontier: list[tuple[str, ...]] = [(grammar.start,)]

    for _ in range(max_steps):
        if not frontier:
            break
        next_frontier: list[tuple[str, ...]] = []
        for sent in frontier:
            # 找最左非终结符（最左推导）
            idx = None
            for i, s in enumerate(sent):
                if s in grammar.nonterminals:
                    idx = i
                    break
            if idx is None:
                # 全是终结符 ⇒ 这是一个句子
                results.add(" ".join(sent))
                continue
            # 剪枝：句型里终结符已经超长，后面只会更长，不用再扩
            terminal_count = sum(1 for s in sent if s in grammar.terminals)
            if terminal_count > max_len:
                continue
            nt = sent[idx]
            for prod in grammar.productions_of(nt):
                new_sent = sent[:idx] + prod.rhs + sent[idx + 1:]
                if new_sent not in seen:
                    seen.add(new_sent)
                    next_frontier.append(new_sent)
        frontier = next_frontier

    # 最后按终结符长度过滤，保证两边比的是同一长度范围内的完整集合
    return {s for s in results if len(s.split()) <= max_len}


def test_language_preserved_expression_grammar():
    """对拍：改写前后，表达式文法推出的终结符串集合一致（限定长度内）。

    原文法：E -> E+T | T、T -> T*F | F、F -> (E) | i
    期望语言：以 i、( 开头的合法"项 + 项 + ..."序列。
    """
    src = """
        E -> E + T | T
        T -> T * F | F
        F -> ( E ) | i
    """
    g = Grammar.from_text(src)
    new_g, _ = eliminate_direct_left_recursion(g)

    # 步数给足，长度限界才是真正的截断条件（见 _derive_strings 的说明）
    before = _derive_strings(g, max_steps=500, max_len=5)
    after = _derive_strings(new_g, max_steps=500, max_len=5)

    # 两边在"终结符长度 ≤ 5"的范围内应完全一致
    assert before == after
    # 而且确实推出来了东西（防"两边都是空集"的假通过）
    assert "i" in before
    assert "i + i" in before
    assert "i * i" in before


def test_language_preserved_simple_recursion():
    """对拍：S -> S a | b  语言 = b a*。"""
    g = Grammar.from_text("S -> S a | b")
    new_g, _ = eliminate_direct_left_recursion(g)

    before = _derive_strings(g, max_steps=200, max_len=5)
    after = _derive_strings(new_g, max_steps=200, max_len=5)

    assert before == after
    # b a* 中长度 ≤ 5 的全部成员
    assert before == {"b", "b a", "b a a", "b a a a", "b a a a a"}


# ---------- mini-C 文法的验收 ----------


def test_minic_g_left_recursion_eliminated():
    """miniC.g 消左递归后，AddExpr / Term 的直接左递归必须全部消失。"""
    g = Grammar.from_file(MINIC_G)
    new_g, records = eliminate_direct_left_recursion(g)

    assert not has_direct_left_recursion(new_g)
    # 改写对象应恰好是 AddExpr 和 Term
    assert sorted(r.nonterminal for r in records) == ["AddExpr", "Term"]


def test_minic_g_rewrite_shape():
    """检查 mini-C 表达式改写后的形状是否符合课本公式。"""
    g = Grammar.from_file(MINIC_G)
    new_g, _ = eliminate_direct_left_recursion(g)

    # AddExpr -> Term AddExpr'
    assert Production("AddExpr", ("Term", "AddExpr'")) in new_g.productions
    # AddExpr' -> + Term AddExpr' | - Term AddExpr' | ε
    assert Production("AddExpr'", ("+", "Term", "AddExpr'")) in new_g.productions
    assert Production("AddExpr'", ("-", "Term", "AddExpr'")) in new_g.productions
    assert Production("AddExpr'", ()) in new_g.productions

    # Term -> Factor Term'
    assert Production("Term", ("Factor", "Term'")) in new_g.productions
    # Term' -> * Factor Term' | / Factor Term' | ε
    assert Production("Term'", ("*", "Factor", "Term'")) in new_g.productions
    assert Production("Term'", ("/", "Factor", "Term'")) in new_g.productions
    assert Production("Term'", ()) in new_g.productions


def test_minic_g_untouched_parts_unchanged():
    """改写只动 AddExpr / Term，其他产生式必须一条不改。"""
    g = Grammar.from_file(MINIC_G)
    new_g, _ = eliminate_direct_left_recursion(g)

    # 从原文法里拿非表达式的产生式，必须全部还在新文法里
    untouched = [
        p for p in g.productions
        if p.lhs not in ("AddExpr", "Term")
    ]
    for p in untouched:
        assert p in new_g.productions, f"产生式被误改：{p}"


def test_minic_g_start_symbol_preserved():
    """改写不能动开始符号。"""
    g = Grammar.from_file(MINIC_G)
    new_g, _ = eliminate_direct_left_recursion(g)
    assert new_g.start == g.start == "S"


# ---------- 改写记录（Issue #16 素材）----------


def test_elimination_record_content():
    """改写记录要能支撑 Issue #16 的"改写前后对照"输出。"""
    g = Grammar.from_text("S -> S a | b")
    _, records = eliminate_direct_left_recursion(g)

    rec = records[0]
    assert isinstance(rec, EliminationRecord)
    assert rec.nonterminal == "S"
    assert rec.new_nonterminal == "S'"
    # 原始产生式（用于"改写前"展示）
    assert Production("S", ("S", "a")) in rec.original
    assert Production("S", ("b",)) in rec.original
    # 改写后产生式（用于"改写后"展示）
    assert Production("S", ("b", "S'")) in rec.rewritten
    assert Production("S'", ("a", "S'")) in rec.rewritten
    assert Production("S'", ()) in rec.rewritten
