"""环境冒烟测试：确认 llvmlite / LLVM 工具链在 CI 与本地均可用。"""
import ctypes

from llvmlite import binding, ir


def test_llvmlite_importable():
    assert binding.llvm_version_info[0] >= 15


def test_jit_smoke():
    """构建一个 int 加法函数并 JIT 执行，验证 LLVM 工具链可用。"""
    module = ir.Module(name="smoke")
    fnty = ir.FunctionType(ir.IntType(32), [ir.IntType(32), ir.IntType(32)])
    func = ir.Function(module, fnty, name="add")
    block = func.append_basic_block(name="entry")
    builder = ir.IRBuilder(block)
    result = builder.add(func.args[0], func.args[1])
    builder.ret(result)

    # 新版 llvmlite 废弃了 binding.initialize()（核心自动初始化），
    # 但仍需注册目标架构，否则 from_default_triple() 找不到 target
    binding.initialize_native_target()
    binding.initialize_native_asmprinter()
    target = binding.Target.from_default_triple()
    target_machine = target.create_target_machine()
    mod = binding.parse_assembly(str(module))
    mod.verify()
    engine = binding.create_mcjit_compiler(mod, target_machine)
    engine.finalize_object()

    func_ptr = engine.get_function_address("add")
    add = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_int32, ctypes.c_int32)(func_ptr)
    assert add(3, 4) == 7
