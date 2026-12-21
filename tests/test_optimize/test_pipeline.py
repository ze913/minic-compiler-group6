import subprocess
import sys
from pathlib import Path

import pytest

from src.codegen import generate_ir
from src.cli import RULES, parse_tokens
from src.lexgen import Lexer
from src.optimize import optimize_ir


def cli(path, *args, data=""):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "src.cli", str(path), *args],
        input=data, capture_output=True, encoding="utf-8", timeout=15,
        cwd=Path(__file__).resolve().parents[2],
    )


def test_fold_preserves_original():
    tokens = Lexer.from_file(RULES / "minic.lex").tokenize("int x=2*3; write(x);")
    parsed = parse_tokens(tokens)
    assert not parsed.errors
    original = generate_ir(parsed.ast)
    before = str(original)
    assert "mul i32" in before
    optimized = optimize_ir(original)
    optimized.verify()
    assert "mul i32" not in str(optimized)
    assert "i32 6)" in str(optimized)
    assert str(original) == before


@pytest.mark.parametrize("source,data,expected", [
    ("", "", ""),
    ("int x=2*3; write(x);", "", "6\n"),
    ("int x; read(x); write(x); write(x+1);", "-2\n", "-2\n-1\n"),
    ("int x=7; {int x=3; write(x);} write(x);", "", "3\n7\n"),
    ("if(1) if(0) write(1); else write(2);", "", "2\n"),
    ("write(10-2*3); write(12/3/2);", "", "4\n2\n"),
])
def test_levels(tmp_path, source, data, expected):
    path = tmp_path / "test.c"
    path.write_text(source)
    for level in ("0", "1"):
        result = cli(path, "--run", "--opt", level, data=data)
        assert (result.returncode, result.stderr, result.stdout) == (0, "", expected)


@pytest.mark.parametrize("level,data,expected", [("0", "0", "0"), ("1", "5", "15")])
def test_demo(level, data, expected):
    result = cli("examples/minic_demo.c", "--opt", level, data=data)
    assert result.returncode == 0, result.stderr
    titles = ["单词符号表", "AST", "LLVM IR (O0)", "执行结果"]
    if level == "1":
        titles.insert(3, "LLVM IR (O1)")
    assert [s for s in result.stdout.splitlines() if s.startswith("===")] == [
        f"=== {title} ===" for title in titles
    ]
    assert result.stdout.endswith(f"=== 执行结果 ===\n{expected}\n")


def test_first_error(tmp_path):
    path = tmp_path / "bad.c"
    path.write_text("int x;\nwrite(y);\nwrite(z);")
    result = cli(path, "--run")
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "[语义错误] line 2, col 7: 未声明的变量 'y'\n"


@pytest.mark.parametrize("source,stage", [
    ("write(@);", "词法错误"),
    ("int a,b;", "语法错误"),
])
def test_frontend_error_stops_execution(tmp_path, source, stage):
    path = tmp_path / "error.minic"
    path.write_text(source)
    result = cli(path, "--run")
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith(f"[{stage}]")
    assert len(result.stderr.splitlines()) == 1


def test_display_stops_at_requested_stage(tmp_path):
    path = tmp_path / "display.minic"
    path.write_text("int a,b;")
    tokens = cli(path, "--show-tokens")
    assert tokens.returncode == 0
    assert "('DELIM', ',', None, 1, 6)" in tokens.stdout
    assert "=== AST ===" not in tokens.stdout
    path.write_text("write(undeclared);")
    ast = cli(path, "--show-ast")
    assert ast.returncode == 0
    assert '"node": "Write"' in ast.stdout
    assert "LLVM IR" not in ast.stdout


@pytest.mark.parametrize("level", ["0", "1"])
def test_shared_demo(level):
    result = cli("examples/demo.minic", "--run", "--opt", level, data="5\n")
    assert (result.returncode, result.stdout, result.stderr) == (0, "10\n10\n", "")
