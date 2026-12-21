"""LL(1) 前处理管线与改写前后对照报告。

对应 Issue #16：改写前后文法对照输出（答辩亮点）。

prepare_ll1 把「消左递归 + 提左因子」串成一条固定顺序的管线：
    原文法 → 消直接左递归 → 提公共左因子 → LL(1) 可建表的文法

顺序固定的原因见 left_factoring 的 docstring：左递归候选自身共享前缀，
先提左因子会绕远路。固定顺序也让 minic_ast 的动作表有确定的键可对。

format_rewrite_report 把两次变换的记录整理成"改写前 / 改写后 / 改写说明"
三段文本，直接可用于答辩展示（#16 的交付物）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .first_follow import FirstFollow, compute_first_follow
from .grammar import Grammar, Production
from .left_factoring import FactoringRecord, left_factor
from .left_recursion import EliminationRecord, eliminate_direct_left_recursion
from .ll1_table import LL1Table, build_ll1_table


@dataclass
class PipelineResult:
    """prepare_ll1 的产物。original 保留原文法，供 #16 对照输出。"""

    original: Grammar
    transformed: Grammar
    left_recursion_records: list[EliminationRecord] = field(default_factory=list)
    factoring_records: list[FactoringRecord] = field(default_factory=list)
    first_follow: FirstFollow | None = None
    table: LL1Table | None = None


def prepare_ll1(grammar: Grammar) -> PipelineResult:
    """跑完整条 LL(1) 前处理管线（不建表）。"""
    g1, lr_records = eliminate_direct_left_recursion(grammar)
    g2, lf_records = left_factor(g1)
    return PipelineResult(
        original=grammar,
        transformed=g2,
        left_recursion_records=lr_records,
        factoring_records=lf_records,
    )


def prepare_ll1_with_table(
    grammar: Grammar, *, prefer_explicit: bool = True
) -> PipelineResult:
    """跑完前处理并建出 LL(1) 分析表。失败会抛 LL1Conflict。"""
    result = prepare_ll1(grammar)
    ff = compute_first_follow(result.transformed)
    table = build_ll1_table(
        result.transformed, prefer_explicit=prefer_explicit, ff=ff
    )
    result.first_follow = ff
    result.table = table
    return result


def format_rewrite_report(result: PipelineResult) -> str:
    """生成「改写前 / 改写后 / 改写说明」对照文本（Issue #16 交付物）。"""
    lines: list[str] = []
    lines.append("===== 改写前 =====")
    lines.append(str(result.original))
    lines.append("")
    lines.append("===== 改写后（消除直接左递归 + 提取公共左因子）=====")
    lines.append(str(result.transformed))
    lines.append("")
    lines.append("===== 改写说明 =====")

    if not result.left_recursion_records and not result.factoring_records:
        lines.append("（原文法已满足 LL(1) 前处理要求，未做改写）")

    for rec in result.left_recursion_records:
        # α = 左递归候选去掉打头的自身后剩下的符号串
        alphas = [
            " ".join(p.rhs[1:]) for p in rec.original if p.starts_with_lhs
        ]
        lines.append(
            f"[消左递归] {rec.nonterminal}：左递归候选 "
            f"{rec.nonterminal} -> {rec.nonterminal} α (α={' / '.join(alphas)}) "
            f"改写为 {rec.nonterminal} -> β {rec.new_nonterminal}、"
            f"{rec.new_nonterminal} -> α {rec.new_nonterminal} | ε"
        )

    for rec in result.factoring_records:
        prefix = " ".join(rec.common_prefix)
        lines.append(
            f"[提左因子] {rec.nonterminal}：公共前缀 \"{prefix}\" 提取为 "
            f"{rec.new_nonterminal}，候选推迟到前缀之后再选"
        )

    if result.table is not None:
        lines.append("")
        lines.append("===== LL(1) 分析表 =====")
        lines.append(result.table.render())
        if result.table.resolved:
            lines.append("")
            lines.append("===== 消解的冲突（悬挂 else）=====")
            for rc in result.table.resolved:
                lines.append(
                    f"M[{rc.nonterminal}, {rc.terminal}]：保留「{rc.kept}」、"
                    f"放弃「{rc.dropped}」—— 显式候选优先，"
                    f"即 else 与最近的未匹配 if 配对"
                )

    return "\n".join(lines)
