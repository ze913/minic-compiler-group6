"""Issue #2（A2）验收测试：Thompson 构造法（正则 → ε-NFA）。

验收标准（issue 原文）：
    "答辩重点算法，必须自主实现并能逐行讲清。
     验收：任意 miniC 正则可生成 ε-NFA，附测试用例。"

本文件对手算样例（a*b 与 (a|b)*abb）逐条断言状态数与转移边，
并断言 NFA 模拟器在正/负例上的接受行为。
"""
from src.lexgen import parse_regex, regex_to_nfa


def edges(nfa):
    """扁平化为 (src, sym, dst) 集合，sym=None 表示 ε 边。"""
    out = set()
    for src, d in nfa.transitions.items():
        for sym, targets in d.items():
            for t in targets:
                out.add((src, sym, t))
    return out


# ---------- 手算样例 1：a*b ----------

def test_thompson_ab_star_structure():
    """a*b 的 ε-NFA：6 个状态、7 条边（5 ε + 1 a + 1 b），接受状态 5。

    构造过程（逐状态编号见 nfa.py 的 _build）：
      Char(a): 0 -a-> 1；Star 加状态 2(入口)、3(出口)，
      边 ε: 2->0, 1->3, 1->0, 2->3；Concat(b) 加状态 4,5，
      边 b: 4->5、ε: 3->4。
    """
    nfa = regex_to_nfa(parse_regex("a*b"))
    assert nfa.state_count == 6
    e = edges(nfa)
    assert len(e) == 7
    eps = {(s, t) for (s, sym, t) in e if sym is None}
    assert eps == {(2, 0), (1, 3), (1, 0), (2, 3), (3, 4)}
    assert (0, "a", 1) in e
    assert (4, "b", 5) in e
    assert nfa.start == 2
    assert set(nfa.accepts) == {5}


# ---------- 手算样例 2：(a|b)*abb ----------

def test_thompson_abb_structure():
    """(a|b)*abb 的 ε-NFA：14 个状态、16 条边（11 ε + 2 a + 3 b）。"""
    nfa = regex_to_nfa(parse_regex("(a|b)*abb"))
    assert nfa.state_count == 14
    e = edges(nfa)
    assert len(e) == 16
    eps = {(s, t) for (s, sym, t) in e if sym is None}
    assert eps == {
        (4, 0), (4, 2), (1, 5), (3, 5),   # 选择 a|b 的分叉/汇合
        (6, 4), (5, 7), (6, 7), (5, 4),   # 闭包 (a|b)*
        (7, 8), (9, 10), (11, 12),        # 三次连接
    }
    a_edges = {(s, t) for (s, sym, t) in e if sym == "a"}
    b_edges = {(s, t) for (s, sym, t) in e if sym == "b"}
    assert a_edges == {(0, 1), (8, 9)}
    assert b_edges == {(2, 3), (10, 11), (12, 13)}
    assert nfa.start == 6
    assert set(nfa.accepts) == {13}


# ---------- 更小的结构断言 ----------

def test_thompson_alt_and_star_sizes():
    # 选择 a|b：2+2+2=6 状态；闭包再加 2
    alt = regex_to_nfa(parse_regex("a|b"))
    assert alt.state_count == 6
    star = regex_to_nfa(parse_regex("(a|b)*"))
    assert star.state_count == 8


# ---------- NFA 模拟（语言层面） ----------

def test_nfa_match_simple():
    nfa = regex_to_nfa(parse_regex("a*b"))
    for ok in ["b", "ab", "aab", "aaaaab"]:
        assert nfa.match(ok), ok
    for bad in ["", "a", "aa", "ba", "abb", "aabb"]:
        assert not nfa.match(bad), bad


def test_nfa_match_abb():
    nfa = regex_to_nfa(parse_regex("(a|b)*abb"))
    for ok in ["abb", "aabb", "babb", "ababb", "bbabb"]:
        assert nfa.match(ok), ok
    for bad in ["", "a", "b", "ab", "bba", "abba", "aabba", "bbba"]:
        assert not nfa.match(bad), bad


def test_nfa_match_optional_and_class():
    nfa = regex_to_nfa(parse_regex("[a-c]+x?"))
    for ok in ["a", "bx", "cccx", "abc"]:
        assert nfa.match(ok), ok
    for bad in ["", "x", "d", "axx", "abdc"]:
        assert not nfa.match(bad), bad
