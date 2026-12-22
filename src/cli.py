"""python -m src.cli 源码.c [展示选项] [--opt 0|1] [--run]"""
import argparse
from pathlib import Path
import sys

from .codegen import (
    DIVIDE_BY_ZERO_EXIT_CODE,
    DIVIDE_BY_ZERO_MESSAGE,
    SemanticError,
    generate_ir,
)
from .lexgen import LexError, Lexer
from .parsegen.grammar import Grammar
from .parsegen.minic_ast import MINIC_ACTIONS
from .parsegen.predictive_parser import PredictiveParser
from .parsegen.transform import prepare_ll1_with_table
from .optimize import optimize_ir, run_jit
from .parsegen.ast_nodes import to_json


RULES = Path(__file__).resolve().parents[1] / "rules"


def parse_tokens(tokens):
    grammar = Grammar.from_file(RULES / "minic.g")
    prepared = prepare_ll1_with_table(grammar)
    parser = PredictiveParser(prepared.transformed, prepared.table, tokens, MINIC_ACTIONS)
    return parser.parse()


def main(argv=None):
    parser = argparse.ArgumentParser(description="mini-C 编译演示，默认展示全部阶段并执行")
    parser.add_argument("source", type=Path)
    parser.add_argument("--show-tokens", action="store_true", help="显示单词符号表")
    parser.add_argument("--show-ast", action="store_true", help="显示 AST JSON")
    parser.add_argument("--emit-ir", action="store_true", help="显示 LLVM IR")
    parser.add_argument("--opt", type=int, choices=(0, 1), default=1)
    parser.add_argument("--run", action="store_true", help="执行程序，单独使用时仅输出程序结果")
    args = parser.parse_args(argv)
    display = args.show_tokens or args.show_ast or args.emit_ir
    full = not (display or args.run)
    try:
        source = args.source.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        parser.error(str(error))

    try:
        tokens = Lexer.from_file(RULES / "minic.lex").tokenize(source)
        if full or args.show_tokens:
            print("=== 单词符号表 ===")
            for token in tokens:
                print(tuple(token))
        if not (full or args.show_ast or args.emit_ir or args.run):
            return 0
        result = parse_tokens(tokens)
        if result.errors:
            print(result.errors[0], file=sys.stderr)
            return 1
        program = result.ast
        if full or args.show_ast:
            print("=== AST ===")
            print(to_json(program))
    except LexError as error:
        print(error, file=sys.stderr)
        return 1

    if not (full or args.emit_ir or args.run):
        return 0
    try:
        original = generate_ir(program)
    except SemanticError as error:
        print(error, file=sys.stderr)
        return 1
    if full or args.emit_ir:
        print("=== LLVM IR (O0) ===")
        print(original)
    module = optimize_ir(original, args.opt)
    if args.opt and (full or args.emit_ir):
        print("=== LLVM IR (O1) ===")
        print(module)
    if full or args.run:
        if full or display:
            print("=== 执行结果 ===")
        result = run_jit(module)
        if result == DIVIDE_BY_ZERO_EXIT_CODE:
            # 除数是运行时的值，只有在真正执行到该除法时才报错；C 在 IR 中
            # 返回保留码，CLI 负责把运行时诊断写到 stderr 并返回非零退出码。
            print(DIVIDE_BY_ZERO_MESSAGE, file=sys.stderr)
            return 1
        return result
    return 0


if __name__ == "__main__":
    sys.exit(main())
