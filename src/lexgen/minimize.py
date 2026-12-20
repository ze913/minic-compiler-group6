"""A4 · 等价状态法（划分细化）：DFA 最小化。

算法（Moore 划分细化）：
  1. 初始划分：接受状态按标记分组（不同 Token 类型的规则不得合并），
     其余状态一组；
  2. 细化：对每组按"转移签名"细分 —— 对每个符号，两状态要么都无
     转移、要么转移到同一组，否则可分；
  3. 直到组数不再变化；每组即一个等价类，输出等价类为状态的最小 DFA。

正确性依据：两状态等价 ⟺ 二者对任意输入串表现一致；签名细分
恰好把"当前可区分"的状态分开，不动点处同组状态已不可区分。
"""
from __future__ import annotations

from .dfa import DFA
from .nfa import WILDCARD


def minimize_dfa(dfa: DFA) -> DFA:
    states = sorted(dfa.states())
    # 签名里把通配边当作一个额外的"符号"：有无通配边/通配边去向
    # 不同的状态不可合并（否则排除类的语义会被破坏）
    symbols = list(dfa.alphabet) + [WILDCARD]

    # 1. 初始划分：接受状态按标记分组，非接受状态一组
    group_of = {}
    key_to_gid = {}
    for s in states:
        key = ("acc", dfa.accepts[s]) if s in dfa.accepts else ("rej",)
        if key not in key_to_gid:
            key_to_gid[key] = len(key_to_gid)
        group_of[s] = key_to_gid[key]
    prev_count = len(key_to_gid)

    # 2. 反复按转移签名细化，直到组数不再变化
    while True:
        signature = {}
        for s in states:
            row = dfa.transitions.get(s, {})
            signature[s] = tuple(
                group_of.get(row[sym], -1) if sym in row else -1
                for sym in symbols
            )
        buckets = {}
        new_group_of = {}
        for s in states:
            key = (group_of[s], signature[s])
            if key not in buckets:
                buckets[key] = len(buckets)
            new_group_of[s] = buckets[key]
        if len(buckets) == prev_count:
            group_of = new_group_of   # 组数不变 → 已达不动点（划分相同）
            break
        group_of = new_group_of
        prev_count = len(buckets)

    # 3. 用最终等价类构建最小 DFA
    final_ids = sorted(set(group_of.values()))
    rep = {}
    for s in states:
        rep.setdefault(group_of[s], s)

    mini = DFA()
    mini.alphabet = list(dfa.alphabet)
    for gid in final_ids:
        s = rep[gid]
        row = {}
        for sym in symbols:
            if sym in dfa.transitions.get(s, {}):
                row[sym] = group_of[dfa.transitions[s][sym]]
        if row:
            mini.transitions[gid] = row
        if s in dfa.accepts:
            mini.accepts[gid] = dfa.accepts[s]
    mini.start = group_of[dfa.start]
    return mini
