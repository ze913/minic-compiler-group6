"""词法分析演示：内置例子 → 分析 → 打印 Token 流（或错误信息）。

    python run_lexer.py
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

# 项目根目录(本文件位于 tests/test_lexgen/ 下)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.lexgen import Lexer, LexError

# ==================== 在这里加/改例子 ====================
EXAMPLES = [
    # 正确例子 1：五类 Token 全覆盖
    """int a = 3;
if (a >= 1) write(a); else read(b);
""",
    # 正确例子 2：注释和空白被跳过
    """// 注释里的 if @ 12ab 都不报错
int x = 12; /* 块注释 while read */
write(x);
""",
    # 错误例子 1：非法数字
    "int n = 12ab;",
    # 错误例子 2：非法字符
    "x = @ 3;",
]
# ========================================================

lexer = Lexer.from_file(PROJECT_ROOT / "rules" / "minic.lex")

for i, source in enumerate(EXAMPLES, 1):
    print("=" * 50)
    print(f"例子 {i} 输入:")
    print("=" * 50)
    print(source.rstrip())
    print("-" * 50)
    print("输出:")
    try:
        for t in lexer.tokenize(source):
            val = f" value={t.value}" if t.value is not None else ""
            print(f"  {t.type:<8} {t.lexeme!r:<14} line={t.line} col={t.col}{val}")
    except LexError as e:
        print(f"  {e}")
    print()
