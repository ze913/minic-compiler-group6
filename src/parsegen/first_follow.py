"""FIRST / FOLLOW 集合计算。

对应 Issue #11：FIRST/FOLLOW 集合计算。

两个集合的用途：
    FIRST(α)  决定「该用哪个非 ε 候选」——α 能推出的开头终结符
    FOLLOW(A) 决定「A -> ε 什么时候启用」——A 后面紧跟的终结符

算法都是不动点迭代（反复扫描直到集合不再增大），和课件 4.3.4/4.3.5 一致。
实现里有两处容易写错、注释标了：
  * 算 FIRST(X -> Y1Y2...Yn) 时，一旦某个 Yi 不可空就必须停止往右看；
  * FOLLOW 的初值必须给开始符号加 "#"，漏了会导致 ε 候选漏填表。
"""

from __future__ import annotations

from dataclasses import dataclass

from .grammar import Grammar

# ε（空串）在集合里的标记。
# 不用 None：None 在别处常表示"缺省值"，混进集合容易误判。
# 不用字符串：任何字符串都可能撞上真实符号（比如某文法真有终结符叫 "eps"）。
class _Epsilon:
    __slots__ = ()

    def __repr__(self) -> str:  # 调试/断言失败时打印 EPS，一眼看出是空串
        return "EPS"


EPS = _Epsilon()

# 输入结束符，和课件一致用 "#"
END = "#"


@dataclass
class FirstFollow:
    """一套文法的 FIRST / FOLLOW 计算结果。

    first[X]  : X 为单个文法符号（终结符或非终结符）
    first_seq : 右部符号串（含空串 ()）的 FIRST
    follow[A] : A 为非终结符
    """

    first: dict[str, set]
    follow: dict[str, set]
    nullable: set[str]          # 能推出 ε 的非终结符

    def first_of_seq(self, seq: tuple[str, ...]) -> set:
        """符号串 α 的 FIRST(α)。空串返回 {EPS}。"""
        if not seq:
            return {EPS}
        out: set = set()
        for sym in seq:
            out |= self.first[sym] - {EPS}
            if EPS not in self.first[sym]:
                return out  # 前面的符号都可空才会继续往右看
        out.add(EPS)  # 全部可空
        return out


def compute_first_follow(grammar: Grammar) -> FirstFollow:
    """计算整套文法的 FIRST / FOLLOW。返回值里的集合可直接查。"""
    nonterminals = grammar.nonterminals
    terminals = grammar.terminals

    first: dict[str, set] = {}
    for t in terminals:
        first[t] = {t}
    for nt in nonterminals:
        first[nt] = set()
    follow: dict[str, set] = {nt: set() for nt in nonterminals}

    # ---- FIRST：不动点迭代 ----
    # 每轮对所有产生式放宽一次；直到没有集合再变大才停。
    # 顺序无关（不动点唯一），但按产生式顺序扫能让结果稳定，方便对拍。
    changed = True
    while changed:
        changed = False
        for p in grammar.productions:
            # 右部为空 ⇒ A 可空
            if not p.rhs:
                if EPS not in first[p.lhs]:
                    first[p.lhs].add(EPS)
                    changed = True
                continue
            # 逐个符号看：把 FIRST(Yi)-{ε} 并入，Yi 不可空就停
            carry_eps = True
            for sym in p.rhs:
                addable = first[sym] - {EPS}
                before = len(first[p.lhs])
                first[p.lhs] |= addable
                if len(first[p.lhs]) != before:
                    changed = True
                if EPS not in first[sym]:
                    carry_eps = False
                    break
            if carry_eps:
                if EPS not in first[p.lhs]:
                    first[p.lhs].add(EPS)
                    changed = True

    nullable = {nt for nt in nonterminals if EPS in first[nt]}

    # ---- FOLLOW：不动点迭代 ----
    # 初值：开始符号先放 "#"。漏了这一步，ε 候选在输入结束处就填不进表。
    follow[grammar.start].add(END)
    changed = True
    while changed:
        changed = False
        for p in grammar.productions:
            for i, sym in enumerate(p.rhs):
                if sym not in nonterminals:
                    continue
                rest = p.rhs[i + 1 :]
                # 规则 2：B -> αAβ，把 FIRST(β)-{ε} 并入 FOLLOW(A)
                rest_first = _first_of_seq(first, rest)
                addable = rest_first - {EPS}
                before = len(follow[sym])
                follow[sym] |= addable
                if len(follow[sym]) != before:
                    changed = True
                # 规则 3：β 可空（含 A 在右部最右端）⇒ FOLLOW(B) 并入 FOLLOW(A)
                if EPS in rest_first:
                    before = len(follow[sym])
                    follow[sym] |= follow[p.lhs]
                    if len(follow[sym]) != before:
                        changed = True

    return FirstFollow(first=first, follow=follow, nullable=nullable)


def _first_of_seq(first: dict[str, set], seq: tuple[str, ...]) -> set:
    """内部辅助：按已算好的单符号 FIRST 算符号串的 FIRST。"""
    if not seq:
        return {EPS}
    out: set = set()
    for sym in seq:
        out |= first[sym] - {EPS}
        if EPS not in first[sym]:
            return out
    out.add(EPS)
    return out
