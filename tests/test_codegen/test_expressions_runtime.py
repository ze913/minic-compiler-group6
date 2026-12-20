"""Issue #19：整数表达式与比较的运行语义（测试专用 MCJIT 驱动）。"""

from __future__ import annotations

import pytest

from src.parsegen import ast_nodes as A
from tests.test_codegen.jit_harness import run_program


def _id(name: str) -> dict:
    return A.id_node(name, line=1, col=1)


def _decl(name: str, init: dict | None = None) -> dict:
    return A.var_decl(name, init, 1, 1)


def _write(expr: dict) -> dict:
    return A.write(expr)


def test_arithmetic_tree_precedence_and_left_associativity() -> None:
    program = [
        # ((10 - 3) - 2) = 5；若错误地按右结合会是 9。
        _write(A.binary("-", A.binary("-", A.num(10), A.num(3)), A.num(2))),
        # 2 + (3 * 4) = 14，先乘后加。
        _write(A.binary("+", A.num(2), A.binary("*", A.num(3), A.num(4)))),
        # (2 + 3) * 4 = 20，括号结构由 AST 给出，必须按子树求值。
        _write(A.binary("*", A.binary("+", A.num(2), A.num(3)), A.num(4))),
    ]

    assert run_program(program) == (0, "5\n14\n20\n")


def test_add_sub_mul_and_signed_division_with_negative_values() -> None:
    neg = lambda value: A.binary("-", A.num(0), value)
    program = [
        _write(A.binary("+", A.num(7), A.num(8))),             # 15
        _write(A.binary("-", A.num(3), A.num(5))),             # -2
        _write(A.binary("*", neg(A.num(4)), A.num(3))),        # -12
        _write(A.binary("/", A.num(7), A.num(2))),             # 3（向零截断）
        _write(A.binary("/", neg(A.num(7)), A.num(2))),        # -3，不是无符号除法
        _write(A.binary("/", A.num(7), neg(A.num(2)))),        # -3
        _write(A.binary("/", neg(A.num(7)), neg(A.num(2)))),   # 3
        _write(A.binary("+", A.binary("-", A.num(20), A.num(8)), neg(A.num(3)))),  # 9
    ]

    assert run_program(program) == (0, "15\n-2\n-12\n3\n-3\n-3\n3\n9\n")


def _six_comparisons(left_name: str, right_name: str) -> list[dict]:
    return [
        _write(A.rel(op, _id(left_name), _id(right_name)))
        for op in ("<", ">", "==", "!=", "<=", ">=")
    ]


def test_all_comparisons_true_false_values_when_left_is_smaller() -> None:
    program = [_decl("a", A.num(3)), _decl("b", A.num(5))]
    program.extend(_six_comparisons("a", "b"))

    # <  >  == != <= >=
    assert run_program(program) == (0, "1\n0\n0\n1\n1\n0\n")


def test_all_comparisons_at_equality_boundary() -> None:
    program = [_decl("a", A.num(4)), _decl("b", A.num(4))]
    program.extend(_six_comparisons("a", "b"))

    assert run_program(program) == (0, "0\n0\n1\n0\n1\n1\n")


def test_comparisons_use_signed_order_for_negative_integers() -> None:
    program = [_decl("a", A.binary("-", A.num(0), A.num(5))), _decl("b", A.num(2))]
    program.extend(_six_comparisons("a", "b"))

    # 若误用 unsigned，-5 会被当作大正数，< 和 <= 的结果就会反过来。
    assert run_program(program) == (0, "1\n0\n0\n1\n1\n0\n")


def test_comparison_result_is_i32_zero_or_one_usable_in_assignments_and_init() -> None:
    program = [
        _decl("a", A.num(7)),
        _decl("b", A.num(7)),
        _decl("is_smaller", A.rel("<", _id("a"), _id("b"))),  # 初始化接收 i1→i32
        _decl("flag"),
        A.assign("flag", A.rel("==", _id("a"), _id("b")), 1, 1),
        _write(_id("is_smaller")),
        _write(_id("flag")),
        _write(A.binary("+", _id("flag"), A.num(10))),  # 比较结果确实可作为 i32 运算
    ]

    assert run_program(program) == (0, "0\n1\n11\n")


@pytest.mark.parametrize(
    ("literal", "expected"),
    [(0, "0\n"), (42, "42\n"), (2147483647, "2147483647\n")],
)
def test_integer_constant_returns_main_zero_and_prints_signed_decimal(
    literal: int, expected: str
) -> None:
    assert run_program([_write(A.num(literal))]) == (0, expected)
