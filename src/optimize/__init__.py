"""D 的 LLVM 后端。调用方保留原模块的所有权。"""
import ctypes
import sys

from llvmlite import binding as llvm


def optimize_ir(module, level=1):
    """返回独立、验证过的 ModuleRef。O1 是本项目的教学 pass 组合。"""
    if level not in (0, 1):
        raise ValueError("优化级别仅支持 0 或 1")
    result = llvm.parse_assembly(str(module))
    result.verify()
    if level:
        with llvm.create_module_pass_manager() as passes:
            # SROA 可将未逃逸的标量提升到 SSA，scanf 的地址参数仍需内存。
            passes.add_sroa_pass()
            passes.add_instruction_combining_pass()
            passes.add_cfg_simplification_pass()
            passes.add_dead_code_elimination_pass()
            passes.run(result)
        result.verify()
    return result


def _register_runtime():
    runtime = ctypes.CDLL("msvcrt.dll" if sys.platform == "win32" else None)
    for name in ("printf", "scanf"):
        symbol = getattr(runtime, name, None)
        address = ctypes.cast(symbol, ctypes.c_void_p).value
        if not address:
            raise RuntimeError(f"{sys.platform} {runtime!r} 缺少 {name}")
        llvm.add_symbol(name, address)
    runtime.fflush.argtypes = [ctypes.c_void_p]
    runtime.fflush.restype = ctypes.c_int
    return runtime


def run_jit(module):
    """执行 C 生成的可信模块，返回 main 的 i32 值。"""
    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()
    runtime = _register_runtime()
    target = llvm.Target.from_default_triple().create_target_machine()
    # MCJIT 接管模块，复制后调用方仍可打印和重复执行原模块。
    native = module.clone()
    native.triple = llvm.get_default_triple()
    native.data_layout = str(target.target_data)
    native.verify()
    main = native.get_function("main")
    if main.is_declaration or str(main.global_value_type) != "i32 ()":
        raise ValueError("需要定义 i32 @main()")
    with llvm.create_mcjit_compiler(native, target) as engine:
        engine.finalize_object()
        address = engine.get_function_address("main")
        if not address:
            raise RuntimeError("MCJIT 无法解析 main")
        sys.stdout.flush()
        result = ctypes.CFUNCTYPE(ctypes.c_int32)(address)()
        if runtime.fflush(None):
            raise OSError("刷新 C 标准输出失败")
        return result
