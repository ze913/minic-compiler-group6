"""A1 · 词法规则文件（.lex）解析。

格式（rules/minic.lex 头部有完整自述）：
    每行一条规则：<正则表达式> -> <动作>
    动作 = Token 类型名（KEYWORD/IDENT/NUMBER/OP/DELIM）或 skip（匹配后丢弃）
    # 开头为注释行；空行忽略
    限制：正则中不允许出现 " -> " 字面序列；行内 # 需转义为 \\#
"""
from __future__ import annotations

import re as _re

from .driver import Rule, VALID_TYPES
from .regex import parse_regex, RegexError

_LINE = _re.compile(r"^\s*(.*?)\s+->\s+(\S+)\s*$")

_ALLOWED_ACTIONS = VALID_TYPES - {"EOF"}


def parse_lex_file(text: str) -> list[Rule]:
    rules = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            raise ValueError(
                f"lex 规则第 {lineno} 行格式错误: {raw!r}（应为: <正则> -> <动作>）"
            )
        pattern, action = m.group(1), m.group(2)
        try:
            parse_regex(pattern)   # 读入即校验：非法正则当场报错
        except RegexError as exc:
            raise ValueError(f"lex 规则第 {lineno} 行正则非法: {exc}") from exc
        if action == "skip":
            action = None
        elif action not in _ALLOWED_ACTIONS:
            raise ValueError(
                f"lex 规则第 {lineno} 行动作非法: {action!r}（应为 Token 类型或 skip）"
            )
        rules.append(Rule(pattern, action))
    if not rules:
        raise ValueError("lex 规则文件不含任何有效规则")
    return rules
