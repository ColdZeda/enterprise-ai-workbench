"""知识库检索链路的错误类型。

和 `ai/gateway.py` 的区别：网关的铁律是"永不抛异常、必带降级原因"；这里恰恰相反——
**provider 失败必须显式抛出来**，由检索层决定"退到关键词检索"还是"整单失败"。
把降级决定留在调用方，比在这里猜要诚实。
"""

from __future__ import annotations


class KBError(Exception):
    """知识库相关错误的基类。"""


class ProviderUnavailable(KBError):
    """向量化 / 精排 provider 不可用：没装依赖、没配地址、超时、返回体不合法。

    调用方（检索层）捕获它之后应当降级到关键词检索，并把降级原因写进响应。
    """


class DimensionMismatch(KBError):
    """provider 返回的维度与 `EAW_EMBED_DIM` 不一致。

    这不是"可能出问题"，而是"一定出问题"：`kb_chunk.embedding` 是 `vector(N)`，
    维度不对的向量连插入都会失败。所以宁可在第一次调用时炸，也不要写进半张表。
    """
