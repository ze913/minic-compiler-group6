"""Issue #19 / C3：完整 AST → LLVM IR 的结构验收。"""

from __future__ import annotations

import re

from llvmlite import binding

from src.codegen import generate_ir
from src.parsegen import ast_nodes as A


def _id(name: str) -> dict:
    return A.id_node(name, line=1, col=1)


def _complete_program() -> list[dict]:
    """包含全部 7 种语句和 4 种表达式节点的合法程序。"""

    return [
        A.var_decl("n", A.num(4), 1, 5),
        A.var_decl("total", None, 2, 5),
        A.var_decl("flag", None, 3, 5),
        A.assign(
            "total",
            A.binary("+", _id("n"), A.binary("*", A.num(2), A.num(3))),
            4,
            1,
        ),
        A.assign("flag", A.rel(">=", _id("total"), A.num(0)), 5, 1),
        A.read("n", 6, 6),
        A.if_stmt(
            A.rel("!=", _id("flag"), A.num(0)),
            [
                A.compound(
                    [
                        A.write(_id("total")),
                        A.write(A.binary("/", _id("total"), A.num(2))),
                    ]
                )
            ],
            [A.write(A.binary("-", _id("total"), A.num(1)))],
        ),
        A.while_stmt(
            A.rel(">", _id("n"), A.num(0)),
            [A.assign("n", A.binary("-", _id("n"), A.num(1)), 9, 9)],
        ),
    ]


def _allocas(ir_text: str) -> list[str]:
    return re.findall(r"^\s*(%[\w.$]+) = alloca i32\b", ir_text, re.MULTILINE)


def test_all_ast_node_kinds_generate_a_verified_module() -> None:
    module = generate_ir(_complete_program())

    assert isinstance(module, binding.ModuleRef)
    assert module.verify() is None
    text = str(module)
    assert "define i32 @main()" in text
    assert re.search(r"\bret i32 0\b", text)


def test_arithmetic_nodes_map_to_add_sub_mul_and_signed_sdiv() -> None:
    program = [
        A.var_decl("a", A.num(20), 1, 5),
        A.var_decl("b", A.num(6), 2, 5),
        A.var_decl("r", None, 3, 5),
        A.assign("r", A.binary("+", _id("a"), _id("b")), 4, 1),
        A.assign("r", A.binary("-", _id("a"), _id("b")), 5, 1),
        A.assign("r", A.binary("*", _id("a"), _id("b")), 6, 1),
        A.assign("r", A.binary("/", _id("a"), _id("b")), 7, 1),
        A.write(_id("r")),
    ]
    text = str(generate_ir(program))

    for instruction in ("add", "sub", "mul", "sdiv"):
        assert re.search(rf"\b{instruction} i32\b", text), instruction
    assert not re.search(r"\budiv i32\b", text)


def test_all_six_relation_operators_map_to_the_required_icmp_predicates() -> None:
    expected = {
        "<": "slt",
        ">": "sgt",
        "==": "eq",
        "!=": "ne",
        "<=": "sle",
        ">=": "sge",
    }
    program = [
        A.var_decl("a", A.num(3), 1, 5),
        A.var_decl("b", A.num(5), 2, 5),
    ]
    for offset, op in enumerate(expected):
        program.append(A.write(A.rel(op, _id("a"), _id("b"))))

    text = str(generate_ir(program))

    for op, predicate in expected.items():
        assert re.search(
            rf"\bicmp {predicate} i32\b", text
        ), f"{op} 应生成 icmp {predicate}"
        assert predicate in text
    assert len(re.findall(r"\bicmp (?:slt|sgt|eq|ne|sle|sge) i32\b", text)) == 6
    # 比较结果是 i1，必须转成语言统一的 i32 后才能传给 printf。
    zei = re.findall(r"^\s*(%[\w.$]+) = zext i1 (%[\w.$]+) to i32$", text, re.MULTILINE)
    assert len(zei) == 6
    assert len(re.findall(r"call i32 \(i8\*, \.\.\.\) @printf", text)) == 6


def test_control_flow_uses_alloca_load_store_and_never_emits_phi() -> None:
    program = [
        A.var_decl("i", A.num(0), 1, 5),
        A.var_decl("sum", A.num(0), 2, 5),
        A.while_stmt(
            A.rel("<", _id("i"), A.num(3)),
            [
                A.compound(
                    [
                        A.var_decl("local", A.id_node("i", 4, 9), 4, 9),
                        A.if_stmt(
                            A.rel(">=", _id("local"), A.num(0)),
                            [A.assign("sum", A.binary("+", _id("sum"), _id("local")), 5, 9)],
                        ),
                    ]
                ),
                A.assign("i", A.binary("+", _id("i"), A.num(1)), 6, 9),
            ],
        ),
        A.write(_id("sum")),
    ]
    text = str(generate_ir(program))
    entry_text, rest = text.split("start:", 1)

    allocated = _allocas(entry_text)
    assert len(allocated) == 3  # i、sum 和循环体内每次迭代重新初始化的 local
    assert "alloca" not in rest
    assert " phi " not in text
    assert len([name for name in allocated if name.startswith("%local.addr")]) == 1
    assert "load i32, i32*" in text
    # 循环体每次执行都会重新初始化同一个 local 槽。
    local_slot = next(name for name in allocated if name.startswith("%local.addr"))
    assert f"store i32" in text and f", i32* {local_slot}" in text


def test_runtime_declarations_and_format_constants_are_only_added_on_demand() -> None:
    pure_arithmetic = [
        A.var_decl("a", A.num(2), 1, 5),
        A.var_decl("b", A.num(3), 2, 5),
        A.var_decl("c", A.binary("*", _id("a"), _id("b")), 3, 5),
    ]
    pure_text = str(generate_ir(pure_arithmetic))
    assert "@printf" not in pure_text
    assert "@scanf" not in pure_text
    assert "@fmt." not in pure_text

    io_program = [
        A.var_decl("x", None, 1, 5),
        A.read("x", 2, 6),
        A.write(A.id_node("x", 3, 7)),
    ]
    io_text = str(generate_ir(io_program))
    assert "declare i32 @scanf(i8*, ...)" in io_text
    assert "declare i32 @printf(i8*, ...)" in io_text
    assert '@fmt.read = internal constant [3 x i8] c"%d\\00"' in io_text
    assert '@fmt.write = internal constant [4 x i8] c"%d\\0A\\00"' in io_text


def test_same_generator_supports_nested_blocks_with_unique_labels() -> None:
    program = [
        A.if_stmt(
            A.num(1),
            [
                A.if_stmt(
                    A.num(0),
                    [A.write(A.num(1))],
                    [A.write(A.num(2))],
                ),
                A.while_stmt(A.num(0), [A.write(A.num(3))]),
            ],
            [A.write(A.num(4))],
        )
    ]
    text = str(generate_ir(program))

    # 每个由 if/while 新建的基本块标签都应唯一。
    labels = re.findall(r"^([A-Za-z][\w.$]*):\s*(?:;.*)?$", text, re.MULTILINE)
    block_labels = [label for label in labels if label not in {"entry", "start"}]
    assert len(block_labels) == len(set(block_labels))
    # 外层 if、内层 if、while 共 9 个分支/汇合块，加上 entry/start。
    assert len(block_labels) == 9
