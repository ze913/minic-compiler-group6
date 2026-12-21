"""端到端管线验收 + Issue #16（改写前后对照输出）。

这里跑的是完整链路：A 的词法分析器 → B 的文法变换/LL(1) 表 →
预测分析器 → AST，和 C 的 generate_ir 输入口径完全对齐。
"""

from src.lexgen.driver import Lexer
from src.parsegen import ast_nodes as A
from src.parsegen.grammar import Grammar
from src.parsegen.minic_ast import MINIC_ACTIONS, verify_minic_shape
from src.parsegen.predictive_parser import PredictiveParser
from src.parsegen.transform import (
    format_rewrite_report,
    prepare_ll1,
    prepare_ll1_with_table,
)


def _lex(source: str) -> list:
    lexer = Lexer.from_file("rules/minic.lex")
    return lexer.tokenize(source)


def _run(source: str):
    g = Grammar.from_file("rules/minic.g")
    result = prepare_ll1_with_table(g)
    parser = PredictiveParser(result.transformed, result.table, _lex(source), MINIC_ACTIONS)
    return parser.parse()


# ---------- 端到端：源码 → AST（Issue #13 验收）----------


def test_demo_program_ast_matches_expected_json():
    """demo 程序 AST 与手写预期完全一致（#13 验收原文）。

    覆盖全部 7 种语句和 4 种表达式节点，也是答辩演示要覆盖的语句集合。
    """
    source = """
    int x = 5;
    int y;
    x = x + 1;
    if (x > 3) y = 1; else y = 2;
    while (y < 10) y = y + 1;
    read(x);
    write(y);
    """
    res = _run(source)
    assert res.errors == [], res.errors

    expected = [
        A.var_decl("x", A.num(5), 2, 9),
        A.var_decl("y", None, 3, 9),
        A.assign("x", A.binary("+", A.id_node("x", 4, 9), A.num(1)), 4, 5),
        A.if_stmt(
            A.rel(">", A.id_node("x", 5, 9), A.num(3)),
            [A.assign("y", A.num(1), 5, 16)],
            [A.assign("y", A.num(2), 5, 28)],
        ),
        A.while_stmt(
            A.rel("<", A.id_node("y", 6, 12), A.num(10)),
            [A.assign("y", A.binary("+", A.id_node("y", 6, 24), A.num(1)), 6, 20)],
        ),
        A.read("x", 7, 10),
        A.write(A.id_node("y", 8, 11)),
    ]
    assert res.ast == expected


def test_compound_body_stays_compound_node():
    """if 的体是 { } 时，then 里是 Compound 节点（作用域边界，C 的符号表靠它）。"""
    source = "if (x > 0) { int t = 1; write(t); }"
    res = _run(source)
    assert res.errors == []
    body = res.ast[0]["then"][0]
    assert body["node"] == "Compound"
    assert [s["node"] for s in body["stmts"]] == ["VarDecl", "Write"]


def test_ast_is_json_serializable():
    """产出的 AST 必须能直接 json.dumps（契约 2.2）。"""
    import json

    res = _run("int a = 1; write(a);")
    text = json.dumps(res.ast)
    assert json.loads(text) == res.ast


def test_position_info_present_for_c():
    """C 的语义报错靠 line/col 定位，四类带名字的节点不能缺字段。"""
    res = _run("int a = 1; a = 2; read(a); write(a);")
    decl, assign, read, write = res.ast
    assert (decl["line"], decl["col"]) == (1, 5)
    assert (assign["line"], assign["col"]) == (1, 12)
    assert (read["line"], read["col"]) == (1, 24)
    # Write 不带位置（契约：仅四类带名字节点有 line/col）
    assert "line" not in write
    # Write 里的 Id 带位置
    assert (write["expr"]["line"], write["expr"]["col"]) == (1, 34)


def test_full_chain_feeds_c_generator():
    """AST 能直接喂给 C 的 generate_ir（不会抛未知节点）。"""
    from src.codegen import generate_ir

    source = """
    int n = 4;
    int total;
    total = n * 2 + 1;
    if (total > 5) write(total); else write(n);
    while (n > 0) n = n - 1;
    read(n);
    write(n);
    """
    res = _run(source)
    assert res.errors == []
    module = generate_ir(res.ast)
    assert module.verify() is None


# ---------- transform 与 Issue #16 ----------


def test_prepare_ll1_shape_locked():
    """改写输出形态锁死：动作表的键依赖它，改动会先在这里炸。"""
    g = Grammar.from_file("rules/minic.g")
    result = prepare_ll1(g)
    verify_minic_shape(result.transformed)
    assert len(result.transformed.productions) == 42


def test_rewrite_report_contains_sections():
    g = Grammar.from_file("rules/minic.g")
    report = format_rewrite_report(prepare_ll1_with_table(g))

    assert "===== 改写前 =====" in report
    assert "===== 改写后" in report
    assert "===== 改写说明 =====" in report
    assert "[消左递归] AddExpr" in report
    assert "[消左递归] Term" in report
    assert "[提左因子] IfStmt" in report
    assert "[提左因子] VarDecl" in report
    assert "[提左因子] RelExpr" in report
    assert "===== LL(1) 分析表 =====" in report
    assert "悬挂 else" in report


def test_rewrite_report_shows_before_after_for_left_recursion():
    """改写前后对照要能一眼看出 AddExpr 的变化。"""
    g = Grammar.from_file("rules/minic.g")
    report = format_rewrite_report(prepare_ll1(g))

    # 改写前：左递归形态（报告按产生式逐行打印，不是合并成 | 形式）
    assert "AddExpr -> AddExpr + Term" in report
    assert "AddExpr -> AddExpr - Term" in report
    # 改写后：右递归形态
    assert "AddExpr -> Term AddExpr'" in report
    assert "AddExpr' -> + Term AddExpr'" in report


def test_original_grammar_preserved_in_result():
    """prepare_ll1 保留原文法，报告里"改写前"用的就是它。"""
    g = Grammar.from_file("rules/minic.g")
    result = prepare_ll1(g)
    assert len(result.original.productions) == 37
    assert len(result.transformed.productions) == 42
