"""Issue #17 / C1 验收：嵌套块中的同名变量得到独立 IR 槽位。"""

from __future__ import annotations

import re

import pytest
from llvmlite import binding

from src.codegen import generate_ir
from src.codegen.generator import IRGenerator
from src.codegen.symbols import UndefinedSymbolError
from src.parsegen import ast_nodes as A

_ALLOCA = re.compile(r"^\s*(%[\w.$]+) = alloca i32\b", re.MULTILINE)
_LOAD_FROM = re.compile(r"\bload i32, i32\* (%[\w.$]+)")
_LOAD = re.compile(r"^\s*(%[\w.$]+) = load i32, i32\* (%[\w.$]+)", re.MULTILINE)


def _allocas(ir_text: str) -> list[str]:
    return _ALLOCA.findall(ir_text)


def test_empty_program_returns_verified_module_ref() -> None:
    module = generate_ir([])

    assert isinstance(module, binding.ModuleRef)
    assert module.verify() is None
    text = str(module)
    assert "define i32 @main()" in text
    assert re.search(r"\bret i32 0\b", text)
    assert _allocas(text) == []


def test_each_call_builds_an_independent_module_and_symbol_table() -> None:
    first = generate_ir([A.var_decl("x", A.num(1), 1, 5)])
    second = generate_ir([A.var_decl("x", A.num(2), 1, 5)])

    assert isinstance(first, binding.ModuleRef)
    assert isinstance(second, binding.ModuleRef)
    assert first is not second
    assert _allocas(str(first)) == ["%x.addr"]
    assert _allocas(str(second)) == ["%x.addr"]
    assert first.verify() is None
    assert second.verify() is None


def test_nested_same_name_declarations_get_distinct_entry_slots_and_uses_resolve() -> None:
    # int x = 1;
    # {
    #     int x = 2;
    #     int inner_copy = x;   // 必须读内层 x
    # }
    # int outer_copy = x;       // 内层已退栈，必须读外层 x
    program = [
        A.var_decl("x", A.num(1), 1, 5),
        A.compound(
            [
                A.var_decl("x", A.num(2), 3, 9),
                A.var_decl("inner_copy", A.id_node("x", 4, 22), 4, 9),
            ]
        ),
        A.var_decl("outer_copy", A.id_node("x", 6, 20), 6, 5),
    ]

    module = generate_ir(program)
    assert module.verify() is None
    text = str(module)

    slots = _allocas(text)
    assert len(slots) == 4
    assert len(set(slots)) == 4
    outer_x, inner_x, inner_copy, outer_copy = slots

    assert f"store i32 1, i32* {outer_x}" in text
    assert f"store i32 2, i32* {inner_x}" in text
    # 两次 Id 初始化按源码顺序读取：先内层槽，再外层槽。
    assert _LOAD_FROM.findall(text) == [inner_x, outer_x]
    loads = _LOAD.findall(text)
    assert len(loads) == 2
    (first_value, first_slot), (second_value, second_slot) = loads
    assert (first_slot, second_slot) == (inner_x, outer_x)
    # 不锁死虚拟寄存器编号，只检查两次 load 的结果分别存进了对应变量。
    assert re.search(
        rf"store i32 {re.escape(first_value)}, i32\* {re.escape(inner_copy)}", text
    )
    assert re.search(
        rf"store i32 {re.escape(second_value)}, i32\* {re.escape(outer_copy)}", text
    )


def test_declaration_without_initializer_allocates_slot_and_defaults_to_zero() -> None:
    text = str(generate_ir([A.var_decl("x", None, 1, 5)]))

    slots = _allocas(text)
    assert slots == ["%x.addr"]
    # #36 确认的统一口径：无初值声明也必须确定性初始化为 0。
    assert f"store i32 0, i32* {slots[0]}" in text


def test_allocas_are_in_main_entry_not_in_nested_runtime_blocks() -> None:
    program = [
        A.compound(
            [
                A.var_decl("a", A.num(1), 1, 9),
                A.compound([A.var_decl("a", A.num(2), 2, 13)]),
            ]
        ),
        A.var_decl("b", None, 3, 5),
    ]
    text = str(generate_ir(program))
    entry_text, start_text = text.split("start:", 1)

    assert len(_allocas(entry_text)) == 3
    assert _allocas(start_text) == []
    assert "br label %start" in entry_text


def test_generator_pops_scope_when_nested_translation_raises() -> None:
    generator = IRGenerator()
    program = [
        A.var_decl("outer", None, 1, 5),
        A.compound(
            [
                A.var_decl("inner", None, 2, 9),
                # Id 查找失败：当前 #17 内部抛 UndefinedSymbolError，
                # #18 再把它转换成带源码位置的 SemanticError。
                A.var_decl("bad", A.id_node("missing", 3, 15), 3, 9),
            ]
        ),
    ]

    with pytest.raises(UndefinedSymbolError) as exc_info:
        generator.generate(program)

    assert exc_info.value.name == "missing"
    assert generator.symbols.depth == 1
    assert generator.symbols.lookup("outer").name.startswith("outer.addr")
    with pytest.raises(UndefinedSymbolError):
        generator.symbols.lookup("inner")
