"""Issue #1（A1）验收测试：词法规则输入格式（正则解析）。

验收标准（issue 原文）：
    "设计正则输入格式（连接、选择 a|b、闭包 a*、可选），规则→Token 类型映射；
     产出 mini-C 全部词法规则文件。验收：miniC.lex 覆盖关键字/标识符/整常数/运算符/分隔符。"

本文件断言正则解析器本身：连接 / 选择 / 闭包 / 可选 / 正闭包 /
分组 / 字符类（范围、排除、转义）以及优先级与错误报告。
minic.lex 文件的覆盖性在 test_minic_lex.py 中断言。
"""
import pytest

from src.lexgen import (
    parse_regex, RegexError,
    Char, CharClass, Empty, Concat, Alt, Star, Plus, Optional,
)


# ---------- 基本结构 ----------

def test_concat():
    assert parse_regex("ab") == Concat((Char("a"), Char("b")))


def test_alt():
    assert parse_regex("a|b") == Alt((Char("a"), Char("b")))


def test_star():
    assert parse_regex("a*") == Star(Char("a"))


def test_optional():
    assert parse_regex("a?") == Optional(Char("a"))


def test_plus():
    assert parse_regex("a+") == Plus(Char("a"))


def test_hand_ab_star():
    # 手算样例：a*b → 连接(闭包(a), b)
    assert parse_regex("a*b") == Concat((Star(Char("a")), Char("b")))


def test_group():
    # 手算样例：(a|b)*abb
    assert parse_regex("(a|b)*abb") == Concat((
        Star(Alt((Char("a"), Char("b")))),
        Char("a"), Char("b"), Char("b"),
    ))


# ---------- 优先级 ----------

def test_concat_binds_tighter_than_alt():
    assert parse_regex("ab|cd") == Alt((
        Concat((Char("a"), Char("b"))),
        Concat((Char("c"), Char("d"))),
    ))


def test_star_binds_tighter_than_alt():
    assert parse_regex("a|b*") == Alt((Char("a"), Star(Char("b"))))


def test_repeat_binds_to_atom():
    assert parse_regex("ab?") == Concat((Char("a"), Optional(Char("b"))))


# ---------- 字符类 ----------

def test_charclass_ranges():
    assert parse_regex("[a-c0-2]") == CharClass(
        items=(("range", "a", "c"), ("range", "0", "2"))
    )


def test_charclass_negated():
    cc = parse_regex("[^*/]")
    assert isinstance(cc, CharClass) and cc.negated
    assert cc.chars(universe="* /ab") == {" ", "a", "b"}


def test_charclass_literal_dash():
    # 转义的 - 是字面字符，不构成范围
    cc = parse_regex(r"[a\-z]")
    assert cc.chars() == {"a", "-", "z"}


def test_charclass_leading_dash_is_literal():
    assert parse_regex("[-a]").chars() == {"-", "a"}


def test_charclass_trailing_dash_is_literal():
    assert parse_regex("[a-]").chars() == {"a", "-"}


def test_charclass_bracket_first_is_literal():
    assert parse_regex("[]]").chars() == {"]"}


# ---------- 转义 ----------

def test_escape_metachars():
    assert parse_regex(r"\*\+\?") == Concat((Char("*"), Char("+"), Char("?")))


def test_escape_controls():
    assert parse_regex(r"a\nb") == Concat((Char("a"), Char("\n"), Char("b")))


# ---------- 边界 ----------

def test_empty_alt_branch():
    assert parse_regex("a|") == Alt((Char("a"), Empty()))


def test_empty_group():
    assert parse_regex("()") == Empty()


# ---------- 错误报告 ----------

@pytest.mark.parametrize("bad", ["(", "(a", "a)", "a[", "[", "*a", "(a|b", "?a"])
def test_malformed_patterns(bad):
    with pytest.raises(RegexError):
        parse_regex(bad)
