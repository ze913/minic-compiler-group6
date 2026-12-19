"""A7（P2 加分）· NFA/DFA 可视化：输出 Graphviz DOT 文本。

渲染方式（需本地安装 Graphviz）：
    dot -Tpng 输出.dot -o 输出.png

接受状态画双圈，ε 边标 ε，起点加无标签入口箭头；
实现只拼 DOT 文本，不引入任何绘图依赖。
"""
from __future__ import annotations

from .dfa import DFA
from .nfa import NFA, WILDCARD


def _escape(label: str) -> str:
    return label.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _sym_label(sym) -> str:
    if sym is None:
        return "ε"
    if sym is WILDCARD:
        return "Σ"   # 其余任意字符
    return _escape(sym)


def nfa_to_dot(nfa: NFA, name: str = "NFA") -> str:
    lines = [
        f"digraph {name} {{",
        "  rankdir=LR;",
        '  node [shape=circle];',
        '  _start [shape=point, label=""];',
        f"  _start -> {nfa.start};",
    ]
    for s in range(nfa.state_count):
        shape = "doublecircle" if s in nfa.accepts else "circle"
        lines.append(f'  {s} [shape={shape}, label="{s}"];')
    for src in sorted(nfa.transitions):
        for sym, targets in nfa.transitions[src].items():
            lab = _sym_label(sym)
            for tgt in sorted(targets):
                lines.append(f'  {src} -> {tgt} [label="{lab}"];')
    lines.append("}")
    return "\n".join(lines)


def dfa_to_dot(dfa: DFA, name: str = "DFA") -> str:
    lines = [
        f"digraph {name} {{",
        "  rankdir=LR;",
        '  node [shape=circle];',
        '  _start [shape=point, label=""];',
        f"  _start -> {dfa.start};",
    ]
    for s in sorted(dfa.states()):
        if s in dfa.accepts:
            label = f"{s}\\n{dfa.accepts[s]}"
            lines.append(f'  {s} [shape=doublecircle, label="{label}"];')
        else:
            lines.append(f'  {s} [shape=circle, label="{s}"];')
    for src in sorted(dfa.transitions):
        for sym, tgt in sorted(dfa.transitions[src].items(), key=lambda kv: str(kv[0])):
            lines.append(f'  {src} -> {tgt} [label="{_sym_label(sym)}"];')
    lines.append("}")
    return "\n".join(lines)
