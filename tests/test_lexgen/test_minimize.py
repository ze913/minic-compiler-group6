"""Issue #4（A4）验收测试：等价状态法（DFA 最小化）。

验收标准（issue 原文）：
    "验收：输出最小化前后状态数对比，附测试用例。"

断言：
  1. 固定样例的状态数对比（(a|b)*abb 最小化后为 5 个状态；
     两条相同分支并出的 NFA 子集构造得 3 个状态、最小化为 1 个）；
  2. 最小化前后语言等价（穷举对拍）；
  3. 最小化结果的"最小性"：所有状态从起点可达，且两两可区分
     （等价状态法的定义性质）。
"""
from itertools import product

from src.lexgen import parse_regex, regex_to_nfa, nfa_to_dfa, minimize_dfa, union_nfas


def assert_minimal(dfa):
    """断言 DFA 确实最小：全部可达 + 任意两状态可区分。"""
    states = sorted(dfa.states())
    # 可达性
    seen = set()
    stack = [dfa.start]
    while stack:
        s = stack.pop()
        if s in seen:
            continue
        seen.add(s)
        stack.extend(dfa.transitions.get(s, {}).values())
    assert seen == set(states), f"存在不可达状态: {set(states) - seen}"

    # 可区分性（表格法）：初始把"接受与否不同"的对标记为可区分，
    # 再沿转移传播，直到所有对都被标记
    distinct = set()
    for p in states:
        for q in states:
            if p < q and (p in dfa.accepts) != (q in dfa.accepts):
                distinct.add((p, q))
    changed = True
    while changed:
        changed = False
        for p in states:
            for q in states:
                if p >= q or (p, q) in distinct:
                    continue
                for sym in dfa.alphabet:
                    pt = dfa.transitions.get(p, {}).get(sym)
                    qt = dfa.transitions.get(q, {}).get(sym)
                    if (pt is None) != (qt is None):
                        distinct.add((p, q))
                        changed = True
                        break
                    if pt is not None and pt != qt:
                        pair = (min(pt, qt), max(pt, qt))
                        if pair in distinct:
                            distinct.add((p, q))
                            changed = True
                            break
    for p in states:
        for q in states:
            if p < q:
                assert (p, q) in distinct, f"状态 {p} 与 {q} 等价，尚未合并"


def all_strings(alphabet, maxlen):
    for length in range(maxlen + 1):
        for chars in product(alphabet, repeat=length):
            yield "".join(chars)


def test_abb_minimizes_to_four_states():
    dfa = nfa_to_dfa(regex_to_nfa(parse_regex("(a|b)*abb")))
    mini = minimize_dfa(dfa)
    # 状态数对比：最小化后恰为 4（Myhill-Nerode 验证：ε、a≡b、ab、
    # abb 四个等价类 —— a 与 b 的"续接集合"相同，都是"以 bb 结尾"）
    assert dfa.state_count >= 4
    assert mini.state_count == 4
    # 语言不变
    for s in all_strings("ab", 7):
        assert mini.match(s) == dfa.match(s), s
    assert_minimal(mini)


def test_duplicate_branches_merge():
    """两条完全相同的 (a|b)* 分支并成一个 NFA：

    子集构造产生的 3 个 DFA 状态彼此等价，最小化后只剩 1 个状态
    （语言 = (a|b)*，最小 DFA 本就只有 1 个接受所有串的状态）。
    """
    frag = regex_to_nfa(parse_regex("(a|b)*"))
    merged = union_nfas([(frag, 0), (frag, 0)])
    dfa = nfa_to_dfa(merged)
    assert dfa.state_count == 3
    mini = minimize_dfa(dfa)
    assert mini.state_count == 1
    assert mini.start in mini.accepts
    # 语言不变：全部接受
    for s in all_strings("ab", 5):
        assert mini.match(s) and dfa.match(s), s
    assert_minimal(mini)


def test_minimization_preserves_other_patterns():
    for pattern, alphabet, maxlen in [("a*b", "ab", 5), ("a|bc", "abc", 4)]:
        dfa = nfa_to_dfa(regex_to_nfa(parse_regex(pattern)))
        mini = minimize_dfa(dfa)
        assert mini.state_count <= dfa.state_count
        for s in all_strings(alphabet, maxlen):
            assert mini.match(s) == dfa.match(s), (pattern, s)
        assert_minimal(mini)


def test_multi_tag_accepts_never_merged():
    """词法 DFA 的关键性质：不同规则（不同 tag）的接受状态不得合并。"""
    nfa_a = regex_to_nfa(parse_regex("a"))
    nfa_b = regex_to_nfa(parse_regex("b"))
    merged = union_nfas([(nfa_a, 0), (nfa_b, 1)])
    dfa = nfa_to_dfa(merged)
    mini = minimize_dfa(dfa)
    # 两个接受状态（规则 0 与规则 1）即使行为相似也必须分开
    assert len(mini.accepts) == 2
    assert sorted(mini.accepts.values()) == [0, 1]
