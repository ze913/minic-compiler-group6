"""Issue #7（A7，P2 加分）验收测试：NFA/DFA 可视化（DOT 输出）。

验收标准（issue 原文）：
    "P2 加分项，时间充裕再做：NFA/DFA/最小化 DFA 图输出，
     答辩讲解算法时展示。"

本文件断言 DOT 文本的结构正确性（节点数、双圈接受态、ε 边标签、
入口箭头）；渲染交给本地 Graphviz（dot -Tpng）。
"""
import re
from pathlib import Path

from src.lexgen import (
    Lexer, parse_regex, regex_to_nfa, nfa_to_dfa, minimize_dfa,
    nfa_to_dot, dfa_to_dot,
)

MINIC_LEX = Path(__file__).resolve().parents[2] / "rules" / "minic.lex"


def state_lines(dot):
    return re.findall(r"^\s*\d+ \[shape=", dot, flags=re.M)


def test_nfa_dot_structure():
    nfa = regex_to_nfa(parse_regex("a*b"))
    dot = nfa_to_dot(nfa)
    assert dot.startswith("digraph NFA {")
    assert dot.rstrip().endswith("}")
    assert len(state_lines(dot)) == 6            # 6 个状态
    assert dot.count("doublecircle") == 1        # 1 个接受状态
    assert 'label="ε"' in dot                    # ε 边有标签
    assert 'label="a"' in dot and 'label="b"' in dot
    assert "  _start -> 2;" in dot               # 入口箭头指向 start


def test_dfa_dot_structure():
    mini = minimize_dfa(nfa_to_dfa(regex_to_nfa(parse_regex("(a|b)*abb"))))
    dot = dfa_to_dot(mini)
    assert dot.startswith("digraph DFA {")
    assert len(state_lines(dot)) == mini.state_count == 4
    assert dot.count("doublecircle") == 1        # 只有终点状态接受


def test_dfa_dot_shows_tags():
    mini = minimize_dfa(nfa_to_dfa(regex_to_nfa(parse_regex("a*b"))))
    dot = dfa_to_dot(mini)
    assert "doublecircle" in dot
    # 接受状态标签里带标记（True）
    assert "True" in dot


def test_full_lexer_visualization_pipeline():
    lexer = Lexer.from_file(MINIC_LEX)
    nfa_dot = nfa_to_dot(lexer.nfa, name="minic_nfa")
    unmin_dot = dfa_to_dot(lexer.dfa_unmin, name="minic_dfa_unmin")
    min_dot = dfa_to_dot(lexer.dfa, name="minic_dfa_min")
    assert len(state_lines(nfa_dot)) == lexer.nfa.state_count
    assert len(state_lines(unmin_dot)) == lexer.dfa_unmin.state_count
    assert len(state_lines(min_dot)) == lexer.dfa.state_count
    # 最小化后的状态数不多于最小化前（演示"等价状态法"的效果）
    assert lexer.dfa.state_count <= lexer.dfa_unmin.state_count
