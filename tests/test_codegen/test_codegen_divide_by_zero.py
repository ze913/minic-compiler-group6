"""Issue #49：整数除零的 C 侧保护、返回码与运行语义。"""

from __future__ import annotations

import re

import pytest
from llvmlite import binding

from src.codegen import (
    DIVIDE_BY_ZERO_EXIT_CODE,
    DIVIDE_BY_ZERO_MESSAGE,
    generate_ir,
)
from src.parsegen import ast_nodes as A
from tests.test_codegen.jit_harness import run_program


def _id(name: str) -> dict:
    return A.id_node(name, line=1, col=1)


def _decl(name: str, init: dict | None = None) -> dict:
    return A.var_decl(name, init, 1, 1)


def _write(expr: dict) -> dict:
    return A.write(expr)


def _div(left: dict, right: dict) -> dict:
    return A.binary("/", left, right)


def test_runtime_error_contract_constants_are_public() -> None:
    assert DIVIDE_BY_ZERO_EXIT_CODE == 1
    assert DIVIDE_BY_ZERO_MESSAGE == "[运行时错误] 除数为 0"


def test_division_ir_checks_zero_before_sdiv_and_error_block_returns_reserved_code() -> None:
    program = [
        _decl("x"),
        A.read("x", 1, 1),
        _write(_div(A.num(100), _id("x"))),
    ]

    module = generate_ir(program)

    assert isinstance(module, binding.ModuleRef)
    assert module.verify() is None
    text = str(module)
    assert re.search(r"icmp eq i32 %[\w.$]+, 0$", text, re.MULTILINE)
    assert re.search(
        r"br i1 %[\w.$]+, label %div\.zero\.\d+, label %div\.ok\.\d+", text
    )
    zero_block = re.search(
        r"^div\.zero\.\d+:[^\n]*\n\s*([^\n]+)", text, re.MULTILINE
    )
    ok_block = re.search(
        r"^div\.ok\.\d+:[^\n]*\n\s*([^\n]+)", text, re.MULTILINE
    )
    assert zero_block is not None and zero_block.group(1).strip() == "ret i32 1"
    assert ok_block is not None
    assert "sdiv i32" in ok_block.group(1)
    # sdiv 只在 ok 块；它之后的错误块只有 return，绝不能执行 sdiv。
    assert text.count("sdiv i32") == 1
    tail = text[text.rfind("div.zero."):]
    assert "sdiv i32" not in tail
    # 不新增运行库依赖，仍只有 scanf/printf。
    assert set(re.findall(r"declare i32 @(\w+)\(", text)) == {"scanf", "printf"}


def test_explicit_zero_divisor_returns_error_code_without_output() -> None:
    program = [_write(_div(A.num(10), A.num(0)))]

    assert run_program(program) == (DIVIDE_BY_ZERO_EXIT_CODE, "")


def test_runtime_zero_from_input_returns_error_code() -> None:
    program = [
        _decl("x"),
        A.read("x", 1, 1),
        _write(_div(A.num(10), _id("x"))),
    ]

    assert run_program(program, "0\n") == (DIVIDE_BY_ZERO_EXIT_CODE, "")


@pytest.mark.parametrize(
    "denominator",
    [
        lambda: A.binary("-", A.num(5), A.num(5)),
        lambda: A.binary("-", _id("x"), A.num(5)),
        lambda: A.binary("*", A.binary("-", _id("x"), A.num(5)), A.num(3)),
    ],
)
def test_computed_runtime_zero_denominator_is_detected(denominator) -> None:
    program = [
        _decl("x", A.num(5)),
        _write(_div(A.num(10), denominator())),
    ]

    assert run_program(program) == (DIVIDE_BY_ZERO_EXIT_CODE, "")


def test_writes_before_error_survive_failing_expression_is_suppressed_and_later_code_stops() -> None:
    program = [
        _write(A.num(5)),
        _write(_div(A.num(10), A.num(0))),
        _write(A.num(9)),
    ]

    # 5 已经输出；失败的 write 不能输出任何值；后面的 9 永远不到达。
    assert run_program(program) == (DIVIDE_BY_ZERO_EXIT_CODE, "5\n")


def test_division_error_inside_larger_expression_aborts_before_outer_operation() -> None:
    program = [
        _write(
            A.binary(
                "+",
                A.num(1),
                A.binary("*", A.num(2), _div(A.num(10), A.num(0))),
            )
        ),
        _write(A.num(99)),
    ]

    assert run_program(program) == (DIVIDE_BY_ZERO_EXIT_CODE, "")


@pytest.mark.parametrize(
    "program",
    [
        [
            A.if_stmt(A.num(0), [_write(_div(A.num(1), A.num(0)))]),
            _write(A.num(9)),
        ],
        [
            A.while_stmt(A.num(0), [_write(_div(A.num(1), A.num(0)))]),
            _write(A.num(9)),
        ],
    ],
)
def test_division_in_unexecuted_branch_or_loop_is_not_an_error(program: list[dict]) -> None:
    # 除法是运行时检查：编译合法，未执行到就不应终止程序。
    assert run_program(program) == (0, "9\n")


def test_division_in_executed_condition_reports_before_branch_body() -> None:
    program = [
        A.if_stmt(
            A.rel(">", _div(A.num(10), A.num(0)), A.num(0)),
            [_write(A.num(1))],
            [_write(A.num(2))],
        ),
        _write(A.num(9)),
    ]

    assert run_program(program) == (DIVIDE_BY_ZERO_EXIT_CODE, "")


def test_zero_denominator_on_later_loop_iteration_stops_immediately() -> None:
    program = [
        _decl("d", A.num(2)),
        A.while_stmt(
            A.rel(">=", _id("d"), A.num(0)),
            [
                A.compound(
                    [
                        _write(_div(A.num(10), _id("d"))),
                        A.assign("d", A.binary("-", _id("d"), A.num(1)), 1, 1),
                    ]
                )
            ],
        ),
        _write(A.num(99)),
    ]

    # d=2 输出5，d=1 输出10；d=0 时保护触发，后面的 write(99) 不执行。
    assert run_program(program) == (DIVIDE_BY_ZERO_EXIT_CODE, "5\n10\n")


def test_nonzero_and_zero_numerator_division_still_work() -> None:
    program = [
        _write(_div(A.num(0), A.num(5))),                           # 0
        _write(_div(A.num(7), A.num(2))),                           # 3
        _write(_div(A.binary("-", A.num(0), A.num(7)), A.num(2))),  # -3
        _write(_div(A.num(7), A.binary("-", A.num(0), A.num(2)))),  # -3
    ]

    assert run_program(program) == (0, "0\n3\n-3\n-3\n")


def test_nested_nonzero_divisions_use_independent_safe_blocks() -> None:
    # 100 / (20 / (2 + 3)) = 100 / 4 = 25；两个除法各自有保护块且都应走 ok。
    program = [
        _write(
            _div(
                A.num(100),
                _div(A.num(20), A.binary("+", A.num(2), A.num(3))),
            )
        )
    ]
    text = str(generate_ir(program))

    assert text.count("sdiv i32") == 2
    assert len(re.findall(r"^div\.zero\.\d+:", text, re.MULTILINE)) == 2
    assert run_program(program) == (0, "25\n")
