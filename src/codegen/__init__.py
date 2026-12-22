"""mini-C 代码生成模块的公开入口。

成员 D 只从这里取 C 的公开接口，不依赖内部的模块布局。
"""

from .errors import (
    DIVIDE_BY_ZERO_EXIT_CODE,
    DIVIDE_BY_ZERO_MESSAGE,
    SemanticError,
)
from .generator import generate_ir

__all__ = [
    "generate_ir",
    "SemanticError",
    "DIVIDE_BY_ZERO_EXIT_CODE",
    "DIVIDE_BY_ZERO_MESSAGE",
]
