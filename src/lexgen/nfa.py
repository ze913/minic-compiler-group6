"""A2 · Thompson 构造法：正则 AST → ε-NFA。

构造规则（对每个子表达式递归构造"单入口、单出口"的 NFA 片段）：
    ε        ：一个状态，入口即出口
    字符 c   ：新起两个状态，一条 c 边
    正字符类 ：新起两个状态，类中每个字符一条边
    排除类   ：入口带一条"通配边"（无显式边时匹配任意字符），
              被排除的字符显式连到一个死状态（保证它们不匹配）
    连接 AB  ：A 的出口 ε 连到 B 的入口
    选择 A|B ：新入口 ε 分叉到 A、B 入口；两者出口 ε 汇合到新出口
    闭包 A*  ：新入口 ε 到 A 入口；A 出口 ε 回 A 入口（重复）与新出口（跳过）
    正闭包 + / 可选 ? ：由 A+ ≡ AA*、A? ≡ A|ε 归约

得到的 NFA 状态数为 O(正则长度)；入口状态记作 start，出口状态记入
accepts（单模式为 True；词法规则合并后为规则序号）。

通配边（WILDCARD）语义：move 时显式边优先、否则走通配边——
这样 [^..] 能匹配任意字符（含中文等非 ASCII），而不是被限制在
某个预先枚举的字符全集里。
"""
from __future__ import annotations

from .regex import Char, CharClass, Empty, Concat, Alt, Star, Plus, Optional

# 通配边标记：当某状态对字符 c 没有显式转移时，走通配边
WILDCARD = object()


class NFA:
    """ε-NFA：transitions[src][sym] = 目标状态集合。
    sym 为 None 表示 ε 边；sym 为 WILDCARD 表示通配边。"""

    def __init__(self):
        self.transitions = {}
        self.start = 0
        self.accepts = {}          # state -> 标记（True 或词法规则序号）
        self._next = 0

    def new_state(self) -> int:
        s = self._next
        self._next += 1
        return s

    def add_edge(self, src, sym, dst):
        self.transitions.setdefault(src, {}).setdefault(sym, set()).add(dst)

    @property
    def state_count(self) -> int:
        return self._next

    @property
    def alphabet(self) -> list[str]:
        syms = {sym for d in self.transitions.values() for sym in d
                if sym is not None and sym is not WILDCARD}
        return sorted(syms)

    def epsilon_closure(self, states) -> frozenset:
        """ε 闭包：从给定集合出发只走 ε 边可达的全部状态（含自身）。"""
        out = set(states)
        stack = list(states)
        while stack:
            for t in self.transitions.get(stack.pop(), {}).get(None, ()):
                if t not in out:
                    out.add(t)
                    stack.append(t)
        return frozenset(out)

    def move(self, states, sym) -> frozenset:
        """走一条 sym 边的目标集合（不含 ε 闭包）；显式边优先于通配边。"""
        out = set()
        for s in states:
            d = self.transitions.get(s, {})
            if sym in d:
                out.update(d[sym])
            elif WILDCARD in d:
                out.update(d[WILDCARD])
        return frozenset(out)

    def wildcard_move(self, states) -> frozenset:
        """所有状态的通配边目标集合（子集构造用）。"""
        out = set()
        for s in states:
            out.update(self.transitions.get(s, {}).get(WILDCARD, ()))
        return frozenset(out)

    def match(self, text: str) -> bool:
        """NFA 模拟：判断 text 是否属于该 NFA 的语言。"""
        cur = self.epsilon_closure({self.start})
        for ch in text:
            cur = self.epsilon_closure(self.move(cur, ch))
            if not cur:
                return False
        return any(s in self.accepts for s in cur)


def regex_to_nfa(node) -> NFA:
    """Thompson 构造：正则 AST → ε-NFA。"""
    nfa = NFA()
    start, accept = _build(node, nfa)
    nfa.start = start
    nfa.accepts[accept] = True
    return nfa


def _build(node, nfa: NFA) -> tuple[int, int]:
    """递归构造片段，返回 (入口, 出口)。"""
    if isinstance(node, Empty):
        s = nfa.new_state()
        return s, s
    if isinstance(node, Char):
        s, a = nfa.new_state(), nfa.new_state()
        nfa.add_edge(s, node.ch, a)
        return s, a
    if isinstance(node, CharClass):
        s, a = nfa.new_state(), nfa.new_state()
        if node.negated:
            # 通配边匹配"其余一切字符"；被排除的字符显式连到死状态
            nfa.add_edge(s, WILDCARD, a)
            dead = nfa.new_state()
            for ch in node.excluded():
                nfa.add_edge(s, ch, dead)
        else:
            for ch in node.chars():
                nfa.add_edge(s, ch, a)
        return s, a
    if isinstance(node, Concat):
        s, a = _build(node.parts[0], nfa)
        for part in node.parts[1:]:
            s1, a1 = _build(part, nfa)
            nfa.add_edge(a, None, s1)    # 前片段出口 ε→ 后片段入口
            a = a1
        return s, a
    if isinstance(node, Alt):
        # 先构造各分支片段，再加"分叉/汇合"的入口与出口状态
        frags = [_build(part, nfa) for part in node.parts]
        s, a = nfa.new_state(), nfa.new_state()
        for si, ai in frags:
            nfa.add_edge(s, None, si)
            nfa.add_edge(ai, None, a)
        return s, a
    if isinstance(node, Star):
        # 先构造被闭包的片段，再包上入口/出口
        si, ai = _build(node.inner, nfa)
        s, a = nfa.new_state(), nfa.new_state()
        nfa.add_edge(s, None, si)    # 进入子片段
        nfa.add_edge(ai, None, a)    # 离开子片段
        nfa.add_edge(s, None, a)     # 匹配 0 次（跳过）
        nfa.add_edge(ai, None, si)   # 再匹配一次（重复）
        return s, a
    if isinstance(node, Plus):
        # A+ ≡ A A*
        return _build(Concat((node.inner, Star(node.inner))), nfa)
    if isinstance(node, Optional):
        # A? ≡ A | ε
        return _build(Alt((node.inner, Empty())), nfa)
    raise TypeError(f"未知正则节点: {node!r}")


def union_nfas(fragments) -> NFA:
    """把若干 (NFA, 标记) 片段合并为一个 NFA：

    新入口 ε 连到每个片段入口；各片段接受状态标上各自标记。
    词法层用它把每条规则的正则拼成一个"总 NFA"。
    """
    merged = NFA()
    new_start = merged.new_state()
    for frag, tag in fragments:
        offset = merged._next
        remap = {s: offset + s for s in range(frag.state_count)}
        merged._next += frag.state_count
        for src, d in frag.transitions.items():
            for sym, targets in d.items():
                for t in targets:
                    merged.add_edge(remap[src], sym, remap[t])
        for acc in frag.accepts:
            merged.accepts[remap[acc]] = tag
        merged.add_edge(new_start, None, remap[frag.start])
    merged.start = new_start
    return merged
