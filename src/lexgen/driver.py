"""A5/A6 · 词法分析器驱动：源码 → Token 流。

算法（最长匹配，龙书图 3.23 的 DFA 版本）：
    从当前位置出发沿 DFA 走，每步记录"最近一次到达接受状态"的位置；
    走到无路可走时，回退到该位置并产出 Token。同长度时规则序号更小
    者优先 —— 已由子集构造取 min 标记保证，关键字规则排在 IDENT 规则
    之前即可实现"关键字优先"。

位置跟踪：line/col 均为 1-based；Token 的 (line, col) 是词素首字符
位置；\\n 使 line+1 且 col 归 1。

错误报告（2.5 节格式，抛出 LexError，message 即完整错误信息）：
    [词法错误] line L, col C: 非法字符 'x'      —— 无法开启任何匹配的字符
    [词法错误] line L, col C: 非法数字 '123ab'  —— 数字后紧跟字母/下划线
"""
from __future__ import annotations

from typing import NamedTuple

from .regex import parse_regex
from .nfa import regex_to_nfa, union_nfas, WILDCARD
from .dfa import nfa_to_dfa
from .minimize import minimize_dfa

# 2.1 契约中的 Token 类型集合
VALID_TYPES = {"KEYWORD", "IDENT", "NUMBER", "OP", "DELIM", "EOF"}


class Token(NamedTuple):
    """2.1 契约：Token = (type, lexeme, value, line, col)。"""
    type: str
    lexeme: str
    value: int | None
    line: int
    col: int


class LexError(Exception):
    """词法错误；message 为 2.5 节固定格式的完整信息。"""


class Rule(NamedTuple):
    """一条词法规则：pattern 为正则文本，action 为 Token 类型或 None（skip）。"""
    pattern: str
    action: str | None


def _is_ident_char(ch: str) -> bool:
    return ch == "_" or "a" <= ch <= "z" or "A" <= ch <= "Z"


def _is_ident_or_digit(ch: str) -> bool:
    return _is_ident_char(ch) or "0" <= ch <= "9"


class Lexer:
    """词法分析器生成器：规则列表 → 可对源码产出 Token 流的词法分析器。

    构造流水线：正则解析 → Thompson NFA → 合并总 NFA → 子集构造 DFA
    → 等价状态法最小化 → 驱动。
    """

    def __init__(self, rules: list[Rule]):
        if not rules:
            raise ValueError("词法规则不能为空")
        self.rules = list(rules)
        fragments = []
        for i, rule in enumerate(self.rules):
            nfa = regex_to_nfa(parse_regex(rule.pattern))
            fragments.append((nfa, i))
        self.nfa = union_nfas(fragments)          # 总 NFA（可视化/讲解）
        self.dfa_unmin = nfa_to_dfa(self.nfa)     # 子集构造 DFA（最小化前）
        self.dfa = minimize_dfa(self.dfa_unmin)   # 驱动用最小 DFA

    @classmethod
    def from_file(cls, path) -> "Lexer":
        """从 .lex 规则文件构造词法分析器。"""
        from .lexfile import parse_lex_file
        with open(path, encoding="utf-8") as f:
            return cls(parse_lex_file(f.read()))

    def tokenize(self, source: str) -> list[Token]:
        tokens = []
        i, line, col = 0, 1, 1
        n = len(source)
        trans, accepts = self.dfa.transitions, self.dfa.accepts

        while i < n:
            start_line, start_col = line, col
            # ---- 最长匹配：沿 DFA 前进，记录最后一次到达接受状态的位置 ----
            state = self.dfa.start
            j = i
            last_end, last_tag = -1, None
            while j < n:
                row = trans.get(state, {})
                nxt = row.get(source[j])
                if nxt is None:
                    nxt = row.get(WILDCARD)   # 排除类的"其余任意字符"
                if nxt is None:
                    break
                state = nxt
                j += 1
                if state in accepts:
                    last_end, last_tag = j, accepts[state]
            if last_end < 0:
                # 当前字符开不出任何合法 Token 前缀
                raise LexError(
                    f"[词法错误] line {start_line}, col {start_col}: "
                    f"非法字符 '{source[i]}'"
                )
            lexeme = source[i:last_end]
            action = self.rules[last_tag].action
            # ---- 非法数字：NUMBER 后紧跟标识符字符（如 123abc、1_x）----
            if action == "NUMBER" and last_end < n and _is_ident_char(source[last_end]):
                k = last_end
                while k < n and _is_ident_or_digit(source[k]):
                    k += 1
                raise LexError(
                    f"[词法错误] line {start_line}, col {start_col}: "
                    f"非法数字 '{source[i:k]}'"
                )
            if action is not None:   # skip 规则不产出 Token
                value = int(lexeme) if action == "NUMBER" else None
                tokens.append(Token(action, lexeme, value, start_line, start_col))
            # ---- 更新位置（1-based；\\n 换行，col 从 1 重计）----
            nl = lexeme.count("\n")
            if nl == 0:
                col += len(lexeme)
            else:
                line += nl
                col = len(lexeme) - lexeme.rfind("\n")
            i = last_end

        tokens.append(Token("EOF", "", None, line, col))
        return tokens
