"""Issue #19：if/else、while、嵌套控制流的运行语义。"""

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


def _gt(name: str, value: int) -> dict:
    return A.rel(">", _id(name), A.num(value))


@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        (A.num(0), "2\n9\n"),                    # 零为假，走 else
        (A.num(1), "1\n9\n"),                    # 非零为真，走 then
        (A.binary("-", A.num(0), A.num(1)), "1\n9\n"),  # 负数也非零为真
        (A.rel("<", A.num(2), A.num(3)), "1\n9\n"),     # Rel 的 i32 0/1 条件
    ],
)
def test_if_else_selects_correct_branch_and_reaches_merge(
    condition: dict, expected: str
) -> None:
    program = [
        A.if_stmt(
            condition,
            [_write(A.num(1))],
            [_write(A.num(2))],
        ),
        _write(A.num(9)),  # 两条路径都必须且只能执行一次 merge 后的语句
    ]

    assert run_program(program) == (0, expected)


def test_if_without_else_does_nothing_when_condition_is_false() -> None:
    true_program = [
        A.if_stmt(A.num(1), [_write(A.num(1))]),
        _write(A.num(9)),
    ]
    false_program = [
        A.if_stmt(A.num(0), [_write(A.num(1))]),
        _write(A.num(9)),
    ]

    assert run_program(true_program) == (0, "1\n9\n")
    assert run_program(false_program) == (0, "9\n")


@pytest.mark.parametrize(
    ("condition", "expected"),
    [(A.num(1), "10\n"), (A.num(0), "20\n")],
)
def test_value_assigned_inside_chosen_branch_is_visible_after_if_merge(
    condition: dict, expected: str
) -> None:
    program = [
        _decl("x", A.num(0)),
        A.if_stmt(
            condition,
            [_assign("x", A.num(10))],
            [_assign("x", A.num(20))],
        ),
        _write(_id("x")),
    ]

    assert run_program(program) == (0, expected)


def test_if_without_else_keeps_old_value_when_branch_is_not_taken() -> None:
    program = [
        _decl("x", A.num(5)),
        A.if_stmt(
            A.num(0),
            [_assign("x", A.num(9))],
        ),
        _write(_id("x")),
    ]

    assert run_program(program) == (0, "5\n")


@pytest.mark.parametrize(
    ("outer_cond", "expected"),
    [(A.num(1), "2\n9\n"), (A.num(0), "3\n9\n")],
)
def test_nested_if_else_has_independent_branch_and_merge_blocks(
    outer_cond: dict, expected: str
) -> None:
    inner = A.if_stmt(
        A.num(0),
        [_write(A.num(1))],
        [_write(A.num(2))],
    )
    program = [
        A.if_stmt(outer_cond, [inner], [_write(A.num(3))]),
        _write(A.num(9)),
    ]

    assert run_program(program) == (0, expected)


@pytest.mark.parametrize(
    ("limit", "expected"),
    [
        (0, "99\n"),                    # 条件一开始为假，循环体零次
        (1, "0\n99\n"),                 # 一次
        (4, "0\n1\n2\n3\n99\n"),        # 多次
    ],
)
def test_while_runs_zero_once_or_many_times_then_exits_to_following_code(
    limit: int, expected: str
) -> None:
    program = [
        _decl("i", A.num(0)),
        _decl("limit", A.num(limit)),
        A.while_stmt(
            A.rel("<", _id("i"), _id("limit")),
            [
                A.compound(
                    [
                        _write(_id("i")),
                        _assign("i", A.binary("+", _id("i"), A.num(1))),
                    ]
                )
            ],
        ),
        _write(A.num(99)),
    ]

    assert run_program(program) == (0, expected)


def test_nonzero_integer_expression_is_a_true_while_condition() -> None:
    program = [
        _decl("n", A.num(3)),
        A.while_stmt(
            _id("n"),  # 直接以 i32 变量作条件：非零继续，到 0 退出
            [
                A.compound(
                    [
                        _write(_id("n")),
                        _assign("n", A.binary("-", _id("n"), A.num(1))),
                    ]
                )
            ],
        ),
        _write(A.num(0)),
    ]

    assert run_program(program) == (0, "3\n2\n1\n0\n")


def test_nested_while_and_body_block_reinitialized_each_outer_iteration() -> None:
    # 外层执行 3 次，每次内层块声明 j=2 并循环 2 次，总共把 total 加 6。
    outer_body = A.compound(
        [
            _decl("j", A.num(2)),
            A.while_stmt(
                _gt("j", 0),
                [
                    A.compound(
                        [
                            _assign("total", A.binary("+", _id("total"), A.num(1))),
                            _assign("j", A.binary("-", _id("j"), A.num(1))),
                        ]
                    )
                ],
            ),
            _assign("i", A.binary("-", _id("i"), A.num(1))),
        ]
    )
    program = [
        _decl("i", A.num(3)),
        _decl("total", A.num(0)),
        A.while_stmt(_gt("i", 0), [outer_body]),
        _write(_id("total")),
    ]

    assert run_program(program) == (0, "6\n")


def test_if_inside_while_and_code_after_loop() -> None:
    loop_body = A.compound(
        [
            A.if_stmt(
                A.rel("<", _id("i"), A.num(2)),
                [A.compound([_write(_id("i"))])],
                [A.compound([_write(A.binary("+", _id("i"), A.num(10)))])],
            ),
            _assign("i", A.binary("+", _id("i"), A.num(1))),
        ]
    )
    program = [
        _decl("i", A.num(0)),
        A.while_stmt(A.rel("<", _id("i"), A.num(4)), [loop_body]),
        _write(A.num(99)),
    ]

    assert run_program(program) == (0, "0\n1\n12\n13\n99\n")


def test_multiple_sequential_loops_restart_from_their_own_initial_values() -> None:
    def countdown(name: str, start: int) -> list[dict]:
        return [
            _decl(name, A.num(start)),
            A.while_stmt(
                _gt(name, 0),
                [
                    A.compound(
                        [
                            _write(_id(name)),
                            _assign(name, A.binary("-", _id(name), A.num(1))),
                        ]
                    )
                ],
            ),
        ]

    program = countdown("a", 2) + [_write(A.num(0))] + countdown("b", 1) + [_write(A.num(9))]

    assert run_program(program) == (0, "2\n1\n0\n1\n9\n")
