"""SQLAlchemy 模型。

按业务域分文件（org / purchase / inventory / finance / kb / agent / ai），
**每新增一个模型域，必须在这里 import 一次**，否则 Alembic autogenerate 看不到它。
"""

from __future__ import annotations

from app.models.org import Department, Enterprise, Role, User

__all__ = ["Department", "Enterprise", "Role", "User"]
