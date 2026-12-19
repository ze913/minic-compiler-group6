"""消除直接左递归。

对应 Issue #9：自动消除直接左递归。

理论依据（课件 4.3.2）：
    把产生式组   P -> Pα | β        （α ≠ ε，β 不以 P 开头）
    改写为       P  -> βP'
                 P' -> αP' | ε

    直观理解：原来"P 要么是 P 后面接 α（绕圈），要么是 β（收尾）"
    本质就是"β 后面跟 0 个或多个 α"。右递归写法把"绕圈"变成"逐个收尾"，
    每一步都吐出终结符，自上而下分析才不会死循环。

职责边界：
    输入  = 一个 Grammar（可含直接左递归）
    输出  = 一个等价的、无直接左递归的新 Grammar
    只处理「直接」左递归（A -> Aα）。间接左递归（A =>+ Aα 经多个非终结符绕）
    不在本模块范围内——mini-C 文法里只有直接左递归（AddExpr / Term）。
"""

from __future__ import annotations

from dataclasses import dataclass

from .grammar import Grammar, Production


class LeftRecursionError(ValueError):
    """无法处理的左递归形式（如退化的 A -> A）。"""


@dataclass
class EliminationRecord:
    """一次消除操作的记录，用于 Issue #16 的「改写前后对照」输出。

    比起只返回改写后的文法，把"改了什么、为什么"记下来，
    答辩时能直接展示改写说明，不用事后人工整理。
    """

    nonterminal: str          # 被改写的非终结符（原名，如 AddExpr）
    new_nonterminal: str      # 新引入的非终结符（如 AddExpr'）
    original: list[Production]  # 改写前 P 的全部产生式
    rewritten: list[Production]  # 改写后 P 和 P' 的全部产生式


def _fresh_name(base: str, taken: set[str]) -> str:
    """生成一个不与已有非终结符冲突的新名字。

    课本习惯写 AddExpr'（带撇）。但撇号在某些工具链里是特殊字符，
    所以冲突时退化为 AddExpr_1 / AddExpr_2 ...
    """
    candidate = base + "'"
    if candidate not in taken:
        return candidate
    i = 1
    while f"{base}_{i}" in taken:
        i += 1
    return f"{base}_{i}"


def eliminate_direct_left_recursion(grammar: Grammar) -> tuple[Grammar, list[EliminationRecord]]:
    """消除文法中所有直接左递归，返回（新文法, 改写记录列表）。

    对每个非终结符 P，把它的产生式分成两组：
      - 左递归组：P -> P α1, P -> P α2, ...   （αi ≠ ε）
      - 普通组  ：P -> β1, P -> β2, ...        （β 不以 P 开头，含 P -> ε）

    若左递归组非空，改写为：
      P  -> β1 P' | β2 P' | ...
      P' -> α1 P' | α2 P' | ... | ε

    若左递归组为空，原样保留（什么都不用做）。
    """
    # 用「首次出现顺序」遍历非终结符，保证结果确定可复现
    order = grammar.nonterminal_order()

    # 收集所有名字（含终结符），用于新非终结符命名时避让
    taken: set[str] = set(grammar.nonterminals) | set(grammar.terminals)

    new_productions: list[Production] = []
    records: list[EliminationRecord] = []

    for nt in order:
        prods = grammar.productions_of(nt)

        # ---- 第一步：把产生式分成"左递归"和"普通"两组 ----
        left_rec_alphas: list[tuple[str, ...]] = []   # P -> P α 中的 α
        plain_betas: list[tuple[str, ...]] = []       # P -> β 中的 β
        for p in prods:
            if p.starts_with_lhs:
                # P -> P α。α 必须非空，否则是退化的 "P -> P"（无意义，直接报错）
                alpha = p.rhs[1:]
                if not alpha:
                    raise LeftRecursionError(
                        f"退化产生式 {p}：左递归右部 P -> P 要求 α ≠ ε。"
                        f"这条产生式不产生任何新符号，语义上无意义"
                    )
                left_rec_alphas.append(alpha)
            else:
                plain_betas.append(p.rhs)

        # ---- 第二步：无左递归 → 原样保留 ----
        if not left_rec_alphas:
            new_productions.extend(prods)
            continue

        # ---- 第三步：有左递归 → 按课本公式改写 ----
        new_nt = _fresh_name(nt, taken)
        taken.add(new_nt)

        rewritten: list[Production] = []

        # P -> β P'（每个普通候选式后面接新非终结符）
        # 注意 β 为空（P -> ε 这条普通产生式）时，结果是 P -> P'，
        # 不能写成 P -> eps P'（那会把 eps 当成普通符号）
        for beta in plain_betas:
            if not beta:
                rewritten.append(Production(nt, (new_nt,)))
            else:
                rewritten.append(Production(nt, beta + (new_nt,)))

        # P' -> α P'（每个左递归的 α 后面接新非终结符）
        for alpha in left_rec_alphas:
            rewritten.append(Production(new_nt, alpha + (new_nt,)))

        # P' -> ε（收尾，允许 0 次循环）
        rewritten.append(Production(new_nt, ()))

        new_productions.extend(rewritten)
        records.append(
            EliminationRecord(
                nonterminal=nt,
                new_nonterminal=new_nt,
                original=list(prods),
                rewritten=rewritten,
            )
        )

    new_grammar = Grammar(
        start=grammar.start,
        productions=new_productions,
        # 非终结符集合变化了：多了 P'，所以要重算
        # 终结符集合不变（改写没有引入任何新终结符）
    )
    # 重算 V_N / V_T（复用 from_text 的推导逻辑，保持判定口径一致）
    new_grammar.nonterminals = {p.lhs for p in new_productions}
    new_grammar.terminals = {
        s
        for p in new_productions
        for s in p.rhs
        if s not in new_grammar.nonterminals
    }
    return new_grammar, records


def has_direct_left_recursion(grammar: Grammar) -> list[Production]:
    """返回文法中所有直接左递归产生式（用于检测/断言，Issue #9 验收用）。"""
    return [p for p in grammar.productions if p.starts_with_lhs]
