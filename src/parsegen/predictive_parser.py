"""表驱动预测分析器（LL(1)）。

对应 Issue #13（表驱动预测分析器）与 Issue #14（语法错误报告与 panic 恢复）。

三大组成（课件 4.5.2）：
    1. LL(1) 分析表  —— ll1_table.build_ll1_table 的产物
    2. 符号栈        —— 显式栈，栈底 "#"，栈顶为当前待匹配符号
    3. 总控程序      —— PredictiveParser.parse

四种动作（课件 4.5.5）：
    成功   栈顶和输入都是 "#"
    匹配   栈顶终结符 == 当前输入 → 弹栈、输入前进
    推导   栈顶非终结符 A，查 M[A][a] 得 A->X1..Xk → 弹 A、Xk..X1 逆序压栈
    出错   表项为空 / 终结符对不上 → 走 panic 恢复

AST 构造（语法制导翻译）：
    展开 A -> X1..Xk 时压一个"归约标记"，记录该产生式、右部符号数 k、
    以及当时 value 栈的深度 base。右部逐个解析完后各有一个结果压进
    value 栈；归约标记到栈顶时弹出 k 个子结果，调 actions[产生式] 拼出
    A 的结果。ε 产生式 k=0，动作收到空列表。

    归约标记记 base 深度是为了 panic 恢复时能干净地丢掉半成品：
    丢弃标记就该把它已经攒下的子结果一并弹掉，否则 value 栈会错位。

悬挂 else：
    M[IfStmt'][else] 已在建表阶段按"显式优先"消解，这里只管查表，
    不需要额外逻辑。查到 else 候选就吃掉，自然实现"最近 if 拿走 else"。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .first_follow import END
from .grammar import Grammar, Production
from .ll1_table import LL1Table


class SyntaxError_(Exception):
    """语法错误。message 为 2.5 节固定格式的完整信息。

    命名带下划线避免和内建 SyntaxError 混淆 —— 调用方 except 时不会
    误吞掉 Python 自身的 SyntaxError。
    """

    def __init__(self, message: str, errors: list[str] | None = None):
        super().__init__(message)
        self.errors = errors or [message]


@dataclass
class _Reduce:
    """归约标记：轮到它说明该产生式的右部已全部解析完。"""

    production: Production
    arity: int          # 右部符号个数（ε 为 0）
    base: int           # 展开时 value 栈的深度


@dataclass
class ParseResult:
    """parse 的返回值。errors 非空表示走了 panic 恢复，ast 可能不完整。"""

    ast: list | None
    errors: list[str] = field(default_factory=list)


class PredictiveParser:
    """表驱动预测分析器。

    tokens 是 A 产出的 Token 列表（src.lexgen.driver.Token，或任何带
    type/lexeme/value/line/col 字段的对象）。
    actions 的键是 (左部, 右部元组)，值是 (children) -> result 的可调用对象，
    按不同文法换一套即可，分析器本身不绑定 mini-C。
    """

    # panic 恢复的同步符号：跳过输入到这些符号再尝试继续。
    # 分号是语句边界、右花括号是块边界、# 是输入结束 —— 按语句粒度恢复。
    _SYNC = {";", "}", END}

    def __init__(
        self,
        grammar: Grammar,
        table: LL1Table,
        tokens: list,
        actions: dict[tuple[str, tuple[str, ...]], object],
    ):
        self.grammar = grammar
        self.table = table
        self.tokens = list(tokens)
        self.actions = actions

        self.pos = 0            # 当前输入下标
        self.errors: list[str] = []
        self._stack: list = []
        self._values: list = []

    # ------------------------------------------------------------------
    # Token → 文法终结符
    # ------------------------------------------------------------------

    @staticmethod
    def _symbol_of(token) -> str:
        """把 Token 映射成文法里的终结符名。

        IDENT/NUMBER 是词法层的类型名，直接当终结符；关键字、运算符、
        界符按词素（lexeme）匹配 —— 文法里写的是 "int"、"+"、";" 这些
        字面符号。EOF 映射成 "#"。
        """
        if token.type == "EOF":
            return END
        if token.type in ("IDENT", "NUMBER"):
            return token.type
        return token.lexeme

    def _cur(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _cur_symbol(self) -> str:
        tok = self._cur()
        return self._symbol_of(tok) if tok is not None else END

    def _lexeme(self) -> str:
        """当前输入的词素；输入已耗尽时给个可读的占位。"""
        tok = self._cur()
        return tok.lexeme if tok is not None else "<输入结束>"

    # ------------------------------------------------------------------
    # 主流程
    # ------------------------------------------------------------------

    def parse(self) -> ParseResult:
        """跑完整个输入。

        无错误时 errors 为空、ast 是完整的语句列表；
        有错误时 errors 是 2.5 格式的错误信息（panic 恢复可能攒下多条）。
        """
        self._stack = [END, self.grammar.start]   # 栈底 #，栈顶开始符号
        self._values = []
        self.errors = []

        while self._stack:
            top = self._stack[-1]

            # ---- 归约标记到栈顶：拼出当前非终结符的结果 ----
            if isinstance(top, _Reduce):
                self._reduce(top)
                continue

            sym = top
            cur = self._cur()
            cur_sym = self._cur_symbol()

            # ---- 成功 ----
            if sym == END:
                if cur_sym == END:
                    break
                self._fail(cur, f"期望输入结束，实际 '{self._lexeme()}'")
                continue

            # ---- 终结符匹配 ----
            if sym not in self.grammar.nonterminals:
                if sym == cur_sym:
                    # 终结符的解析结果就是 Token 本身（动作要用 IDENT 的名字/位置）
                    self._values.append(cur)
                    self._stack.pop()
                    self.pos += 1
                else:
                    self._fail(cur, f"期望 '{sym}'，实际 '{self._lexeme()}'")
                continue

            # ---- 非终结符：查表推导 ----
            prod = self.table.lookup(sym, cur_sym)
            if prod is None:
                self._fail(cur, f"期望 {self._expected(sym)}，实际 '{self._lexeme()}'")
                continue

            self._stack.pop()
            self._expand(prod)

        ast = self._values[-1] if self._values else None
        return ParseResult(ast=ast, errors=list(self.errors))

    def _expand(self, prod: Production) -> None:
        """展开一条产生式：压归约标记，右部逆序压栈（右部在栈顶）。"""
        self._stack.append(_Reduce(prod, len(prod.rhs), len(self._values)))
        for sym in reversed(prod.rhs):
            self._stack.append(sym)

    def _reduce(self, marker: _Reduce) -> None:
        """触发归约：弹出 k 个子结果，调语义动作拼出父结果。

        先校验子结果个数。panic 恢复会把半截子树连同它的归约标记一起
        丢掉，于是外层标记到栈顶时凑不齐 arity 个子结果 —— 这种产生式
        没拼完整，丢弃标记而不是硬拼，否则语义动作会拿到错位的 Token。
        丢弃会向上传导：父产生式同样凑不齐、同样丢弃，直到一个完整的
        子树边界。错误路径下 AST 本来就是残缺的，errors 才是交付物。
        """
        self._stack.pop()
        if len(self._values) < marker.base + marker.arity:
            del self._values[marker.base :]
            return
        children = self._values[marker.base :]
        del self._values[marker.base :]
        fn = self.actions.get((marker.production.lhs, marker.production.rhs))
        if fn is None:
            raise AssertionError(f"缺语义动作：{marker.production}")
        self._values.append(fn(children))

    # ------------------------------------------------------------------
    # 报错 + panic 恢复（Issue #14）
    # ------------------------------------------------------------------

    def _expected(self, nt: str) -> str:
        """该非终结符可选的开头终结符，拼进报错文案。"""
        firsts = sorted(
            col
            for col, prod in self.table.table.get(nt, {}).items()
            if prod is not None
        )
        return "/".join(f"'{t}'" for t in firsts) if firsts else "<无可用候选>"

    def _fail(self, token, detail: str) -> None:
        """记一条 2.5 格式错误，然后 panic 恢复。"""
        if token is None:
            msg = f"[语法错误] line ?, col ?: {detail}"
        else:
            msg = f"[语法错误] line {token.line}, col {token.col}: {detail}"
        self.errors.append(msg)
        self._panic()

    def _panic(self) -> None:
        """跳过输入到同步符号，并把栈弹到能继续的位置。

        一次编译报多个错误而不是遇错即停，改完一个错不用重跑整个编译。

        兜底保证进展：极端情况（栈已退到只剩 "#"，输入却还没结束）下
        跳输入和弹栈都无事可做，必须强制丢掉当前输入符，否则主循环会
        反复报错、反复恢复、永不前进 —— 死循环。
        """
        pos_before, depth_before = self.pos, len(self._stack)

        # 1) 丢弃输入直到同步符号（或输入结束）
        while self._cur() is not None and self._cur_symbol() not in self._SYNC:
            self.pos += 1

        # 2) 弹栈直到栈顶是当前同步符号（或栈空）。
        #    弹掉归约标记时把它攒下的子结果一并丢掉，保持 value 栈对齐。
        cur_sym = self._cur_symbol()
        while self._stack:
            top = self._stack[-1]
            if isinstance(top, _Reduce):
                self._stack.pop()
                del self._values[top.base :]
                continue
            if top == cur_sym or top == END:
                break
            self._stack.pop()

        # 3) 兜底：这次恢复若既没跳输入也没弹栈，强制丢弃当前输入符
        if (
            self.pos == pos_before
            and len(self._stack) == depth_before
            and self._cur() is not None
        ):
            self.pos += 1
