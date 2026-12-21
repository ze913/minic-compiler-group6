"""文法（CFG）的数据结构与 .g 文件解析。

对应 Issue #8：文法输入格式设计 & miniC.g。

职责边界：
    输入  = .g 文法文件（文本）
    输出  = Grammar 对象（产生式、非终结符、终结符、开始符号）
    不涉及任何分析算法（那是 left_recursion / ll1_table / predictor 的事）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# 空产生式（ε）在文件里的写法。
# 内部表示用「空元组 ()」，比存一个 "eps" 符号干净：
# 算法里判断"这条产生式右部为空"直接 len(rhs) == 0，不需要特判符号名。
# 但文件里必须显式写 eps（或 ε），不允许留空，避免 "A -> | b" 这种歧义写法。
EPSILON_MARKER = "eps"
EPSILON_MARKERS = {"eps", "ε"}


def fresh_name(base: str, taken: set[str]) -> str:
    """生成一个不与已有符号冲突的新非终结符名。

    消左递归和提左因子都要引入新非终结符，命名规则统一在这里：
    优先课本写法 base + "'"，撞名时退化成 base_1 / base_2 ...
    （撇号在个别工具链里是特殊字符，所以保留数字后缀的退路。）
    """
    candidate = base + "'"
    if candidate not in taken:
        return candidate
    i = 1
    while f"{base}_{i}" in taken:
        i += 1
    return f"{base}_{i}"


class GrammarError(ValueError):
    """文法文件格式错误。"""


@dataclass(frozen=True)
class Production:
    """一条产生式：lhs -> rhs[0] rhs[1] ... rhs[n-1]

    rhs 为空元组 () 表示空产生式（A -> ε）。
    frozen=True 让它可以被哈希、放进集合，方便后面的算法去重。
    """

    lhs: str
    rhs: tuple[str, ...]

    @property
    def is_epsilon(self) -> bool:
        """右部是否为空串 ε。"""
        return self.rhs == ()

    @property
    def starts_with_lhs(self) -> bool:
        """右部第一个符号是否就是左部自身——即「直接左递归」的形式 A -> Aα。

        Issue #9 的检测依据：只要右部非空且打头的是左部，就是直接左递归。
        注意：A -> ε 不算；A -> B A（A 在右部但不在开头）也不算。
        """
        return len(self.rhs) > 0 and self.rhs[0] == self.lhs

    def __str__(self) -> str:
        # 打印时把空产生式还原成 eps，方便调试和 Issue #16 的"改写前后对照"输出
        body = " ".join(self.rhs) if self.rhs else "eps"
        return f"{self.lhs} -> {body}"


@dataclass
class Grammar:
    """一个上下文无关文法 G = (V_N, V_T, S, P)。

    - start        : 开始符号 S（第一条产生式的左部）
    - productions  : 产生式集合 P，保持文件中的书写顺序
    - nonterminals : 非终结符集合 V_N（所有在左部出现过的符号）
    - terminals    : 终结符集合 V_T（只在右部出现、且不在左部出现的符号）
    """

    start: str
    productions: list[Production] = field(default_factory=list)
    nonterminals: set[str] = field(default_factory=set)
    terminals: set[str] = field(default_factory=set)

    # ---------- 查询辅助 ----------

    def productions_of(self, nt: str) -> list[Production]:
        """返回某个非终结符的全部产生式（保持书写顺序）。"""
        return [p for p in self.productions if p.lhs == nt]

    def nonterminal_order(self) -> list[str]:
        """按「首次在左部出现」的顺序返回非终结符列表。

        遍历文法时按这个顺序处理，结果才是确定的、可复现的
        （集合 set 的遍历顺序不稳定，不能用来做有顺序要求的算法）。
        """
        seen: dict[str, None] = {}
        for p in self.productions:
            seen.setdefault(p.lhs, None)
        return list(seen)

    # ---------- 构造 ----------

    @classmethod
    def from_text(cls, text: str) -> "Grammar":
        """从 .g 文本解析出 Grammar。

        解析规则：
          1. 空行、# 开头的行跳过
          2. 每行按第一个 '->' 切成左右两部
          3. 右部按 '|' 切成若干候选式
          4. 每个候选式按空白切成符号序列；eps/ε 表示空串
          5. 非终结符 = 出现在左部的符号；终结符 = 只在右部出现的符号
          6. 开始符号 = 第一条产生式的左部
          7. 续行：不含 '->' 的非注释行并入上一条产生式
             （允许 RelExpr 那种 7 个候选式拆成多行写，否则一行太长）
        """
        # ---- 第一遍：跳过注释/空行，并把续行并回主行 ----
        # 记录 (行号, 文本)：行号取该产生式「起始行」，报错定位够用
        logical_lines: list[tuple[int, str]] = []
        for lineno, raw in enumerate(text.splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "->" in line:
                logical_lines.append((lineno, line))
            else:
                # 续行：必须有上一条产生式可并
                if not logical_lines:
                    raise GrammarError(
                        f"第 {lineno} 行：续行 {raw!r} 出现在任何产生式之前"
                    )
                prev_lineno, prev_text = logical_lines[-1]
                logical_lines[-1] = (prev_lineno, prev_text + " " + line)

        # ---- 第二遍：逐条解析产生式 ----
        productions: list[Production] = []
        for lineno, line in logical_lines:
            # 按 '->' 切分。必须恰好一段左、一段右。
            # 用 split("->") 而不是 partition：可以检测 "A -> B -> C" 这种非法行。
            parts = line.split("->")
            if len(parts) != 2:
                raise GrammarError(f"第 {lineno} 行：应为 '左部 -> 右部'，实际为 {raw!r}")
            lhs = parts[0].strip()
            rhs_text = parts[1].strip()
            if not lhs:
                raise GrammarError(f"第 {lineno} 行：产生式左部为空")
            if any(ch.isspace() for ch in lhs):
                # 左部必须是单个符号。"A B -> C" 是 0 型文法的写法，本项目不支持
                raise GrammarError(f"第 {lineno} 行：左部必须是单个符号，实际为 {lhs!r}")

            # 按 '|' 切候选式
            for alt in rhs_text.split("|"):
                alt = alt.strip()
                if alt == "":
                    raise GrammarError(
                        f"第 {lineno} 行：候选式为空。空产生式请显式写 eps，"
                        f"避免 'A -> | b' 这种歧义"
                    )
                if alt in EPSILON_MARKERS:
                    productions.append(Production(lhs, ()))
                    continue
                symbols = tuple(alt.split())
                # 校验：候选式里不能混入 eps 标记
                # （"A -> b eps" 没有意义，空串不能和别的符号混写）
                if any(s in EPSILON_MARKERS for s in symbols):
                    raise GrammarError(
                        f"第 {lineno} 行：eps/ε 只能单独作为一个候选式，"
                        f"不能和其他符号混写：{alt!r}"
                    )
                productions.append(Production(lhs, symbols))

        if not productions:
            raise GrammarError("文法文件里没有产生式")

        # 推导 V_N / V_T：左部出现过的是非终结符，其余是终结符
        nonterminals: set[str] = set()
        for p in productions:
            nonterminals.add(p.lhs)
        terminals: set[str] = set()
        for p in productions:
            for s in p.rhs:
                if s not in nonterminals:
                    terminals.add(s)

        # 开始符号 = 第一条产生式的左部（文件约定，也是课件约定）
        start = productions[0].lhs
        return cls(
            start=start,
            productions=productions,
            nonterminals=nonterminals,
            terminals=terminals,
        )

    @classmethod
    def from_file(cls, path: str | Path) -> "Grammar":
        """从 .g 文件解析。显式指定 utf-8，避免 Windows 默认 GBK 读中文注释乱码。"""
        p = Path(path)
        # encoding="utf-8" 不能省：minic.g 里有中文注释，
        # 用系统默认编码（Windows 上常是 GBK/CP936）会解码失败
        return cls.from_text(p.read_text(encoding="utf-8"))

    def __str__(self) -> str:
        """打印整个文法（Issue #16 的'改写前后对照'会用到）。"""
        lines = [str(p) for p in self.productions]
        return "\n".join(lines)
