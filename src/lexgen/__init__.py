"""lexgen —— 成员 A 的模块：词法分析器生成器（LexGen）。

生成流水线：
    .lex 规则文件 ──A1──> 正则 AST ──A2 Thompson──> ε-NFA
    ──合并──> 总 NFA ──A3 子集构造──> DFA ──A4 等价状态法──> 最小 DFA
    ──A5/A6 驱动──> Token 流（含词法错误报告）

公开 API（B/D 只依赖这里导出的内容，Token 格式见分工.md 2.1）：
    Lexer / Token / LexError / parse_lex_file

算法级 API（本模块测试与答辩演示用）：
    parse_regex / regex_to_nfa / nfa_to_dfa / minimize_dfa
    NFA / DFA / union_nfas / nfa_to_dot / dfa_to_dot
"""
from .regex import (
    parse_regex, RegexError,
    Char, CharClass, Empty, Concat, Alt, Star, Plus, Optional,
)
from .nfa import NFA, regex_to_nfa, union_nfas
from .dfa import DFA, nfa_to_dfa
from .minimize import minimize_dfa
from .driver import Token, LexError, Rule, Lexer, VALID_TYPES
from .lexfile import parse_lex_file
from .visualize import nfa_to_dot, dfa_to_dot

__all__ = [
    "parse_regex", "RegexError",
    "Char", "CharClass", "Empty", "Concat", "Alt", "Star", "Plus", "Optional",
    "NFA", "regex_to_nfa", "union_nfas",
    "DFA", "nfa_to_dfa", "minimize_dfa",
    "Token", "LexError", "Rule", "Lexer", "VALID_TYPES",
    "parse_lex_file", "nfa_to_dot", "dfa_to_dot",
]
