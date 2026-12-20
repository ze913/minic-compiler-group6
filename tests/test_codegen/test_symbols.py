"""Issue #17 / C1：符号表作用域栈的单元测试。"""

from __future__ import annotations

import pytest
from llvmlite import ir

from src.codegen.symbols import (
    DuplicateSymbolError,
    ScopeUnderflowError,
    SymbolTable,
    UndefinedSymbolError,
)


def _slot() -> ir.AllocaInstr:
    """创建一个真实但互不相关的 llvmlite 栈槽指针，用作绑定值。"""

    module = ir.Module()
    function = ir.Function(module, ir.FunctionType(ir.IntType(32), []), name="slot")
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    return builder.alloca(ir.IntType(32), name="slot")


def test_base_scope_can_declare_and_lookup() -> None:
    table = SymbolTable()
    outer = _slot()

    assert table.depth == 1
    table.declare("x", outer)

    assert table.lookup("x") is outer
    assert table.depth == 1


def test_inner_declaration_shadows_and_outer_is_restored_after_pop() -> None:
    table = SymbolTable()
    outer = _slot()
    inner = _slot()
    table.declare("x", outer)

    table.enter_scope()
    table.declare("x", inner)

    assert table.depth == 2
    assert table.lookup("x") is inner

    table.leave_scope()

    assert table.depth == 1
    assert table.lookup("x") is outer


def test_lookup_checks_every_scope_from_innermost_outward() -> None:
    table = SymbolTable()
    outer = _slot()
    table.declare("outer_only", outer)
    table.enter_scope()

    assert table.lookup("outer_only") is outer

    table.enter_scope()
    middle = _slot()
    table.declare("middle_only", middle)

    assert table.lookup("outer_only") is outer
    assert table.lookup("middle_only") is middle


def test_sibling_scopes_do_not_share_bindings() -> None:
    table = SymbolTable()
    first = _slot()
    second = _slot()

    table.enter_scope()
    table.declare("x", first)
    table.leave_scope()

    with pytest.raises(UndefinedSymbolError):
        table.lookup("x")

    table.enter_scope()
    # 前一个块已经弹栈，因此这里是在全新的空作用域中声明，不是重复声明。
    table.declare("x", second)
    assert table.lookup("x") is second
    table.leave_scope()


def test_three_level_shadowing_restores_each_binding_in_order() -> None:
    table = SymbolTable()
    outer, middle, inner = _slot(), _slot(), _slot()
    table.declare("x", outer)
    table.enter_scope()
    table.declare("x", middle)
    table.enter_scope()
    table.declare("x", inner)

    assert table.lookup("x") is inner
    table.leave_scope()
    assert table.lookup("x") is middle
    table.leave_scope()
    assert table.lookup("x") is outer


def test_duplicate_in_same_scope_is_rejected_without_overwriting() -> None:
    table = SymbolTable()
    original, duplicate = _slot(), _slot()
    table.declare("x", original)

    with pytest.raises(DuplicateSymbolError) as exc_info:
        table.declare("x", duplicate)

    assert exc_info.value.name == "x"
    assert table.lookup("x") is original


def test_shadowing_is_not_a_duplicate_declaration() -> None:
    table = SymbolTable()
    outer, inner = _slot(), _slot()
    table.declare("x", outer)
    table.enter_scope()

    # 不应抛 DuplicateSymbolError：当前层尚无 x。
    table.declare("x", inner)

    assert table.lookup("x") is inner


def test_scope_context_manager_pops_after_normal_exit() -> None:
    table = SymbolTable()
    outer, inner = _slot(), _slot()
    table.declare("x", outer)

    with table.scope():
        assert table.depth == 2
        table.declare("x", inner)
        assert table.lookup("x") is inner

    assert table.depth == 1
    assert table.lookup("x") is outer


def test_scope_context_manager_pops_when_body_raises() -> None:
    table = SymbolTable()
    outer, inner = _slot(), _slot()
    table.declare("x", outer)

    with pytest.raises(RuntimeError, match="boom"):
        with table.scope():
            table.declare("x", inner)
            table.declare("temporary", _slot())
            raise RuntimeError("boom")

    assert table.depth == 1
    assert table.lookup("x") is outer
    with pytest.raises(UndefinedSymbolError):
        table.lookup("temporary")


def test_base_scope_cannot_be_popped() -> None:
    table = SymbolTable()
    outer = _slot()
    table.declare("x", outer)

    with pytest.raises(ScopeUnderflowError):
        table.leave_scope()

    assert table.depth == 1
    assert table.lookup("x") is outer
