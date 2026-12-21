"""Issue #10 验收测试：提取公共左因子。

验收标准（issue 原文）：
    "处理 if-else、RelExpr、VarDecl 的公共前缀。
     验收：改写后文法满足 LL(1)（由 B5 建表无冲突反证）"
"""

import pytest

from src.parsegen.grammar import Grammar, Production
from src.parsegen.left_factoring import (
    has_shared_prefix_alternatives,
    left_factor,
)


# ---------- 教课书例子 ----------


def test_textbook_abc_abd_ae():
    """课件例 4-10：S -> abc | abd | ae 逐层提两层。

    最长公共前缀先提 "ab"（abc/abd 共享），再提 "a"（和 ae 共享），
    最终形态等价于课本的 S -> aA、A -> bB | e、B -> c | d。
    """
    g = Grammar.from_text("S -> a b c | a b d | a e")
    new_g, records = left_factor(g)

    # 两次提取
    assert len(records) == 2
    assert not has_shared_prefix_alternatives(new_g)

    # 语言不变：能推出且只能推出 abc / abd / ae
    langs = _sentences(new_g, max_len=3)
    assert langs == {"a b c", "a b d", "a e"}


def test_textbook_asb_as_epsilon():
    """课件例 4-9：S -> aSb | aS | ε 公共前缀 aS。

    提取后 S -> aS A | ε，A -> b | ε。
    """
    g = Grammar.from_text("S -> a S b | a S | eps")
    new_g, _ = left_factor(g)

    assert Production("S", ("a", "S", "S'")) in new_g.productions
    assert Production("S'", ("b",)) in new_g.productions
    assert Production("S'", ()) in new_g.productions
    assert Production("S", ()) in new_g.productions
    assert not has_shared_prefix_alternatives(new_g)


def test_full_prefix_extraction_yields_epsilon():
    """某候选恰好就是公共前缀时，后缀为空 ⇒ 新非终结符要有 ε 候选。"""
    g = Grammar.from_text("A -> a b | a b c")
    new_g, _ = left_factor(g)

    assert Production("A", ("a", "b", "A'")) in new_g.productions
    assert Production("A'", ()) in new_g.productions
    assert Production("A'", ("c",)) in new_g.productions


def test_no_common_prefix_unchanged():
    g = Grammar.from_text("A -> x | y z")
    new_g, records = left_factor(g)

    assert records == []
    assert new_g.productions == g.productions


def test_identical_alternatives_deduped():
    g = Grammar.from_text("A -> b c | b c")
    new_g, _ = left_factor(g)
    assert not has_shared_prefix_alternatives(new_g)


def test_deeply_nested_prefix():
    """公共前缀是符号序列而非单符号，且要提多层。"""
    g = Grammar.from_text("A -> x y z1 | x y z2 | x w1 | x w2")
    new_g, _ = left_factor(g)
    assert not has_shared_prefix_alternatives(new_g)
    assert _sentences(new_g, max_len=4) == {"x y z1", "x y z2", "x w1", "x w2"}


# ---------- mini-C 的三处公共前缀 ----------


def test_minic_ifstmt_factored():
    """IfStmt 的两条候选共享 "if ( Expr ) Statement"。

    提取后 IfStmt' 承载 else 尾巴 —— 悬挂 else 的结构前提。
    """
    g = Grammar.from_text(
        "IfStmt -> if ( Expr ) Statement | if ( Expr ) Statement else Statement"
    )
    new_g, records = left_factor(g)

    assert len(records) == 1
    assert records[0].common_prefix == ("if", "(", "Expr", ")", "Statement")
    assert Production("IfStmt", ("if", "(", "Expr", ")", "Statement", "IfStmt'")) in new_g.productions
    assert Production("IfStmt'", ("else", "Statement")) in new_g.productions
    assert Production("IfStmt'", ()) in new_g.productions


def test_minic_vardecl_factored():
    g = Grammar.from_text("VarDecl -> int IDENT ; | int IDENT = Expr ;")
    new_g, _ = left_factor(g)

    assert Production("VarDecl", ("int", "IDENT", "VarDecl'")) in new_g.productions
    assert Production("VarDecl'", (";",)) in new_g.productions
    assert Production("VarDecl'", ("=", "Expr", ";")) in new_g.productions


def test_minic_relexpr_factored():
    """RelExpr 7 条候选共享 AddExpr —— 6 个比较符 + 1 个直通。"""
    g = Grammar.from_text(
        """
        RelExpr -> AddExpr < AddExpr | AddExpr > AddExpr | AddExpr == AddExpr
                 | AddExpr != AddExpr | AddExpr <= AddExpr | AddExpr >= AddExpr
                 | AddExpr
        """
    )
    new_g, _ = left_factor(g)

    assert Production("RelExpr", ("AddExpr", "RelExpr'")) in new_g.productions
    rel_tail = new_g.productions_of("RelExpr'")
    # 6 个比较 + 1 个 ε
    assert len(rel_tail) == 7
    assert Production("RelExpr'", ()) in rel_tail
    # 比较符必须是完整符号：<= 不能被拆成 < 和 =
    assert Production("RelExpr'", ("<=", "AddExpr")) in rel_tail
    assert Production("RelExpr'", ("!=", "AddExpr")) in rel_tail


def test_minic_full_grammar_no_shared_prefix_left():
    """mini-C 全文法跑完提左因子后，任何非终结符都不该再有公共前缀。"""
    from src.parsegen.transform import prepare_ll1

    g = Grammar.from_file("rules/minic.g")
    result = prepare_ll1(g)
    assert has_shared_prefix_alternatives(result.transformed) == []


# ---------- 语言等价对拍 ----------


def _sentences(grammar: Grammar, max_len: int) -> set[str]:
    """暴力枚举能推出的终结符串（长度受限），测试专用。"""
    results: set[str] = set()
    seen: set[tuple[str, ...]] = set()
    frontier = [(grammar.start,)]
    for _ in range(400):
        if not frontier:
            break
        nxt = []
        for sent in frontier:
            idx = next((i for i, s in enumerate(sent) if s in grammar.nonterminals), None)
            if idx is None:
                results.add(" ".join(sent))
                continue
            if sum(1 for s in sent if s in grammar.terminals) > max_len:
                continue
            for prod in grammar.productions_of(sent[idx]):
                new = sent[:idx] + prod.rhs + sent[idx + 1:]
                if new not in seen:
                    seen.add(new)
                    nxt.append(new)
        frontier = nxt
    return {s for s in results if len(s.split()) <= max_len}


def test_language_preserved_if_else():
    g = Grammar.from_text(
        "S -> if E S | if E S else S | x\nE -> a"
    )
    new_g, _ = left_factor(g)
    assert _sentences(g, 8) == _sentences(new_g, 8)
