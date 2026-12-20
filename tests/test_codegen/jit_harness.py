"""仅在测试中使用的 MCJIT 执行器，不是 C 的生产实现。

C 的职责到已验证的 IR 模块为止；为了断言生成 IR 的运行结果符合 mini-C
语义，#19 的测试在**独立子进程**中用 llvmlite MCJIT 执行它。一次运行
一个进程，既隔离 MCJIT 生命周期，也让 libc 的 printf/scanf 使用该子进程
真实的 stdin/stdout 管道。D 的正式 JIT/CLI 仍由 D 在自己的模块实现。
"""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from llvmlite import binding  # noqa: E402

from src.codegen import generate_ir  # noqa: E402

_RETURN_MARKER = "__MINIC_TEST_MAIN_RETURN__="


def _run_child(program: list[dict]) -> None:
    """子进程侧：编译、用 C 运行库解析运行库符号、执行一次 main。"""

    # Windows 的 msvcrt 同时导出 printf/scanf；Linux（CI）的符号在
    # 当前进程加载的 libc 中。只用于测试，不规定 D 的实现必须这样做。
    crt = ctypes.CDLL("msvcrt" if sys.platform == "win32" else None)
    binding.add_symbol("printf", ctypes.cast(crt.printf, ctypes.c_void_p).value)
    binding.add_symbol("scanf", ctypes.cast(crt.scanf, ctypes.c_void_p).value)
    crt.fflush.argtypes = [ctypes.c_void_p]
    crt.fflush.restype = ctypes.c_int

    binding.initialize_native_target()
    binding.initialize_native_asmprinter()
    target = binding.Target.from_default_triple()
    target_machine = target.create_target_machine()

    module = generate_ir(program)
    engine = binding.create_mcjit_compiler(module, target_machine)
    engine.finalize_object()
    engine.run_static_constructors()
    address = engine.get_function_address("main")
    assert address, "MCJIT 未能解析 main 地址"
    main = ctypes.CFUNCTYPE(ctypes.c_int32)(address)
    return_value = main()
    crt.fflush(None)

    # stdout 只留给被执行的程序；main 返回值经 stderr 的私有标记回传。
    sys.stderr.write(f"{_RETURN_MARKER}{return_value}\n")
    sys.stderr.flush()
    # 让 engine/module/main 活到原生调用和刷新完成之后。
    del main, engine, module


def run_program(program: list[dict], stdin_text: str = "") -> tuple[int, str]:
    """在隔离子进程中执行 mini-C AST，返回 ``(main 返回值, stdout 文本)``。

    只归一化 Windows CRT 的 CRLF 为 LF；不 strip，保留每次 write 的换行。
    子进程异常退出时直接让测试失败，并带上 stderr 便于定位。
    """

    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", suffix=".json", delete=False
    ) as ast_file:
        json.dump(program, ast_file, ensure_ascii=False)
        ast_path = ast_file.name

    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), ast_path],
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
    finally:
        os.unlink(ast_path)

    if result.returncode != 0:
        raise AssertionError(
            f"JIT 子进程退出码 {result.returncode}\n"
            f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
        )

    marker_lines = [
        line for line in result.stderr.splitlines() if line.startswith(_RETURN_MARKER)
    ]
    if len(marker_lines) != 1:
        raise AssertionError(f"JIT 子进程没有正确回传 main 返回值：{result.stderr!r}")
    return_value = int(marker_lines[0][len(_RETURN_MARKER):])
    output = result.stdout.replace("\r\n", "\n")
    return return_value, output


if __name__ == "__main__":
    with open(sys.argv[1], "r", encoding="utf-8") as ast_file:
        _run_child(json.load(ast_file))
