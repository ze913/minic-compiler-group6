"""A1 · 正则表达式解析器（词法规则文件中的模式 → 正则 AST）。

支持的正则语法（自定格式，完整说明见 rules/minic.lex 头部）：
    连接 ab / 选择 a|b / 闭包 a* / 正闭包 a+ / 可选 a? / 分组 (..)
    字符类 [..]（支持范围 a-z、排除类 [^..]、转义）
    转义 \\x（\\n \\r \\t 为控制字符，其余为字面字符）

优先级：| 最低，连接次之，* + ? 最高（经典正则语义）。
"""
from __future__ import annotations

from dataclasses import dataclass


class RegexError(ValueError):
    """正则语法错误（消息中带出错位置）。"""


# ---------- 正则 AST 节点 ----------

@dataclass(frozen=True)
class Char:
    """单个字符。"""
    ch: str


@dataclass(frozen=True)
class CharClass:
    """字符类 [..]；items 每项为 ('char', c) 或 ('range', lo, hi)。"""
    items: tuple
    negated: bool = False

    def chars(self, universe=None) -> set[str]:
        """展开为字符集合；排除类 [^..] 需要给定全集 universe。"""
        out = set()
        for item in self.items:
            if item[0] == "char":
                out.add(item[1])
            else:
                _, lo, hi = item
                out.update(chr(c) for c in range(ord(lo), ord(hi) + 1))
        if self.negated:
            if universe is None:
                raise ValueError("排除类 [^..] 展开需要 universe（字符全集）")
            return set(universe) - out
        return out

    def excluded(self) -> set[str]:
        """排除类中"被排除"的字符集合（正类返回空集）。"""
        if not self.negated:
            return set()
        out = set()
        for item in self.items:
            if item[0] == "char":
                out.add(item[1])
            else:
                _, lo, hi = item
                out.update(chr(c) for c in range(ord(lo), ord(hi) + 1))
        return out


@dataclass(frozen=True)
class Empty:
    """ε（空串）。"""


@dataclass(frozen=True)
class Concat:
    parts: tuple


@dataclass(frozen=True)
class Alt:
    parts: tuple


@dataclass(frozen=True)
class Star:
    inner: object


@dataclass(frozen=True)
class Plus:
    inner: object


@dataclass(frozen=True)
class Optional:
    inner: object


# ---------- 递归下降解析器 ----------

_ESCAPES = {"n": "\n", "r": "\r", "t": "\t"}


class _Parser:
    """按优先级分层：alt → concat → repeat → atom。"""

    def __init__(self, pattern: str):
        self.pat = pattern
        self.pos = 0

    # ---- 游标操作 ----
    def peek(self):
        return self.pat[self.pos] if self.pos < len(self.pat) else None

    def advance(self) -> str:
        ch = self.pat[self.pos]
        self.pos += 1
        return ch

    def error(self, msg):
        raise RegexError(f"{msg}（第 {self.pos} 个字符附近）: {self.pat!r}")

    # ---- 文法层 ----
    def parse(self):
        node = self.parse_alt()
        if self.peek() is not None:
            self.error("多余的字符（缺少 '|' 或括号不匹配）")
        return node

    def parse_alt(self):
        """alt := concat ('|' concat)*"""
        parts = [self.parse_concat()]
        while self.peek() == "|":
            self.advance()
            parts.append(self.parse_concat())
        return Alt(tuple(parts)) if len(parts) > 1 else parts[0]

    def parse_concat(self):
        """concat := repeat*（零个 repeat 即 ε）"""
        parts = []
        while self.peek() not in (None, "|", ")"):
            parts.append(self.parse_repeat())
        if not parts:
            return Empty()
        return Concat(tuple(parts)) if len(parts) > 1 else parts[0]

    def parse_repeat(self):
        """repeat := atom ('*' | '+' | '?')*"""
        node = self.parse_atom()
        while (ch := self.peek()) is not None and ch in "*+?":
            self.advance()
            if ch == "*":
                node = Star(node)
            elif ch == "+":
                node = Plus(node)
            else:
                node = Optional(node)
        return node

    def parse_atom(self):
        ch = self.peek()
        if ch is None:
            self.error("正则意外结束")
        if ch == "(":
            self.advance()
            node = self.parse_alt()
            if self.peek() != ")":
                self.error("缺少右括号 ')'")
            self.advance()
            return node
        if ch == "[":
            return self.parse_charclass()
        if ch == "\\":
            self.advance()
            return Char(self.parse_escape())
        if ch in "|*+?)":
            self.error(f"元字符 {ch!r} 出现在非预期位置")
        self.advance()
        return Char(ch)

    def parse_escape(self) -> str:
        ch = self.peek()
        if ch is None:
            self.error("转义符 '\\' 后缺少字符")
        self.advance()
        return _ESCAPES.get(ch, ch)

    def parse_charclass(self) -> CharClass:
        """[..] / [^..]；']' 作为类中首字符时按字面处理；支持 a-z 范围。"""
        self.advance()  # 吃掉 '['
        negated = False
        if self.peek() == "^":
            self.advance()
            negated = True
        items = []
        while True:
            ch = self.peek()
            if ch is None:
                self.error("字符类缺少右括号 ']'")
            if ch == "]" and items:
                self.advance()
                break
            ch = self.advance()
            escaped = False
            if ch == "\\":
                ch = self.parse_escape()
                escaped = True
            # 只有未转义的 '-' 且前后都有字符时才是范围运算符
            if (not escaped and ch == "-" and items and items[-1][0] == "char"
                    and self.peek() not in (None, "]")):
                lo = items.pop()[1]
                hi = self.advance()
                if hi == "\\":
                    hi = self.parse_escape()
                if hi == "]" or hi is None:
                    self.error("范围右端缺失")
                items.append(("range", lo, hi))
            else:
                items.append(("char", ch))
        if not items:
            self.error("字符类不能为空")
        return CharClass(tuple(items), negated)


def parse_regex(pattern: str):
    """把正则文本解析为正则 AST；语法错误抛 RegexError。"""
    return _Parser(pattern).parse()
