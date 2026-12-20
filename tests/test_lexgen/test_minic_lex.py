"""Issue #1（A1）验收测试：minic.lex 规则文件。

验收标准（issue 原文）：
    "验收：miniC.lex 覆盖关键字/标识符/整常数/运算符/分隔符。"
    以及（分工.md A1）：minic.lex 能被自己的解析器读入校验通过。
"""
from pathlib import Path

import pytest

from src.lexgen import Lexer, Rule, parse_lex_file

ROOT = Path(__file__).resolve().parents[2]
MINIC_LEX = ROOT / "rules" / "minic.lex"

# 手工预期：与文件内容逐条一致（关键字 6 个、标识符、整常数、
# 运算符 11 种、分隔符 7 种 —— 逗号按 PDF 词法表"赋值与界符"）
EXPECTED_RULES = [
    Rule(r"[ \t\r\n]+", None),                       # skip：空白
    Rule(r"//[^\n]*", None),                         # skip：行注释
    Rule(r"/\*([^*]|\*+[^*/])*\*+/", None),          # skip：块注释
    Rule("int|if|else|while|read|write", "KEYWORD"), # 关键字（先于 IDENT → 优先）
    Rule("[a-zA-Z_][a-zA-Z0-9_]*", "IDENT"),
    Rule("[0-9]+", "NUMBER"),
    Rule("==|!=|<=|>=", "OP"),
    Rule("[-+/*<>=]", "OP"),
    Rule("[(){};,]", "DELIM"),
]


def test_minic_lex_parses_and_covers_all_categories():
    text = MINIC_LEX.read_text(encoding="utf-8")
    rules = parse_lex_file(text)   # 读入即校验：任何非法正则/动作都会抛 ValueError
    assert rules == EXPECTED_RULES


def test_lexer_builds_from_file():
    lexer = Lexer.from_file(MINIC_LEX)
    # 最小化前后 DFA 都有状态，且最小化不增加状态数
    assert lexer.dfa.state_count > 0
    assert lexer.dfa_unmin.state_count >= lexer.dfa.state_count


def test_keyword_rules_before_ident():
    text = MINIC_LEX.read_text(encoding="utf-8")
    rules = parse_lex_file(text)
    idx = {r.pattern: i for i, r in enumerate(rules)}
    assert idx["int|if|else|while|read|write"] < idx["[a-zA-Z_][a-zA-Z0-9_]*"]


# ---------- 非法规则文件 ----------

def test_missing_arrow_rejected():
    with pytest.raises(ValueError, match="格式错误"):
        parse_lex_file("a OP")


def test_bad_action_rejected():
    with pytest.raises(ValueError, match="动作非法"):
        parse_lex_file("a -> STRING")


def test_bad_pattern_rejected():
    with pytest.raises(ValueError, match="正则非法"):
        parse_lex_file("(a -> OP")


def test_empty_file_rejected():
    with pytest.raises(ValueError, match="不含任何有效规则"):
        parse_lex_file("# 只有注释\n")
