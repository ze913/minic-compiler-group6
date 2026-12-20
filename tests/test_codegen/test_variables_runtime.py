"""Issue #17/#19 联验：作用域栈生成的槽位在真实运行时互不干扰。"""

from __future__ import annotations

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


def test_shadowed_variables_read_and_restore_outer_values_across_three_levels() -> None:
    program = [
        _decl("x", A.num(1)),
        _write(_id("x")),  # 1
        A.compound(
            [
                _decl("x", A.num(2)),
                _write(_id("x")),  # 2
                A.compound(
                    [
                        _decl("x", A.num(3)),
                        _write(_id("x")),  # 3
                    ]
                ),
                _write(_id("x")),  # 内层已退出，回到 2
            ]
        ),
        _write(_id("x")),  # 外层 1
    ]

    assert run_program(program) == (0, "1\n2\n3\n2\n1\n")


def test_assignment_to_inner_shadow_does_not_modify_outer_variable() -> None:
    program = [
        _decl("x", A.num(1)),
        A.compound(
            [
                _decl("x", A.num(10)),
                _assign("x", A.binary("+", _id("x"), A.num(5))),
                _write(_id("x")),  # 15
            ]
        ),
        _write(_id("x")),  # 仍是 1
    ]

    assert run_program(program) == (0, "15\n1\n")


def test_inner_block_can_assign_to_visible_outer_binding() -> None:
    program = [
        _decl("x", A.num(1)),
        A.compound([_assign("x", A.num(7))]),
        _write(_id("x")),
    ]

    assert run_program(program) == (0, "7\n")


def test_block_local_reused_in_loop_is_initialized_afresh_each_iteration() -> None:
    body = A.compound(
        [
            _decl("x", A.num(5)),
            _assign("x", A.binary("+", _id("x"), _id("i"))),
            _write(_id("x")),
            _assign("i", A.binary("+", _id("i"), A.num(1))),
        ]
    )
    program = [
        _decl("i", A.num(0)),
        A.while_stmt(A.rel("<", _id("i"), A.num(3)), [body]),
        _write(_id("i")),
    ]

    # x 的槽只有一个，但每次进入块都重新 store 5，再分别加 0、1、2。
    assert run_program(program) == (0, "5\n6\n7\n3\n")


def test_declarations_without_initializer_default_to_zero_and_are_usable() -> None:
    program = [
        _decl("a"),
        _decl("b"),
        _write(_id("a")),
        _write(_id("b")),
        _write(A.binary("+", _id("a"), _id("b"))),
    ]

    assert run_program(program) == (0, "0\n0\n0\n")


def test_uninitialized_declaration_in_loop_is_zeroed_each_iteration() -> None:
    body = A.compound(
        [
            _decl("x"),          # 每次进入块都应重新初始化为 0
            _write(_id("x")),    # 0
            _assign("x", A.binary("+", _id("x"), A.num(5))),
            _assign("i", A.binary("+", _id("i"), A.num(1))),
        ]
    )
    program = [
        _decl("i", A.num(0)),
        A.while_stmt(A.rel("<", _id("i"), A.num(3)), [body]),
        _write(_id("i")),
    ]

    # 若只在入口块分配而忘记 store 0，后续迭代会读到上一轮留下的 5。
    assert run_program(program) == (0, "0\n0\n0\n3\n")
