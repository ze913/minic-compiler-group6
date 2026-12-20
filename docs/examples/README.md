# 成员 C 的原始 LLVM IR 输出样例（#20）

本目录保留答辩第 3 屏“LLVM IR 输出”的现成材料：

- `minic_demo.c`：演示源程序，覆盖变量声明（含无初值、带初值）、赋值、
  `read`、`while`、`if/else`、`write`。按团队 #36 口径，无初值的
  `int n;` 在 IR 中先初始化为 `0`，随后由 `read(n)` 写入输入值。
- `minic_demo.ir`：该程序经 `src.codegen.generate_ir` 得到的**优化前**原始
  LLVM IR 文本，不是手写或手工修改的快照。

输入 `3` 时输出 `6`，输入 `0` 时输出 `0`，输入 `5` 时输出 `15`。
每个 `write` 输出一个有符号十进制整数并换行。

生成方式：

```python
from tests.test_codegen.test_ir_text_output import demo_ast
from src.codegen import generate_ir

text = str(generate_ir(demo_ast()))
```

`tests/test_codegen/test_ir_text_output.py` 会断言当前生成器输出与
`minic_demo.ir` 完全一致，因此样例不会随代码修改而悄然过期。仓库固定
`llvmlite==0.44.0`；若团队决定升级它并导致文本编号变化，需要重新生成该
样例并复核。

C 的职责只到纯 LLVM IR 文本：`generate_ir(ast)` 返回已验证的
`llvmlite.binding.ModuleRef`，`str(module)` 只有可解析的 IR。完整
“Token → AST → 优化前 IR → 优化后 IR → 执行输出”的标题、顺序和 CLI
展示由 D 的 `src.cli` 负责。
