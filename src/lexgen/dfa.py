"""A3 · 子集构造法：ε-NFA → DFA。

DFA 的每个状态对应 NFA 状态集合的一个 ε 闭包（子集）；
转移 = 对子集做 move 后再取 ε 闭包；
接受标记 = 子集内所有接受状态的标记中最小者
（词法层标记是规则序号 → 规则越靠前优先级越高）。

没有转移的符号视为拒绝（部分 DFA），等价于转移到死状态；
这样最小化后的状态数不会被无关的死状态干扰。

排除类 [^..] 的通配边同样子集化：DFA 状态可带一条"通配转移"
（WILDCARD），匹配时显式边优先、否则走通配边。
"""
from __future__ import annotations

from collections import deque

from .nfa import NFA, WILDCARD


class DFA:
    def __init__(self):
        self.transitions = {}   # state -> {sym: state}，sym 可为 WILDCARD
        self.start = 0
        self.accepts = {}       # state -> 标记
        self.alphabet = []      # 参与构造的显式符号表（不含 WILDCARD）

    def states(self) -> set[int]:
        out = set(self.transitions)
        out.update(self.accepts)
        out.add(self.start)
        return out

    @property
    def state_count(self) -> int:
        return len(self.states())

    def match(self, text: str) -> bool:
        """DFA 模拟：判断 text 是否被接受（显式边优先于通配边）。"""
        s = self.start
        for ch in text:
            row = self.transitions.get(s, {})
            nxt = row.get(ch)
            if nxt is None:
                nxt = row.get(WILDCARD)
            if nxt is None:
                return False
            s = nxt
        return s in self.accepts


def nfa_to_dfa(nfa: NFA) -> DFA:
    dfa = DFA()
    dfa.alphabet = nfa.alphabet
    start_set = nfa.epsilon_closure({nfa.start})
    subset_id = {start_set: 0}
    queue = deque([start_set])
    while queue:
        subset = queue.popleft()
        sid = subset_id[subset]
        # 接受标记：子集内规则序号最小的接受状态（优先级最高）
        tag = min((nfa.accepts[s] for s in subset if s in nfa.accepts), default=None)
        if tag is not None:
            dfa.accepts[sid] = tag
        dfa.transitions.setdefault(sid, {})
        for sym in dfa.alphabet:
            target = nfa.epsilon_closure(nfa.move(subset, sym))
            if not target:
                continue    # 无转移 = 拒绝（部分 DFA）
            if target not in subset_id:
                subset_id[target] = len(subset_id)
                queue.append(target)
            dfa.transitions[sid][sym] = subset_id[target]
        # 通配转移：对"其余一切字符"的转移（排除类经此成立）
        wild = nfa.epsilon_closure(nfa.wildcard_move(subset))
        if wild:
            if wild not in subset_id:
                subset_id[wild] = len(subset_id)
                queue.append(wild)
            dfa.transitions[sid][WILDCARD] = subset_id[wild]
    dfa.start = subset_id[start_set]
    return dfa
