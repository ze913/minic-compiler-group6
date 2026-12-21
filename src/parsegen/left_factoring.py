"""提取公共左因子（left factoring）。

对应 Issue #10：提取左公因子。

改写公式（课件 4.3.3）：
    A -> δβ1 | δβ2 | … | δβn | γ1 | … | γm
        （γ 不以 δ 开头）
    改写为
    A  -> δA' | γ1 | … | γm
    A' -> β1 | … | βn

为什么要提：自上而下分析在 A 的多个候选共享同一前缀时无法靠 1 个
前瞻符号决定选哪条，只能回溯。把公共前缀提出来后，选择被推迟到
前缀吃完之后，候选的首符集才可能两两不相交。

算法：反复对每个非终结符找「任意两个候选共享的最长前缀」，提取成新
非终结符，直到该非终结符的候选两两无公共前缀。逐层提取等价于建一棵
前缀树（trie），一定会终止：每次提取后新候选是原候选去掉前缀的真后缀。

和消左递归的先后：本项目固定「先消左递归、再提左因子」（transform.py）。
左递归候选（A -> Aα）本身共享前缀 A，若先提左因子会把左递归改写得
更绕；先消左递归干净得多。
"""

from __future__ import annotations

from dataclasses import dataclass

from .grammar import EPSILON_MARKER, Grammar, Production, fresh_name


@dataclass
class FactoringRecord:
    """一次左因子提取的记录，供 Issue #16「改写前后对照」输出。

    和 left_recursion.EliminationRecord 分开：两类变换的说明文案不同，
    合并会让报告的"改了什么"变模糊。
    """

    nonterminal: str           # 被改写的非终结符（原名）
    new_nonterminal: str       # 新引入的非终结符
    common_prefix: tuple[str, ...]   # 提取出来的公共前缀 δ
    original: list[Production]  # 改写前 A 的全部产生式
    rewritten: list[Production]  # 改写后 A 与 A' 的全部产生式


def _common_prefix(a: tuple[str, ...], b: tuple[str, ...]) -> tuple[str, ...]:
    """两个符号序列的公共前缀。"""
    out = []
    for x, y in zip(a, b):
        if x != y:
            break
        out.append(x)
    return tuple(out)


def _longest_shared_prefix(alts: list[tuple[str, ...]]) -> tuple[str, ...]:
    """任意两个候选共享的最长前缀；没有则返回空元组。

    注意必须是「至少被 2 个候选共享」：单个候选的整串不算公共前缀，
    否则会退化成把整个候选提出来、留一堆无意义的 ε。
    """
    best: tuple[str, ...] = ()
    for i in range(len(alts)):
        for j in range(i + 1, len(alts)):
            p = _common_prefix(alts[i], alts[j])
            if len(p) > len(best):
                best = p
    return best


def left_factor(grammar: Grammar) -> tuple[Grammar, list[FactoringRecord]]:
    """提取文法中所有公共左因子，返回（新文法, 改写记录列表）。

    无公共前缀的非终结符原样保留。新引入的非终结符若自己还有公共前缀，
    会继续被处理（见下方 worklist）。
    """
    # lhs -> 候选列表（有序、去重）。用 dict 保序，遍历结果可复现。
    alts_map: dict[str, list[tuple[str, ...]]] = {}
    for p in grammar.productions:
        bucket = alts_map.setdefault(p.lhs, [])
        if p.rhs not in bucket:
            bucket.append(p.rhs)

    order = grammar.nonterminal_order()
    taken: set[str] = set(grammar.nonterminals) | set(grammar.terminals)
    records: list[FactoringRecord] = []

    # worklist：新非终结符可能自己还要再提（如 S -> abc|abd|ae 要提两层），
    # 所以处理完一个再看新增的，而不是只扫一遍原非终结符。
    i = 0
    while i < len(order):
        nt = order[i]
        while True:
            alts = alts_map[nt]
            prefix = _longest_shared_prefix(alts)
            if not prefix:
                break

            new_nt = fresh_name(nt, taken)
            taken.add(new_nt)

            kept: list[tuple[str, ...]] = []
            suffixes: list[tuple[str, ...]] = []
            for alt in alts:
                if alt[: len(prefix)] == prefix:
                    # 整条候选就是前缀时后缀为空，即 A' -> ε
                    suffix = alt[len(prefix) :]
                    if suffix not in suffixes:
                        suffixes.append(suffix)
                else:
                    kept.append(alt)
            kept.append(prefix + (new_nt,))

            original = [Production(nt, a) for a in alts_map[nt]]
            alts_map[nt] = kept
            alts_map[new_nt] = suffixes
            order.append(new_nt)   # 新非终结符入队

            rewritten = [Production(nt, a) for a in kept] + [
                Production(new_nt, s) for s in suffixes
            ]
            records.append(
                FactoringRecord(
                    nonterminal=nt,
                    new_nonterminal=new_nt,
                    common_prefix=prefix,
                    original=original,
                    rewritten=rewritten,
                )
            )
        i += 1

    new_productions: list[Production] = []
    for lhs in order:
        for rhs in alts_map[lhs]:
            new_productions.append(Production(lhs, rhs))

    new_grammar = Grammar(
        start=grammar.start,
        productions=new_productions,
        nonterminals=set(alts_map.keys()),
        terminals={
            s
            for p in new_productions
            for s in p.rhs
            if s not in alts_map
        },
    )
    return new_grammar, records


def has_shared_prefix_alternatives(grammar: Grammar) -> list[str]:
    """返回仍存在「两候选共享非空前缀」的非终结符（验收断言用）。"""
    bad = []
    for nt in grammar.nonterminal_order():
        alts = [p.rhs for p in grammar.productions_of(nt)]
        if _longest_shared_prefix(alts):
            bad.append(nt)
    return bad


__all__ = [
    "EPSILON_MARKER",
    "FactoringRecord",
    "left_factor",
    "has_shared_prefix_alternatives",
]
