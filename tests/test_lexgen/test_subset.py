"""Issue #3（A3）验收测试：子集构造法（ε-NFA → DFA）。

验收标准（issue 原文）：
    "验收：生成的 DFA 与 ε-NFA 语言等价，附测试用例。"

语言等价用穷举对拍：对固定字母表枚举所有长度 ≤ maxlen 的串，
逐个断言 DFA 与 NFA 的接受结果一致；并断言 DFA 无 ε 边、每个
状态对同一符号至多一条转移（确定性）。
"""
from itertools import product

from src.lexgen import parse_regex, regex_to_nfa, nfa_to_dfa


def assert_equivalent(pattern, alphabet, maxlen):
    nfa = regex_to_nfa(parse_regex(pattern))
    dfa = nfa_to_dfa(nfa)
    assert dfa.alphabet == sorted(set(alphabet))
    for length in range(maxlen + 1):
        for chars in product(alphabet, repeat=length):
            s = "".join(chars)
            assert dfa.match(s) == nfa.match(s), (pattern, s)
    return dfa


def test_ab_star_equivalence():
    assert_equivalent("a*b", "ab", 6)


def test_abb_equivalence():
    assert_equivalent("(a|b)*abb", "ab", 7)


def test_alt_concat_equivalence():
    assert_equivalent("a|bc", "abc", 5)


def test_kleene_equivalence():
    assert_equivalent("(a|b)*", "ab", 5)


def test_charclass_equivalence():
    assert_equivalent("[a-c]+x?", "abcx", 4)


def test_empty_language_equivalence():
    # ε 分支：a?b 与 b、ab
    assert_equivalent("a?b", "ab", 4)


def test_dfa_is_deterministic():
    dfa = nfa_to_dfa(regex_to_nfa(parse_regex("(a|b)*abb")))
    # 无 ε 边；每个状态对每个符号至多一条转移（dict 结构天然保证）
    for row in dfa.transitions.values():
        assert all(sym is not None for sym in row)
    # 起点可达性
    assert dfa.start in dfa.states()


def test_dfa_accepts_tag():
    """单模式 NFA 构造出的 DFA，接受状态标记为 True。"""
    dfa = nfa_to_dfa(regex_to_nfa(parse_regex("a*b")))
    assert all(tag is True for tag in dfa.accepts.values())
