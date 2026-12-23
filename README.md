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

### 执行

#### 主演示 demo.minic：声明/赋值/if/while/read/write 全覆盖，输入 5 输出 10 两行
```bash
python -m src.cli examples/demo.minic                 # 全流程；执行到 read 时键盘输入 5 回车
echo 5 | python -m src.cli examples/demo.minic        # 同上，输入用管道预先喂好（脚本 / CI 用）
python -m src.cli examples/demo.minic --run           # 只输出程序结果
python -m src.cli examples/demo.minic --show-tokens --show-ast   # 只看前两阶段
```
#### 错误用例（examples/errors/：词法 2 例 + 语法 5 例 + 语义 3 例）
```bash
python -m src.cli examples/errors/lex_character.minic --run   # 词法错误
python -m src.cli examples/errors/syntax_comma.minic --run    # 语法错误
python -m src.cli examples/errors/semantic_scope.minic --run  # 语义错误
```
