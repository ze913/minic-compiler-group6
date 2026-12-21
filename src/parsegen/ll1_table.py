"""LL(1) 分析表构造与冲突检测。

对应 Issue #12：LL(1) 分析表构造 + 冲突检测。

表的形状：行 = 非终结符，列 = 终结符 + "#"（输入结束符）。
表项 M[A][a] = 该用的产生式；缺项 = 出错。

填表规则（课件 4.5.6）：
    对产生式 A -> α
      · a ∈ FIRST(α)        ⇒ M[A][a] = A->α
      · ε ∈ FIRST(α)        ⇒ 对每个 b ∈ FOLLOW(A)，M[A][b] = A->α
    同一格被填两次就是冲突（多重定义）。

关于悬挂 else 的冲突（重点，读代码先看这段）：
    mini-C 提左因子后得到 IfStmt' -> else Statement | ε。
    由于嵌套 if 的存在，else ∈ FOLLOW(IfStmt')，于是
    M[IfStmt'][else] 会同时被 "IfStmt' -> else Statement"（来自 FIRST）
    和 "IfStmt' -> ε"（来自 FOLLOW）填入 —— 这就是"悬挂 else"在
    LL(1) 表上的投影：文法本身有二义性，1 个前瞻符号分不出来。

    团队口径（Issue #36 + 课程 PDF）是「else 与最近的未匹配 if 配对」。
    实现方式：冲突时**显式候选优先于 ε 候选**（prefer_explicit），
    即看到 else 就吃掉，等价于"最近的 if 拿走 else"。
    这和递归下降里"遇到 else 就进 else 分支"的行为一致，
    也是 C/Java 实际编译器采用的约定。

    prefer_explicit=True（默认）：只消解「显式 vs ε」这一种冲突，
    其它冲突（两个显式候选撞 FIRST）一律报错 —— 那才是真二义。
    prefer_explicit=False：严格模式，任何冲突都报错，用于断言
    "mini-C 的确存在悬挂 else 冲突"这一事实。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .first_follow import END, EPS, FirstFollow, compute_first_follow
from .grammar import Grammar, Production


class LL1Conflict(ValueError):
    """LL(1) 表冲突（多重定义）。message 里指明了冲突位置和候选。"""


@dataclass
class ResolvedConflict:
    """一条被消解的冲突记录（悬挂 else 用），留痕给 Issue #16 报告。"""

    nonterminal: str
    terminal: str
    kept: Production        # 保留的产生式（显式候选）
    dropped: Production     # 被放弃的产生式（ε 候选）


@dataclass
class LL1Table:
    """分析表 + 计算过程中的元信息。

    table[A][a] = Production 或 None
    columns     = 全部终结符 + "#"（列的顺序，打印报告用）
    """

    table: dict[str, dict[str, Production | None]]
    columns: list[str]
    first_follow: FirstFollow
    resolved: list[ResolvedConflict] = field(default_factory=list)

    def lookup(self, nonterminal: str, terminal: str) -> Production | None:
        return self.table.get(nonterminal, {}).get(terminal)

    def render(self) -> str:
        """把表打印成文本（答辩展示 / Issue #16 用）。"""
        header = ["M[A,a]"] + self.columns
        rows = [header]
        for nt in self.table:
            row = [nt]
            for col in self.columns:
                prod = self.table[nt][col]
                row.append(str(prod) if prod is not None else "")
            rows.append(row)
        widths = [max(len(r[i]) for r in rows) for i in range(len(header))]
        lines = []
        for r in rows:
            lines.append(" | ".join(c.ljust(w) for c, w in zip(r, widths)))
        return "\n".join(lines)


def build_ll1_table(
    grammar: Grammar,
    *,
    prefer_explicit: bool = True,
    ff: FirstFollow | None = None,
) -> LL1Table:
    """构造 LL(1) 分析表。

    prefer_explicit：见模块 docstring 的悬挂 else 说明。
    ff：可复用外部已算好的 FIRST/FOLLOW，省一次不动点迭代。
    """
    if ff is None:
        ff = compute_first_follow(grammar)

    columns = sorted(grammar.terminals | {END})
    table: dict[str, dict[str, Production | None]] = {
        nt: {col: None for col in columns} for nt in grammar.nonterminals
    }
    resolved: list[ResolvedConflict] = []

    # 先按 FIRST 填显式终结符，再为可空右部按 FOLLOW 填表。
    # 顺序很重要：保证"显式 vs ε"冲突时显式候选已经占格，
    # ε 候选要么跳过要么被消解，不会反过来把显式候选顶掉。
    nullable_prods: list[Production] = []
    for p in grammar.productions:
        first = ff.first_of_seq(p.rhs)
        # 非空右部也可能间接推出 ε，例如 Program -> StatementList。
        if EPS in first:
            nullable_prods.append(p)
        for a in first:
            if a is EPS:
                continue
            _fill(table, p.lhs, a, p, prefer_explicit, resolved)

    for p in nullable_prods:
        for b in ff.follow[p.lhs]:
            if b is EPS:
                continue
            _fill(table, p.lhs, b, p, prefer_explicit, resolved)

    return LL1Table(
        table=table,
        columns=columns,
        first_follow=ff,
        resolved=resolved,
    )


def _fill(
    table: dict[str, dict[str, Production | None]],
    nt: str,
    col: str,
    prod: Production,
    prefer_explicit: bool,
    resolved: list[ResolvedConflict],
) -> None:
    """往表里填一格，处理冲突。"""
    existing = table[nt][col]
    if existing is None:
        table[nt][col] = prod
        return
    if existing == prod:
        return  # 同一条产生式重复到达（可空链导致），不是冲突

    # 冲突：两格不同。只有「一条显式、一条 ε」且允许消解时才放过。
    new_is_eps = not prod.rhs
    old_is_eps = not existing.rhs
    if prefer_explicit and new_is_eps != old_is_eps:
        kept, dropped = (existing, prod) if old_is_eps is False else (prod, existing)
        # 显式候选保留；ε 候选放弃。表保持不动（显式候选先填已经占格）。
        resolved.append(
            ResolvedConflict(
                nonterminal=nt, terminal=col, kept=kept, dropped=dropped
            )
        )
        return

    raise LL1Conflict(
        f"表项 M[{nt}, {col}] 多重定义：{existing} 与 {prod}。"
        f"{'请消除左递归/左公因子，或该文法不是 LL(1)' }"
    )
