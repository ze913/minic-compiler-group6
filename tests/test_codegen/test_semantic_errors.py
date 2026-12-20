"""Issue #18 / C2：语义检查与公开语义诊断的验收测试。"""

from __future__ import annotations

import pytest
from llvmlite import binding

from src.codegen import SemanticError, generate_ir
from src.codegen.errors import SemanticError as ErrorsSemanticError
from src.codegen.semantic import SemanticAnalyzer, analyze_program
from src.codegen.symbols import UndefinedSymbolError
from src.parsegen import ast_nodes as A


def _error_of(program: list[dict]) -> SemanticError:
    with pytest.raises(SemanticError) as exc_info:
        generate_ir(program)
    return exc_info.value


# ----------------------------------------------------------------------
# 公开接口与统一诊断格式
# ----------------------------------------------------------------------


def test_semantic_error_is_publicly_importable_from_package() -> None:
    assert SemanticError is ErrorsSemanticError
    assert issubclass(SemanticError, Exception)


def test_undeclared_error_text_has_no_trailing_newline_and_exposes_fields() -> None:
    error = _error_of([A.write(A.id_node("missing", line=2, col=7))])

    assert str(error) == "[语义错误] line 2, col 7: 未声明的变量 'missing'"
    assert "\n" not in str(error)
    assert error.message == "未声明的变量 'missing'"
    assert error.line == 2
    assert error.col == 7
    assert error.name == "missing"


def test_error_formatter_allows_column_to_be_omitted() -> None:
    error = SemanticError("描述", line=7)

    assert str(error) == "[语义错误] line 7: 描述"
    assert error.col is None


def test_generate_ir_can_raise_public_semantic_error(capsys: pytest.CaptureFixture[str]) -> None:
    error = _error_of([A.write(A.id_node("x", 1, 7))])

    assert type(error) is SemanticError
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


# ----------------------------------------------------------------------
# 未声明变量：覆盖每个可以引用变量名的位置
# ----------------------------------------------------------------------


def test_undeclared_variable_in_write_expression() -> None:
    error = _error_of([A.write(A.id_node("missing", line=3, col=9))])
    assert str(error) == "[语义错误] line 3, col 9: 未声明的变量 'missing'"


def test_undeclared_assignment_target_reports_assignment_name_token() -> None:
    error = _error_of([A.assign("ghost", A.num(1), line=4, col=3)])
    assert str(error) == "[语义错误] line 4, col 3: 未声明的变量 'ghost'"


def test_undeclared_assignment_rhs_reports_the_id_that_was_read() -> None:
    program = [
        A.var_decl("x", None, line=1, col=5),
        A.assign("x", A.id_node("ghost", line=2, col=9), line=2, col=1),
    ]
    error = _error_of(program)
    assert str(error) == "[语义错误] line 2, col 9: 未声明的变量 'ghost'"


def test_undeclared_read_target_reports_read_name_token() -> None:
    error = _error_of([A.read("ghost", line=5, col=8)])
    assert str(error) == "[语义错误] line 5, col 8: 未声明的变量 'ghost'"


def test_undeclared_id_in_variable_initializer() -> None:
    program = [
        A.var_decl(
            "x",
            A.id_node("ghost", line=2, col=13),
            line=1,
            col=5,
        )
    ]
    error = _error_of(program)
    assert str(error) == "[语义错误] line 2, col 13: 未声明的变量 'ghost'"


@pytest.mark.parametrize(
    "make_expr",
    [
        lambda bad: A.binary("+", A.num(1), bad),
        lambda bad: A.binary("-", A.num(1), bad),
        lambda bad: A.binary("*", A.num(1), bad),
        lambda bad: A.binary("/", A.num(1), bad),
        lambda bad: A.rel("<", A.num(1), bad),
        lambda bad: A.rel(">=", A.num(1), bad),
    ],
)
def test_undeclared_id_nested_in_arithmetic_or_relation(make_expr) -> None:
    bad = A.id_node("ghost", line=6, col=17)
    program = [A.write(make_expr(bad))]

    error = _error_of(program)

    assert str(error) == "[语义错误] line 6, col 17: 未声明的变量 'ghost'"
    assert error.name == "ghost"


def test_declaration_is_not_visible_before_its_statement() -> None:
    program = [
        A.write(A.id_node("x", line=1, col=7)),
        A.var_decl("x", A.num(1), line=2, col=5),
    ]
    error = _error_of(program)
    assert str(error) == "[语义错误] line 1, col 7: 未声明的变量 'x'"


def test_inner_name_is_not_visible_after_compound_ends() -> None:
    program = [
        A.var_decl("x", A.num(1), line=1, col=5),
        A.compound([A.var_decl("inner", A.num(2), line=2, col=9)]),
        A.write(A.id_node("inner", line=3, col=7)),
    ]
    error = _error_of(program)
    assert str(error) == "[语义错误] line 3, col 7: 未声明的变量 'inner'"


# ----------------------------------------------------------------------
# 重复声明：仅当前作用域，且先于初始化表达式检查
# ----------------------------------------------------------------------


def test_duplicate_declaration_in_same_scope_reports_second_name() -> None:
    program = [
        A.var_decl("x", A.num(1), line=1, col=5),
        A.var_decl("x", A.num(2), line=2, col=9),
    ]
    error = _error_of(program)

    assert str(error) == "[语义错误] line 2, col 9: 重复声明的变量 'x'"
    assert error.message == "重复声明的变量 'x'"
    assert (error.line, error.col, error.name) == (2, 9, "x")


def test_duplicate_declaration_without_initializer_is_also_an_error() -> None:
    program = [
        A.var_decl("x", None, line=2, col=5),
        A.var_decl("x", None, line=3, col=5),
    ]
    error = _error_of(program)
    assert str(error) == "[语义错误] line 3, col 5: 重复声明的变量 'x'"


def test_duplicate_in_nested_block_is_reported_inside_that_block_only() -> None:
    program = [
        A.var_decl("x", A.num(1), line=1, col=5),
        A.compound(
            [
                A.var_decl("x", A.num(2), line=3, col=9),
                A.var_decl("x", A.num(3), line=4, col=9),
            ]
        ),
    ]
    error = _error_of(program)
    assert str(error) == "[语义错误] line 4, col 9: 重复声明的变量 'x'"


def test_duplicate_in_outer_scope_after_inner_block_ends() -> None:
    program = [
        A.var_decl("x", A.num(1), line=1, col=5),
        A.compound([A.var_decl("x", A.num(2), line=2, col=9)]),
        A.var_decl("x", A.num(3), line=3, col=5),
    ]
    error = _error_of(program)
    assert str(error) == "[语义错误] line 3, col 5: 重复声明的变量 'x'"


def test_duplicate_is_reported_before_initializer_is_checked() -> None:
    program = [
        A.var_decl("x", None, line=1, col=5),
        A.var_decl(
            "x",
            A.id_node("ghost", line=2, col=20),
            line=2,
            col=5,
        ),
    ]
    error = _error_of(program)
    # 第二个声明名 x 在源码中早于初始化里的 ghost；应报重复声明。
    assert str(error) == "[语义错误] line 2, col 5: 重复声明的变量 'x'"


def test_duplicate_in_sibling_scope_is_not_duplicate() -> None:
    program = [
        A.compound([A.var_decl("x", A.num(1), line=1, col=9)]),
        A.compound([A.var_decl("x", A.num(2), line=2, col=9)]),
    ]
    # 两个块各自是新的作用域，都可以声明自己的独立 x。
    analyze_program(program)
    module = generate_ir(program)
    assert isinstance(module, binding.ModuleRef)
    assert module.verify() is None


def test_nested_same_name_shadowing_is_legal() -> None:
    program = [
        A.var_decl("x", A.num(1), line=1, col=5),
        A.compound(
            [
                A.var_decl("x", A.num(2), line=2, col=9),
                A.var_decl("seen_inner", A.id_node("x", line=3, col=23), line=3, col=9),
            ]
        ),
        A.var_decl("seen_outer", A.id_node("x", line=4, col=23), line=4, col=5),
    ]

    analyze_program(program)
    module = generate_ir(program)

    assert isinstance(module, binding.ModuleRef)
    assert module.verify() is None


# ----------------------------------------------------------------------
# 首错顺序、完整 AST 覆盖与作用域清理
# ----------------------------------------------------------------------


def test_reports_only_first_error_in_source_order() -> None:
    # 契约联调样例：第一行合法；第二行 y 是首个错误；第三行 z 不再报告。
    program = [
        A.var_decl("x", None, line=1, col=5),
        A.write(A.id_node("y", line=2, col=7)),
        A.write(A.id_node("z", line=3, col=7)),
    ]
    error = _error_of(program)
    assert str(error) == "[语义错误] line 2, col 7: 未声明的变量 'y'"


def test_assign_target_is_checked_before_rhs_in_source_order() -> None:
    program = [
        A.assign(
            "target_ghost",
            A.id_node("rhs_ghost", line=3, col=20),
            line=3,
            col=1,
        )
    ]
    error = _error_of(program)
    assert error.name == "target_ghost"
    assert str(error) == "[语义错误] line 3, col 1: 未声明的变量 'target_ghost'"


def test_left_operand_error_wins_over_later_right_operand_error() -> None:
    expr = A.binary(
        "+",
        A.id_node("left_ghost", line=5, col=9),
        A.id_node("right_ghost", line=5, col=20),
    )
    error = _error_of([A.write(expr)])
    assert error.name == "left_ghost"


def _all_node_kinds_valid_program() -> list[dict]:
    """覆盖 7 种语句、4 种表达式且所有名字都已声明的合法程序。"""

    return [
        A.var_decl("x", A.num(1), line=1, col=5),
        A.var_decl("y", None, line=2, col=5),
        A.assign(
            "y",
            A.binary("+", A.id_node("x", line=3, col=9), A.num(2)),
            line=3,
            col=1,
        ),
        A.read("y", line=4, col=6),
        A.if_stmt(
            A.rel("<", A.id_node("y", line=5, col=8), A.num(10)),
            [A.write(A.id_node("y", line=5, col=17))],
            [A.compound([A.write(A.num(0))])],
        ),
        A.while_stmt(
            A.rel(">", A.id_node("y", line=7, col=11), A.num(0)),
            [
                A.assign(
                    "y",
                    A.binary("-", A.id_node("y", line=8, col=13), A.num(1)),
                    line=8,
                    col=9,
                )
            ],
        ),
    ]


def test_semantic_analysis_and_codegen_accept_valid_full_ast() -> None:
    program = _all_node_kinds_valid_program()

    assert analyze_program(program) is None
    # #19 接入全量翻译后，这份覆盖全部节点的合法程序也应生成合法模块。
    module = generate_ir(program)
    assert isinstance(module, binding.ModuleRef)
    assert module.verify() is None


@pytest.mark.parametrize(
    ("program", "expected"),
    [
        (
            [A.write(A.binary("+", A.id_node("left", 2, 7), A.num(1)))],
            "[语义错误] line 2, col 7: 未声明的变量 'left'",
        ),
        (
            [A.write(A.rel("==", A.num(1), A.id_node("right", 2, 13)))],
            "[语义错误] line 2, col 13: 未声明的变量 'right'",
        ),
        (
            [A.if_stmt(A.id_node("flag", 3, 8), [A.write(A.num(1))])],
            "[语义错误] line 3, col 8: 未声明的变量 'flag'",
        ),
        (
            [
                A.if_stmt(
                    A.num(1),
                    [A.write(A.id_node("ghost_then", 4, 11))],
                )
            ],
            "[语义错误] line 4, col 11: 未声明的变量 'ghost_then'",
        ),
        (
            [
                A.if_stmt(
                    A.num(1),
                    [A.write(A.num(1))],
                    [A.write(A.id_node("ghost_else", 5, 18))],
                )
            ],
            "[语义错误] line 5, col 18: 未声明的变量 'ghost_else'",
        ),
        (
            [
                A.while_stmt(
                    A.rel("<", A.id_node("ghost_cond", 6, 12), A.num(3)),
                    [A.write(A.num(1))],
                )
            ],
            "[语义错误] line 6, col 12: 未声明的变量 'ghost_cond'",
        ),
        (
            [
                A.while_stmt(
                    A.num(1),
                    [A.assign("ghost_body", A.num(1), 7, 15)],
                )
            ],
            "[语义错误] line 7, col 15: 未声明的变量 'ghost_body'",
        ),
    ],
)
def test_undeclared_is_checked_in_all_control_flow_and_expression_constructs(
    program: list[dict], expected: str
) -> None:
    # 公开入口先做语义检查，所有这些构造中的未声明引用都要被报告。
    error = _error_of(program)
    assert str(error) == expected


def test_semantic_check_pops_nested_scopes_after_error() -> None:
    analyzer = SemanticAnalyzer()
    program = [
        A.var_decl("outer", None, line=1, col=5),
        A.compound(
            [
                A.var_decl("inner", None, line=2, col=9),
                A.write(A.id_node("ghost", line=3, col=11)),
            ]
        ),
    ]

    with pytest.raises(SemanticError):
        analyzer.analyze(program)

    assert analyzer.symbols.depth == 1
    assert analyzer.symbols.lookup("outer") is None
    with pytest.raises(UndefinedSymbolError):
        analyzer.symbols.lookup("inner")
