"""minic-compiler-group6 —— mini-C 编译器生成器源码包。

子包：
  lexgen   成员 A：词法分析器生成器（词法规则 → 词法分析器）
  parsegen 成员 B：语法分析器生成器 + AST（文法规则 → LL(1) 分析器）
  codegen  成员 C：符号表 + LLVM IR 生成
  optimize 成员 D：优化 pass + JIT 执行
"""
