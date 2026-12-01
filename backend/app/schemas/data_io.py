"""批量导入导出的出入参。

只有导入需要出入参：模板与导出直接回文件流（不套信封），前端按 blob 收。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ImportErrorOut(BaseModel):
    """一行出错就记一条：行号是**文件里的物理行号**（表头算第 1 行，和 Excel 左侧对得上）。"""

    row: int = Field(description="文件行号，从 1 开始（表头在第 1 行）")
    column: str = Field(description="列名；整行性的问题放空串")
    message: str = Field(description="给人看的原因")


class ImportResultOut(BaseModel):
    """导入结果。

    `imported = 0` 且 `errors` 非空，表示**一条都没写**（整批全有或全无）。
    `errors` 只回前 50 条；**真实出错行数看 `error_count`**——两万行文件里错一半时，
    回两千条错误既没人看，也没必要。
    """

    kind: str
    total: int = Field(description="文件里的数据行数（不含表头与说明行）")
    imported: int = Field(description="真正写进库的行数")
    error_count: int = Field(default=0, description="出错行数（可能多于 errors 长度）")
    errors: list[ImportErrorOut] = Field(default_factory=list)
