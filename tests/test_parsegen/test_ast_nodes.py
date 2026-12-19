"""Issue #15 验收测试：AST 节点设计（含接口缺口 #1 的位置信息）。

验收标准（issue 原文）：
    "统一节点结构，JSON 可序列化，供 C 使用。验收：接口契约冻结时全员确认。"
分工.md 补充验收：
    "round-trip 测试（序列化再反序列化）"

另外覆盖 C 的接口缺口 #1：
    带名字的节点（VarDecl / Assign / Read / Id）必须带 line/col，
    且位置必须是 1-based 正整数（与 Token 契约 2.1 口径一致）。
"""

import json

import pytest

from src.parsegen import ast_nodes as A


# ---------- 带位置信息的节点（接口缺口 #1 的落点）----------


def test_var_decl_without_init():
    n = A.var_decl("x", None, line=1, col=5)
    assert n == {"node": "VarDecl", "name": "x", "init": None, "line": 1, "col": 5}


def test_var_decl_with_init():
    init = A.num(5)
    n = A.var_decl("x", init, line=1, col=5)
    assert n["init"] == {"node": "Num", "value": 5}
    assert n["line"] == 1 and n["col"] == 5


def test_assign_carries_position():
    n = A.assign("x", A.num(1), line=3, col=1)
    assert n["node"] == "Assign"
    assert n["line"] == 3 and n["col"] == 1


def test_read_carries_position():
    n = A.read("x", line=6, col=6)
    assert n == {"node": "Read", "name": "x", "line": 6, "col": 6}


def test_id_carries_position():
    n = A.id_node("count", line=7, col=10)
    assert n == {"node": "Id", "name": "count", "line": 7, "col": 10}


def test_position_must_be_positive():
    with pytest.raises(A.AstError):
        A.id_node("x", line=0, col=1)
    with pytest.raises(A.AstError):
        A.id_node("x", line=1, col=0)


def test_name_must_be_nonempty():
    with pytest.raises(A.AstError):
        A.id_node("", line=1, col=1)


# ---------- 不带位置的节点 ----------


def test_num_node():
    assert A.num(42) == {"node": "Num", "value": 42}


def test_num_value_must_be_int():
    with pytest.raises(A.AstError):
        A.num("42")


def test_binary_ops():
    for op in ("+", "-", "*", "/"):
        n = A.binary(op, A.num(1), A.num(2))
        assert n["op"] == op
    with pytest.raises(A.AstError):
        A.binary("^", A.num(1), A.num(2))


def test_rel_ops():
    for op in ("<", ">", "==", "!=", "<=", ">="):
        n = A.rel(op, A.num(1), A.num(2))
        assert n["op"] == op
    with pytest.raises(A.AstError):
        A.rel("=", A.num(1), A.num(2))  # 赋值号不是关系运算符


def test_if_then_else_lists():
    """then/else 统一存语句列表，哪怕只有一条也包成 list。"""
    n = A.if_stmt(A.num(1), [A.write(A.num(1))], [A.write(A.num(2))])
    assert n["then"] == [{"node": "Write", "expr": {"node": "Num", "value": 1}}]
    assert n["else"] == [{"node": "Write", "expr": {"node": "Num", "value": 2}}]


def test_if_without_else_is_none():
    n = A.if_stmt(A.num(1), [A.write(A.num(1))])
    assert n["else"] is None


def test_while_body_list():
    n = A.while_stmt(A.num(1), [A.write(A.num(2))])
    assert n["body"] == [{"node": "Write", "expr": {"node": "Num", "value": 2}}]


def test_compound_stmts():
    n = A.compound([A.read("x", 1, 6), A.write(A.num(1))])
    assert n["node"] == "Compound"
    assert len(n["stmts"]) == 2


# ---------- validate ----------


def test_validate_accepts_good_node():
    n = A.assign("x", A.num(1), line=1, col=1)
    assert A.validate(n, expect="Stmt") is n


def test_validate_rejects_unknown_type():
    with pytest.raises(A.AstError):
        A.validate({"node": "Foo"})


def test_validate_rejects_missing_position():
    """带名字的节点缺 line/col 必须报错——这是 C 报错能带行号的前提。"""
    bad = {"node": "Id", "name": "x"}
    with pytest.raises(A.AstError):
        A.validate(bad)


def test_validate_category_check():
    with pytest.raises(A.AstError):
        A.validate(A.num(1), expect="Stmt")   # Num 是 Expr
    with pytest.raises(A.AstError):
        A.validate(A.write(A.num(1)), expect="Expr")  # Write 是 Stmt


def test_validate_program():
    prog = [
        A.var_decl("x", A.num(5), 1, 5),
        A.assign("x", A.num(1), 2, 1),
        A.write(A.id_node("x", 3, 7)),
    ]
    assert A.validate_program(prog) is prog


# ---------- JSON round-trip（#15 验收项）----------


def _demo_program() -> list:
    """构造一个覆盖全部 7 种语句 + 4 种表达式的程序。"""
    return [
        # int x = 1 + 2;
        A.var_decl("x", A.binary("+", A.num(1), A.num(2)), line=1, col=5),
        # int y;
        A.var_decl("y", None, line=2, col=5),
        # x = x * 3;
        A.assign("x", A.binary("*", A.id_node("x", 3, 5), A.num(3)), line=3, col=1),
        # if (x > 0) { y = 1; } else { y = 2; }
        A.if_stmt(
            A.rel(">", A.id_node("x", 4, 5), A.num(0)),
            [A.assign("y", A.num(1), 4, 14)],
            [A.assign("y", A.num(2), 4, 27)],
        ),
        # while (y < 10) { y = y + 1; }
        A.while_stmt(
            A.rel("<", A.id_node("y", 5, 8), A.num(10)),
            [A.assign("y", A.binary("+", A.id_node("y", 5, 18), A.num(1)), 5, 14)],
        ),
        # read(x);
        A.read("x", 6, 6),
        # write(y);
        A.write(A.id_node("y", 7, 7)),
    ]


def test_json_round_trip_program():
    """序列化再反序列化必须完全一致（#15 验收）。"""
    prog = _demo_program()
    text = A.to_json(prog)
    back = A.from_json(text)
    assert back == prog


def test_json_round_trip_preserves_position():
    """round-trip 不能把 line/col 弄丢（C 的报错行号靠它）。"""
    prog = _demo_program()
    back = A.from_json(A.to_json(prog))
    decl = back[0]
    assert decl["line"] == 1 and decl["col"] == 5
    idn = back[2]["expr"]["left"]
    assert idn["line"] == 3 and idn["col"] == 5


def test_json_round_trip_single_node():
    n = A.rel("<=", A.id_node("a", 1, 1), A.num(3))
    assert A.from_json(A.to_json(n)) == n


def test_to_json_compact_is_single_line():
    s = A.to_json_compact(A.num(1))
    assert "\n" not in s
    assert json.loads(s) == {"node": "Num", "value": 1}


def test_from_json_validates():
    """反序列化要校验，坏数据不能悄悄通过。"""
    with pytest.raises(A.AstError):
        A.from_json('{"node": "Id", "name": "x"}')  # 缺 line/col
    with pytest.raises(A.AstError):
        A.from_json('{"node": "Binary", "op": "^", "left": {"node":"Num","value":1}, "right": {"node":"Num","value":2}}')


# ---------- 与契约 2.2 的字段一致性 ----------


def test_contract_field_names():
    """字段名必须和分工.md 2.2 完全一致（name/init/expr/cond/then/else/body/stmts/op/left/right/value）。"""
    prog = _demo_program()
    decl = prog[0]
    assert set(decl.keys()) == {"node", "name", "init", "line", "col"}
    ifn = prog[3]
    assert set(ifn.keys()) == {"node", "cond", "then", "else"}
    wh = prog[4]
    assert set(wh.keys()) == {"node", "cond", "body"}
    assert prog[6].keys() == {"node", "expr"}
    bin_ = decl["init"]
    assert set(bin_.keys()) == {"node", "op", "left", "right"}
