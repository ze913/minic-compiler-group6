"""Issue #13 / #14 验收测试：表驱动预测分析器 + 语法错误报告与 panic 恢复。

验收标准：
    #13 "Token 流 → AST。验收：demo 程序 AST 与手写预期 JSON 完全一致"
    #14 "按 2.5 格式，报行列号与期望符号。验收：缺分号/括号不匹配等用例断言通过"
"""

import pytest

from src.lexgen.driver import Token
from src.parsegen.grammar import Grammar
from src.parsegen.minic_ast import MINIC_ACTIONS
from src.parsegen.predictive_parser import PredictiveParser, SyntaxError_
from src.parsegen.transform import prepare_ll1_with_table


# ---------- 构造 Token 的小工具（手搓，不依赖词法分析器）----------


def _kw(name: str, line: int = 1, col: int = 1) -> Token:
    return Token("KEYWORD", name, None, line, col)


def _ident(name: str, line: int = 1, col: int = 1) -> Token:
    return Token("IDENT", name, None, line, col)


def _num(value: int, line: int = 1, col: int = 1) -> Token:
    return Token("NUMBER", str(value), value, line, col)


def _op(lexeme: str, line: int = 1, col: int = 1) -> Token:
    return Token("OP", lexeme, None, line, col)


def _delim(lexeme: str, line: int = 1, col: int = 1) -> Token:
    return Token("DELIM", lexeme, None, line, col)


def _eof(line: int = 1, col: int = 1) -> Token:
    return Token("EOF", "", None, line, col)


def _parse(tokens: list[Token]):
    """跑一遍 mini-C 全管线，返回 ParseResult。"""
    g = Grammar.from_file("rules/minic.g")
    result = prepare_ll1_with_table(g)
    parser = PredictiveParser(result.transformed, result.table, tokens, MINIC_ACTIONS)
    return parser.parse()


# ---------- 成功路径 ----------


def test_parse_single_assignment():
    """x = 1 + 2;  ⇒  [Assign(x, Binary(+, 1, 2))]"""
    tokens = [
        _ident("x"), _op("="), _num(1), _op("+"), _num(2), _delim(";"), _eof(),
    ]
    res = _parse(tokens)
    assert res.errors == []
    assert res.ast == [
        {
            "node": "Assign",
            "name": "x",
            "expr": {
                "node": "Binary",
                "op": "+",
                "left": {"node": "Num", "value": 1},
                "right": {"node": "Num", "value": 2},
            },
            "line": 1,
            "col": 1,
        }
    ]


def test_left_associativity():
    """1-2-3 必须是 (1-2)-3，不是 1-(2-3)。"""
    tokens = [
        _ident("x"), _op("="), _num(1), _op("-"), _num(2), _op("-"), _num(3),
        _delim(";"), _eof(),
    ]
    res = _parse(tokens)
    expr = res.ast[0]["expr"]
    assert expr["op"] == "-"
    assert expr["left"]["op"] == "-"        # 左边还是个减法
    assert expr["left"]["left"] == {"node": "Num", "value": 1}


def test_precedence_mul_over_add():
    """1+2*3 ⇒ Binary(+, 1, Binary(*, 2, 3))，乘法先算。"""
    tokens = [
        _ident("x"), _op("="), _num(1), _op("+"), _num(2), _op("*"), _num(3),
        _delim(";"), _eof(),
    ]
    expr = _parse(tokens).ast[0]["expr"]
    assert expr["op"] == "+"
    assert expr["right"]["op"] == "*"


def test_parentheses_override_precedence():
    """(1+2)*3 ⇒ Binary(*, Binary(+,1,2), 3)。"""
    tokens = [
        _ident("x"), _op("="),
        _delim("("), _num(1), _op("+"), _num(2), _delim(")"),
        _op("*"), _num(3), _delim(";"), _eof(),
    ]
    expr = _parse(tokens).ast[0]["expr"]
    assert expr["op"] == "*"
    assert expr["left"]["op"] == "+"


def test_var_decl_with_and_without_init():
    tokens = [
        _kw("int"), _ident("a", 1, 5), _delim(";"),
        _kw("int"), _ident("b", 2, 5), _op("="), _num(7), _delim(";"),
        _eof(),
    ]
    res = _parse(tokens)
    assert res.ast == [
        {"node": "VarDecl", "name": "a", "init": None, "line": 1, "col": 5},
        {
            "node": "VarDecl", "name": "b",
            "init": {"node": "Num", "value": 7}, "line": 2, "col": 5,
        },
    ]


def test_if_else_branches():
    """if (a) x = 1; else x = 2;  ⇒ then/else 各是 1 元素列表。"""
    tokens = [
        _kw("if"), _delim("("), _ident("a"), _delim(")"),
        _ident("x"), _op("="), _num(1), _delim(";"),
        _kw("else"),
        _ident("x"), _op("="), _num(2), _delim(";"),
        _eof(),
    ]
    res = _parse(tokens)
    assert res.errors == []
    ifn = res.ast[0]
    assert ifn["node"] == "If"
    assert ifn["then"][0]["node"] == "Assign"
    assert ifn["then"][0]["expr"] == {"node": "Num", "value": 1}
    assert ifn["else"][0]["node"] == "Assign"
    assert ifn["else"][0]["expr"] == {"node": "Num", "value": 2}


def test_if_without_else_is_none():
    tokens = [
        _kw("if"), _delim("("), _ident("a"), _delim(")"),
        _ident("x"), _op("="), _num(1), _delim(";"),
        _eof(),
    ]
    ifn = _parse(tokens).ast[0]
    assert ifn["else"] is None


def test_dangling_else_binds_to_nearest_if():
    """if (a) if (b) x = 1; else x = 2;

    else 必须跟内层 if（PDF 备注 3：else 与最近的未匹配 if 配对）。
    """
    tokens = [
        _kw("if"), _delim("("), _ident("a"), _delim(")"),
        _kw("if"), _delim("("), _ident("b"), _delim(")"),
        _ident("x"), _op("="), _num(1), _delim(";"),
        _kw("else"),
        _ident("x"), _op("="), _num(2), _delim(";"),
        _eof(),
    ]
    res = _parse(tokens)
    assert res.errors == []

    outer = res.ast[0]
    assert outer["node"] == "If"
    assert outer["else"] is None            # 外层没有 else

    inner = outer["then"][0]
    assert inner["node"] == "If"
    assert inner["else"] is not None        # 内层拿走 else
    assert inner["else"][0]["expr"] == {"node": "Num", "value": 2}


def test_while_compound_read_write():
    tokens = [
        _kw("while"), _delim("("), _ident("i"), _op("<"), _num(10), _delim(")"),
        _delim("{"),
        _kw("read"), _delim("("), _ident("x"), _delim(")"), _delim(";"),
        _kw("write"), _delim("("), _ident("x"), _delim(")"), _delim(";"),
        _delim("}"),
        _eof(),
    ]
    res = _parse(tokens)
    assert res.errors == []
    wh = res.ast[0]
    assert wh["node"] == "While"
    body = wh["body"][0]
    assert body["node"] == "Compound"
    assert [s["node"] for s in body["stmts"]] == ["Read", "Write"]
    assert body["stmts"][0] == {"node": "Read", "name": "x", "line": 1, "col": 1}


def test_rel_expression():
    tokens = [
        _ident("x"), _op("="), _ident("a"), _op(">="), _num(3), _delim(";"), _eof(),
    ]
    expr = _parse(tokens).ast[0]["expr"]
    assert expr == {
        "node": "Rel",
        "op": ">=",
        "left": {"node": "Id", "name": "a", "line": 1, "col": 1},
        "right": {"node": "Num", "value": 3},
    }


# ---------- 错误报告（Issue #14）----------


def test_missing_semicolon_reports_position():
    """x = 1  缺分号 ⇒ 在输入结束处报"期望 ';' "，带行号列号。

    错误位置是「发现错误的那个 Token」——本例是 EOF（真实词法分析器
    会把 EOF 放在源码末尾位置），所以行号跟 EOF 走。
    """
    tokens = [
        _ident("x", 4, 1), _op("=", 4, 3), _num(1, 4, 5), _eof(4, 6),
    ]
    res = _parse(tokens)
    assert res.errors, "缺分号必须报错"
    assert res.errors[0].startswith("[语法错误] line 4, col")
    assert "';'" in res.errors[0]


def test_unbalanced_paren():
    tokens = [
        _ident("x"), _op("="), _delim("("), _num(1), _delim(";"), _eof(),
    ]
    res = _parse(tokens)
    assert res.errors
    assert res.errors[0].startswith("[语法错误] line 1,")
    assert "')'" in res.errors[0]


def test_empty_expression():
    """x = ;  表达式为空。"""
    tokens = [
        _ident("x"), _op("="), _delim(";"), _eof(),
    ]
    res = _parse(tokens)
    assert res.errors
    assert res.errors[0].startswith("[语法错误] line 1,")


def test_comma_is_a_syntax_error():
    """逗号不在 37 条产生式里（Issue #36 第 5 条口径：语法拒绝逗号）。"""
    tokens = [
        _kw("int"), _ident("a"), _delim(","), _ident("b"), _delim(";"), _eof(),
    ]
    res = _parse(tokens)
    assert res.errors
    assert "',' " in res.errors[0] or "','" in res.errors[0]


def test_error_format_matches_contract():
    """2.5 节格式：[语法错误] line L, col C: 描述。"""
    tokens = [_ident("x"), _op("="), _delim(";"), _eof()]
    res = _parse(tokens)
    assert res.errors
    head = res.errors[0]
    assert head.startswith("[语法错误] line 1, col ")
    assert ": " in head


# ---------- panic 恢复：一次报多个错 ----------


def test_panic_recovery_reports_multiple_errors():
    """两条语句各自缺分号 ⇒ 应报出两条错，而不是第一条就停。

    错误位置是"发现不符合预期的那个 Token"：缺 `;` 时是下一行的 `y`
    撞上了期望的 `;`，所以报在第 2 行（和 GCC 报位置的习惯一致）。
    """
    tokens = [
        _ident("x", 1, 1), _op("="), _num(1),                 # 缺 ;
        _ident("y", 2, 1), _op("="), _num(2), _delim(";"),    # 正常
        _ident("z", 3, 1), _op("="), _num(3),                 # 缺 ;
        _eof(),
    ]
    res = _parse(tokens)
    assert len(res.errors) >= 2, f"panic 后应报多个错，实际 {res.errors}"
    assert any("';'" in e for e in res.errors), res.errors


def test_parse_result_reports_errors_not_exception():
    """默认返回 ParseResult（错误进 errors 字段），方便 D 拿到全部错误。"""
    tokens = [_ident("x"), _op("="), _delim(";"), _eof()]
    res = _parse(tokens)
    assert isinstance(res.errors, list)
    assert res.errors
