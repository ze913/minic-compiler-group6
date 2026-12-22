# mini-C 编译器生成器（编译原理期末项目 · 第 6 组）

![CI](https://github.com/ze913/minic-compiler-group6/actions/workflows/ci.yml/badge.svg)

> 课程：编译原理（2026）｜ 团队 4 人 ｜ 技术栈：Python 3 + LLVM（llvmlite）

## 项目简介

实现一个**通用编译器生成器**：输入词法规则（正规文法）和语法规则（上下文无关文法），自动生成词法分析器和语法分析器；并以 mini-C 语言实例化完整编译流水线：

```
miniC 源代码 → 单词符号流 → AST → LLVM IR → 优化 → JIT 执行结果
```

## 成员分工

| 成员 | 模块 | 核心内容 |
|---|---|---|
| A | 词法分析器生成器 | Thompson 构造、子集法、等价状态法、词法报错 |
| B | 语法分析器生成器 + AST | 消除左递归/左公因子、FIRST/FOLLOW、LL(1) 表、预测分析 |
| C | 符号表 + 中间代码 | AST → LLVM IR（llvmlite）、语义检查 |
| D | 优化与执行 | LLVM 优化 pass、JIT 机器码执行 |

详细分工与里程碑见 [分工.md](分工.md)。

## 开发流程

- `main` 分支受保护：所有改动必须通过 Pull Request 合并，且需至少 1 人 review 通过
- 每人的开发在独立 feature 分支进行，PR 需关联对应 Issue
- 每次 push / PR 自动触发 CI 运行测试
- 任务跟踪：Issues + Projects 看板

## 环境与运行

```bash
pip install -r requirements.txt
pytest -v                 # 运行测试
```

### D 的优化和执行（#21–#24）

在仓库根目录运行。默认依次显示 A 的 Token、B 的 AST、C 的原始 IR、D 的 O1 IR 和 JIT 输出。以下示例程序先写出 10，再读取 5 并写出 10。

```sh
echo 5 | python -m src.cli examples/demo.minic
```

```sh
python -m src.cli examples/demo.minic --show-tokens --show-ast
python -m src.cli examples/demo.minic --emit-ir
echo 3 | python -m src.cli examples/minic_demo.c --opt 0 --run
echo 3 | python -m src.cli examples/minic_demo.c --opt 1 --run
python -m pytest -q tests/test_optimize
```

后两条编译执行命令都输出 6。只选展示开关时不执行；单独选 --run 时 stdout 只含程序输出。read 从 stdin 读取整数，每条 read 需提供一个有效的 i32。首个源程序错误输出到 stderr，退出码 1。

整数 `/` 支持运行时除零报错：C 在 `sdiv` 前检查除数，运行时值为 0（字面量、计算结果或 `read` 输入）时不执行除法，错误发生前已产生的输出保留，其后语句不再执行；CLI 向 stderr 输出 `[运行时错误] 除数为 0` 并退出 1。未执行到的分支/循环中的除法不报错，O0/O1 行为一致，非零除数的有符号除法不变（Issue #49）。

O0 保留原始 IR；项目的 O1 在独立副本上依次运行 SROA、指令合并、控制流简化和死代码消除。SROA 可把符合条件的局部槽提升到 SSA；scanf 需要的槽可以保留。用 `int x=2*3; write(x);` 查看乘法折叠为常量 6。JIT 只用于本项目产生的可信模块，入口为无参 i32 main。

artifacts/ir.after.ll 保存主演示程序的 O1 IR，artifacts/run.log 保存输入 5 时的纯程序输出。

本次 D 的代码及联调测试使用了 GenAI 辅助，提交课程作业时应据实记录贡献并按课程要求复核实现。
