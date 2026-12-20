"""Issue #20 / C4：IR 文本输出验收与答辩样例一致性。"""

from __future__ import annotations

from pathlib import Path

from llvmlite import binding

from src.codegen import generate_ir
from src.parsegen import ast_nodes as A
from tests.test_codegen.jit_harness import run_program

_REPO_ROOT = Path(__file__).resolve().parents[2]
_EXAMPLE_SOURCE = _REPO_ROOT / "docs" / "examples" / "minic_demo.c"
_EXAMPLE_IR = _REPO_ROOT / "docs" / "examples" / "minic_demo.ir"


def demo_ast() -> list[dict]:
    """按 docs/examples/minic_demo.c 构造 B 契约格式的 AST。"""

    return [
        A.var_decl("n", None, 1, 5),
        A.var_decl("s", A.num(0), 2, 5),
        A.read("n", 3, 6),
        A.while_stmt(
            A.rel(">", A.id_node("n", 4, 8), A.num(0)),
            [
                A.compound(
                    [
                        A.assign(
                            "s",
                            A.binary("+", A.id_node("s", 5, 9), A.id_node("n", 5, 13)),
                            5,
                            5,
                        ),
                        A.assign(
                            "n",
                            A.binary("-", A.id_node("n", 6, 9), A.num(1)),
                            6,
                            5,
                        ),
                    ]
                )
            ],
        ),
        A.if_stmt(
            A.rel(">", A.id_node("s", 8, 5), A.num(0)),
            [A.compound([A.write(A.id_node("s", 9, 11))])],
            [A.compound([A.write(A.num(0))])],
        ),
    ]


def test_str_of_generated_module_is_pure_reparseable_llvm_ir_with_main_definition() -> None:
    module = generate_ir(demo_ast())
    text = str(module)

    assert isinstance(module, binding.ModuleRef)
    assert isinstance(text, str)
    assert text.isascii()
    assert text.endswith("\n") and not text.endswith("\n\n")
    assert "\r" not in text

    # 这是纯 IR：不含 D 的展示标题、Markdown 围栏或自定义分隔线。
    assert "```" not in text
    assert "优化前" not in text and "优化后" not in text
    assert "=====" not in text

    # 恰好一个 main 定义，且是零参数 i32；不是外部声明。
    assert text.count("define i32 @main()") == 1
    assert "declare i32 @main" not in text
    assert "entry:" in text and "start:" in text
    assert "ret i32 0" in text

    # 返回的文本已经可以独立交给 LLVM 再次解析和验证，无需 C 内部对象。
    reparsed = binding.parse_assembly(text)
    assert isinstance(reparsed, binding.ModuleRef)
    assert reparsed.verify() is None
    assert str(reparsed) == text


def test_text_is_deterministic_for_same_module_and_fresh_compilations() -> None:
    module = generate_ir(demo_ast())
    first = str(module)

    assert str(module) == first
    assert str(generate_ir(demo_ast())) == first
    assert generate_ir(demo_ast()) is not module


def test_demo_text_contains_all_runtime_constructs_for_defense_screen() -> None:
    text = str(generate_ir(demo_ast()))

    for expected in (
        "define i32 @main()",
        "alloca i32",
        "load i32, i32*",
        "store i32",
        "add i32",
        "sub i32",
        "icmp sgt i32",
        "while.cond.",
        "while.body.",
        "if.then.",
        "if.else.",
        "if.end.",
        "declare i32 @scanf(i8*, ...)",
        "declare i32 @printf(i8*, ...)",
        '@fmt.read = internal constant [3 x i8] c"%d\\00"',
        '@fmt.write = internal constant [4 x i8] c"%d\\0A\\00"',
    ):
        assert expected in text, expected
    # C 返回的是优化前原文；本模块不运行任何 pass。
    assert " phi " not in text


def test_checked_in_demo_ir_is_exactly_current_generator_output() -> None:
    generated = str(generate_ir(demo_ast()))
    on_disk = _EXAMPLE_IR.read_text(encoding="utf-8")

    assert on_disk == generated
    parsed = binding.parse_assembly(on_disk)
    assert parsed.verify() is None
    assert "define i32 @main()" in on_disk


def test_checked_in_demo_source_is_the_program_described_by_the_ast_fixture() -> None:
    source = _EXAMPLE_SOURCE.read_text(encoding="utf-8")

    for snippet in (
        "int n;",
        "int s = 0;",
        "read(n);",
        "while (n > 0)",
        "s = s + n;",
        "n = n - 1;",
        "if (s > 0)",
        "write(s);",
        "write(0);",
    ):
        assert snippet in source


def test_demo_sample_behavior_matches_the_expected_defense_output() -> None:
    assert run_program(demo_ast(), "3\n") == (0, "6\n")
    assert run_program(demo_ast(), "0\n") == (0, "0\n")
    assert run_program(demo_ast(), "5\n") == (0, "15\n")
