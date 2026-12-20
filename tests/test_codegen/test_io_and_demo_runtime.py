"""Issue #19：scanf/printf 契约与课程综合演示的运行验收。"""

from __future__ import annotations

import pytest

from src.parsegen import ast_nodes as A
from tests.test_codegen.jit_harness import run_program


def _id(name: str) -> dict:
    return A.id_node(name, line=1, col=1)


def _decl(name: str, init: dict | None = None) -> dict:
    return A.var_decl(name, init, 1, 1)


def _assign(name: str, expr: dict) -> dict:
    return A.assign(name, expr, 1, 1)


def _write(expr: dict) -> dict:
    return A.write(expr)


def test_every_write_prints_one_signed_decimal_integer_and_newline() -> None:
    program = [
        _write(A.num(42)),
        _write(A.num(0)),
        _write(A.binary("-", A.num(3), A.num(5))),
        _write(A.rel("<", A.num(2), A.num(3))),
    ]

    assert run_program(program) == (0, "42\n0\n-2\n1\n")


def test_read_writes_the_variable_address_and_accepts_negative_input() -> None:
    # C-D 规划的“平台读写冒烟”程序；-2、-1 只作为输入/计算结果出现，
    # 不依赖 mini-C 源码支持负数常量。
    program = [
        _decl("x"),
        A.read("x", 1, 1),
        _write(_id("x")),
        _write(A.binary("+", _id("x"), A.num(1))),
    ]

    assert run_program(program, "-2\n") == (0, "-2\n-1\n")


def test_multiple_reads_consume_whitespace_separated_inputs_in_order() -> None:
    program = [
        _decl("a"),
        _decl("b"),
        _decl("c"),
        A.read("a", 1, 1),
        A.read("b", 1, 1),
        A.read("c", 1, 1),
        _write(_id("a")),
        _write(_id("b")),
        _write(_id("c")),
        _write(
            A.binary(
                "+",
                A.binary("+", _id("a"), _id("b")),
                _id("c"),
            )
        ),
    ]

    assert run_program(program, "1  -2\n\t3\n") == (0, "1\n-2\n3\n2\n")


def _planned_demo() -> list[dict]:
    return [
        _decl("n"),
        _decl("s", A.num(0)),
        A.read("n", 1, 1),
        A.while_stmt(
            A.rel(">", _id("n"), A.num(0)),
            [
                _assign("s", A.binary("+", _id("s"), _id("n"))),
                _assign("n", A.binary("-", _id("n"), A.num(1))),
            ],
        ),
        A.if_stmt(
            A.rel(">", _id("s"), A.num(0)),
            [_write(_id("s"))],
            [_write(A.num(0))],
        ),
    ]


@pytest.mark.parametrize(
    ("stdin_text", "expected_output"),
    [("3\n", "6\n"), ("0\n", "0\n"), ("5\n", "15\n")],
)
def test_planned_demo_covers_read_write_loop_branch_and_assignment(
    stdin_text: str, expected_output: str
) -> None:
    assert run_program(_planned_demo(), stdin_text) == (0, expected_output)


@pytest.mark.parametrize(("n", "expected"), [("0", "1\n"), ("1", "1\n"), ("5", "120\n")])
def test_read_driven_factorial_loop_uses_multiplication(n: str, expected: str) -> None:
    program = [
        _decl("n"),
        _decl("result", A.num(1)),
        A.read("n", 1, 1),
        A.while_stmt(
            A.rel(">", _id("n"), A.num(1)),
            [
                A.compound(
                    [
                        _assign("result", A.binary("*", _id("result"), _id("n"))),
                        _assign("n", A.binary("-", _id("n"), A.num(1))),
                    ]
                )
            ],
        ),
        _write(_id("result")),
    ]

    assert run_program(program, n + "\n") == (0, expected)


def test_empty_program_returns_zero_and_writes_nothing() -> None:
    assert run_program([]) == (0, "")
