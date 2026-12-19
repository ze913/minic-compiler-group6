"""Issue #5（A5）验收测试：词法分析器驱动（源码 → Token 流）。

验收标准（issue 原文）：
    "输出 (type, lexeme, value, line, col)；最长匹配、关键字优先、
     空白/注释处理。验收：对接 B 的 Token 接口契约。"

核心用例：demo.minic 的 Token 流与手工预期逐项一致（含行列号）。
另覆盖：最长匹配、关键字优先、注释（行/块/跨行）、CRLF、空源码、
逗号按 PDF 词法表产出 DELIM、Token 五元组契约形状。
"""
from pathlib import Path

import pytest

from src.lexgen import Lexer, Token, VALID_TYPES

ROOT = Path(__file__).resolve().parents[2]
MINIC_LEX = ROOT / "rules" / "minic.lex"
DEMO = ROOT / "examples" / "demo.minic"


@pytest.fixture(scope="module")
def lexer():
    return Lexer.from_file(MINIC_LEX)


def T(type_, lexeme, line, col, value=None):
    """构造 Token 的测试缩写（field 顺序同 2.1 契约）。"""
    return Token(type_, lexeme, value, line, col)


# ---------- demo.minic：手工预期 Token 流 ----------

EXPECTED_DEMO = [
    T("DELIM", "{", 4, 1),
    T("KEYWORD", "int", 5, 5), T("IDENT", "a", 5, 9), T("DELIM", ";", 5, 10),
    T("KEYWORD", "int", 6, 5), T("IDENT", "b", 6, 9), T("OP", "=", 6, 11),
    T("NUMBER", "3", 6, 13, 3), T("DELIM", ";", 6, 14),
    T("IDENT", "a", 7, 5), T("OP", "=", 7, 7),
    T("NUMBER", "10", 7, 9, 10), T("DELIM", ";", 7, 11),
    T("KEYWORD", "if", 8, 5), T("DELIM", "(", 8, 8), T("IDENT", "a", 8, 9),
    T("OP", ">", 8, 11), T("IDENT", "b", 8, 13), T("DELIM", ")", 8, 14),
    T("KEYWORD", "write", 9, 9), T("DELIM", "(", 9, 14), T("IDENT", "a", 9, 15),
    T("DELIM", ")", 9, 16), T("DELIM", ";", 9, 17),
    T("KEYWORD", "else", 10, 5),
    T("KEYWORD", "write", 11, 9), T("DELIM", "(", 11, 14), T("IDENT", "b", 11, 15),
    T("DELIM", ")", 11, 16), T("DELIM", ";", 11, 17),
    T("KEYWORD", "while", 12, 5), T("DELIM", "(", 12, 11), T("IDENT", "a", 12, 12),
    T("OP", ">", 12, 14), T("NUMBER", "0", 12, 16, 0), T("DELIM", ")", 12, 17),
    T("DELIM", "{", 13, 5),
    T("IDENT", "a", 14, 9), T("OP", "=", 14, 11), T("IDENT", "a", 14, 13),
    T("OP", "-", 14, 15), T("NUMBER", "1", 14, 17, 1), T("DELIM", ";", 14, 18),
    T("DELIM", "}", 15, 5),
    T("KEYWORD", "read", 16, 5), T("DELIM", "(", 16, 9), T("IDENT", "b", 16, 10),
    T("DELIM", ")", 16, 11), T("DELIM", ";", 16, 12),
    T("KEYWORD", "write", 17, 5), T("DELIM", "(", 17, 10), T("IDENT", "a", 17, 11),
    T("OP", "+", 17, 13), T("IDENT", "b", 17, 15), T("OP", "*", 17, 17),
    T("NUMBER", "2", 17, 19, 2), T("DELIM", ")", 17, 20), T("DELIM", ";", 17, 21),
    T("DELIM", "}", 18, 1),
    T("EOF", "", 19, 1),   # 文件末尾有一个换行符
]


def test_demo_token_stream(lexer):
    source = DEMO.read_text(encoding="utf-8")
    tokens = lexer.tokenize(source)
    assert len(tokens) == len(EXPECTED_DEMO)
    for i, (got, want) in enumerate(zip(tokens, EXPECTED_DEMO)):
        assert got == want, f"第 {i} 个 Token 不符：got={got!r} want={want!r}"
    assert tokens == EXPECTED_DEMO


# ---------- 最长匹配 ----------

def test_longest_match(lexer):
    tokens = lexer.tokenize("a<=b")
    assert [t.type for t in tokens] == ["IDENT", "OP", "IDENT", "EOF"]
    assert [t.lexeme for t in tokens] == ["a", "<=", "b", ""]


def test_two_char_ops(lexer):
    tokens = lexer.tokenize("a==b!=c")
    assert [t.lexeme for t in tokens] == ["a", "==", "b", "!=", "c", ""]
    tokens = lexer.tokenize("x<y<=z>=w")
    assert [t.lexeme for t in tokens] == ["x", "<", "y", "<=", "z", ">=", "w", ""]


def test_single_assign_ops(lexer):
    tokens = lexer.tokenize("a= =b")
    assert [t.lexeme for t in tokens] == ["a", "=", "=", "b", ""]


# ---------- 关键字优先 ----------

def test_keyword_priority(lexer):
    tokens = lexer.tokenize("int intx if if_ else1 whileX readx writey")
    assert [t.lexeme for t in tokens] == [
        "int", "intx", "if", "if_", "else1", "whileX", "readx", "writey", "",
    ]
    assert [t.type for t in tokens] == [
        "KEYWORD", "IDENT", "KEYWORD", "IDENT", "IDENT", "IDENT", "IDENT", "IDENT", "EOF",
    ]


# ---------- 空白 / 注释 ----------

def test_whitespace_skipped(lexer):
    tokens = lexer.tokenize(" int  x ")
    assert tokens == [T("KEYWORD", "int", 1, 2), T("IDENT", "x", 1, 7), T("EOF", "", 1, 9)]


def test_line_comment(lexer):
    tokens = lexer.tokenize("a // 注释\nb")
    assert tokens == [T("IDENT", "a", 1, 1), T("IDENT", "b", 2, 1), T("EOF", "", 2, 2)]


def test_block_comment(lexer):
    tokens = lexer.tokenize("a /* 注释 */ b")
    assert tokens == [T("IDENT", "a", 1, 1), T("IDENT", "b", 1, 12), T("EOF", "", 1, 13)]


def test_block_comment_multiline(lexer):
    tokens = lexer.tokenize("a /*\n* x\n*/ b")
    assert tokens == [T("IDENT", "a", 1, 1), T("IDENT", "b", 3, 4), T("EOF", "", 3, 5)]


def test_unterminated_block_comment_degrades_to_ops(lexer):
    """未闭合的块注释按最长匹配退化为 / 与 * 两个运算符 Token
    （与经典 C 词法一致；已记录在 minic.lex 说明中）。"""
    tokens = lexer.tokenize("a /* b")
    assert [t.lexeme for t in tokens] == ["a", "/", "*", "b", ""]


# ---------- 数值 ----------

def test_number_values(lexer):
    tokens = lexer.tokenize("0 42 007")
    assert [t.value for t in tokens] == [0, 42, 7, None]
    assert [t.type for t in tokens] == ["NUMBER", "NUMBER", "NUMBER", "EOF"]


# ---------- 逗号（PDF 词法表"赋值与界符"） ----------

def test_comma_is_delim(lexer):
    tokens = lexer.tokenize("a, b")
    assert tokens == [T("IDENT", "a", 1, 1), T("DELIM", ",", 1, 2),
                      T("IDENT", "b", 1, 4), T("EOF", "", 1, 5)]


# ---------- 位置跟踪边界 ----------

def test_crlf(lexer):
    tokens = lexer.tokenize("a\r\nb")
    assert tokens == [T("IDENT", "a", 1, 1), T("IDENT", "b", 2, 1), T("EOF", "", 2, 2)]


def test_empty_source(lexer):
    assert lexer.tokenize("") == [T("EOF", "", 1, 1)]


def test_only_newlines(lexer):
    assert lexer.tokenize("\n\n") == [T("EOF", "", 3, 1)]


# ---------- 2.1 Token 契约形状 ----------

def test_contract_shape(lexer):
    tokens = lexer.tokenize("int x = 3;")
    for t in tokens:
        assert isinstance(t, tuple) and len(t) == 5
        assert t.type in VALID_TYPES
        assert isinstance(t.lexeme, str)
        assert t.value is None or isinstance(t.value, int)
        assert isinstance(t.line, int) and t.line >= 1
        assert isinstance(t.col, int) and t.col >= 1
    # 只有 NUMBER 有值；最后一个一定是 EOF
    for t in tokens[:-1]:
        assert (t.value is not None) == (t.type == "NUMBER")
    assert tokens[-1].type == "EOF" and tokens[-1].lexeme == "" and tokens[-1].value is None
