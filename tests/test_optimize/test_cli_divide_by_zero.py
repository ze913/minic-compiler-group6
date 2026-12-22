"""Issue #49 的 C/D 集成验收：CLI 对运行时除零的 stderr、退出码与 O0/O1 一致性。"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from src.codegen import DIVIDE_BY_ZERO_EXIT_CODE, DIVIDE_BY_ZERO_MESSAGE

ROOT = Path(__file__).resolve().parents[2]


def _cli(tmp_path: Path, source: str, *args: str, data: str = "") -> subprocess.CompletedProcess[str]:
    path = tmp_path / "divzero.c"
    path.write_text(source, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "src.cli", str(path), *args],
        input=data,
        capture_output=True,
        encoding="utf-8",
        timeout=20,
        cwd=ROOT,
    )


@pytest.mark.parametrize("level", ["0", "1"])
def test_literal_zero_reports_runtime_error_on_stderr_and_exits_one(
    tmp_path: Path, level: str
) -> None:
    result = _cli(tmp_path, "write(10/0);", "--run", "--opt", level)

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == DIVIDE_BY_ZERO_MESSAGE + "\n"


@pytest.mark.parametrize("level", ["0", "1"])
def test_zero_read_from_stdin_is_checked_at_runtime(tmp_path: Path, level: str) -> None:
    source = "int x; read(x); write(10/x);"

    result = _cli(tmp_path, source, "--run", "--opt", level, data="0\n")

    assert (result.returncode, result.stdout, result.stderr) == (
        1,
        "",
        DIVIDE_BY_ZERO_MESSAGE + "\n",
    )


@pytest.mark.parametrize("level", ["0", "1"])
def test_output_before_error_is_kept_and_later_output_is_not_run(
    tmp_path: Path, level: str
) -> None:
    result = _cli(tmp_path, "write(5); write(10/0); write(9);", "--run", "--opt", level)

    assert result.returncode == 1
    assert result.stdout == "5\n"
    assert result.stderr == DIVIDE_BY_ZERO_MESSAGE + "\n"


@pytest.mark.parametrize("level", ["0", "1"])
def test_zero_on_later_loop_iteration_stops_run_with_diagnostic(
    tmp_path: Path, level: str
) -> None:
    source = "int d=2; while(d>=0){write(10/d); d=d-1;} write(99);"

    result = _cli(tmp_path, source, "--run", "--opt", level)

    assert result.returncode == 1
    assert result.stdout == "5\n10\n"
    assert result.stderr == DIVIDE_BY_ZERO_MESSAGE + "\n"


@pytest.mark.parametrize("level", ["0", "1"])
def test_unexecuted_division_does_not_fail_program(tmp_path: Path, level: str) -> None:
    source = "if (0) write(1/0); while (0) write(1/0); write(7);"

    result = _cli(tmp_path, source, "--run", "--opt", level)

    assert (result.returncode, result.stdout, result.stderr) == (0, "7\n", "")


@pytest.mark.parametrize("level", ["0", "1"])
def test_emit_ir_only_does_not_execute_division_or_report_runtime_error(
    tmp_path: Path, level: str
) -> None:
    result = _cli(tmp_path, "write(10/0);", "--emit-ir", "--opt", level)

    assert result.returncode == 0
    assert result.stderr == ""
    assert "=== LLVM IR (O0) ===" in result.stdout
    assert "sdiv i32" in result.stdout


@pytest.mark.parametrize("level", ["0", "1"])
def test_nonzero_signed_divisions_keep_normal_output_and_exit_zero(
    tmp_path: Path, level: str
) -> None:
    source = "write(7/2); write((0-7)/2); write(7/(0-2));"

    result = _cli(tmp_path, source, "--run", "--opt", level)

    assert (result.returncode, result.stdout, result.stderr) == (0, "3\n-3\n-3\n", "")


def test_c_and_d_share_the_same_declared_exit_code_and_message() -> None:
    assert DIVIDE_BY_ZERO_EXIT_CODE == 1
    assert DIVIDE_BY_ZERO_MESSAGE == "[运行时错误] 除数为 0"
