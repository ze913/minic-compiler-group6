"""Issue #6（A6）验收测试：词法错误报告。

验收标准（issue 原文）：
    "非法字符/非法数字报错含行列号。验收：错误用例测试通过。"

断言错误消息严格符合 2.5 节格式：
    [词法错误] line L, col C: 非法字符 'x' / 非法数字 '123ab'
"""
import re
from pathlib import Path

import pytest

from src.lexgen import Lexer, LexError

MINIC_LEX = Path(__file__).resolve().parents[2] / "rules" / "minic.lex"


@pytest.fixture(scope="module")
def lexer():
    return Lexer.from_file(MINIC_LEX)


def lex_error(source, lexer):
    with pytest.raises(LexError) as excinfo:
        lexer.tokenize(source)
    return str(excinfo.value)


# ---------- 非法字符 ----------

def test_illegal_char_at(lexer):
    msg = lex_error("x = @ 1", lexer)
    assert msg == "[词法错误] line 1, col 5: 非法字符 '@'"


def test_illegal_char_bang(lexer):
    msg = lex_error("a ! b", lexer)
    assert msg == "[词法错误] line 1, col 3: 非法字符 '!'"


def test_illegal_char_second_line(lexer):
    source = "int x;\nx = 5 @;\n"
    msg = lex_error(source, lexer)
    assert msg == "[词法错误] line 2, col 7: 非法字符 '@'"


def test_illegal_char_after_comment(lexer):
    source = "// 注释\n@"
    msg = lex_error(source, lexer)
    assert msg == "[词法错误] line 2, col 1: 非法字符 '@'"


# ---------- 非法数字 ----------

def test_illegal_number_123abc(lexer):
    msg = lex_error("123abc", lexer)
    assert msg == "[词法错误] line 1, col 1: 非法数字 '123abc'"


def test_illegal_number_midline(lexer):
    msg = lex_error("a = 12ab + 3;", lexer)
    assert msg == "[词法错误] line 1, col 5: 非法数字 '12ab'"


def test_illegal_number_with_underscore(lexer):
    msg = lex_error("1_x", lexer)
    assert msg == "[词法错误] line 1, col 1: 非法数字 '1_x'"


def test_illegal_number_second_line(lexer):
    source = "write(1);\n9z9\n"
    msg = lex_error(source, lexer)
    assert msg == "[词法错误] line 2, col 1: 非法数字 '9z9'"


# ---------- 不应报错的相邻情形（回归保护） ----------

def test_number_then_space_then_ident_is_ok(lexer):
    tokens = lexer.tokenize("123 x")
    assert [(t.type, t.lexeme) for t in tokens] == [
        ("NUMBER", "123"), ("IDENT", "x"), ("EOF", ""),
    ]


def test_number_then_delim_is_ok(lexer):
    tokens = lexer.tokenize("1+2")
    assert [(t.type, t.lexeme) for t in tokens] == [
        ("NUMBER", "1"), ("OP", "+"), ("NUMBER", "2"), ("EOF", ""),
    ]


def test_ident_with_digits_is_ok(lexer):
    tokens = lexer.tokenize("a1b_2")
    assert [(t.type, t.lexeme) for t in tokens] == [("IDENT", "a1b_2"), ("EOF", "")]


# ---------- 消息格式（2.5 节） ----------

def test_message_format(lexer):
    for bad_source in ["@", "123abc", "a @ b", "x = 1z;"]:
        msg = lex_error(bad_source, lexer)
        assert re.fullmatch(r"\[词法错误\] line \d+, col \d+: (非法字符|非法数字) .*", msg), msg
