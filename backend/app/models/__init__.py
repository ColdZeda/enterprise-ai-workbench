"""SQLAlchemy 模型。

按业务域分文件（org / purchase / inventory / finance / ai），
**每新增一个模型域，必须在这里 import 一次**，否则 Alembic autogenerate 看不到它。
"""

from __future__ import annotations

from app.models.agent import AgentConfig, AgentExecLog, AgentExecRecord, AgentTask
from app.models.ai import AiAction, AiDraft
from app.models.crm import CrmCustomer, CrmDailyReport, CrmFollow
from app.models.finance import Payable, Payment
from app.models.inventory import InventoryMovement, StockWarn
from app.models.kb import KbChatHistory, KbChunk, KbDocument
from app.models.notice import Notice
from app.models.org import Department, Enterprise, Role, User
from app.models.partner import (
    PartnerConfig,
    PartnerPerformance,
    PartnerSettleFlow,
    PartnerSettleRule,
)
from app.models.prod import WorkOrder
from app.models.purchase import (
    Item,
    PurchaseApproval,
    PurchaseRequest,
    PurchaseRequestItem,
    Receipt,
    ReceiptItem,
    Supplier,
)
from app.models.risk import BizRisk
from app.models.sales import SalesOrder, SalesOrderItem
from app.models.system import OperLog, SysConfig

__all__ = [
    "AgentConfig",
    "AgentExecLog",
    "AgentExecRecord",
    "AgentTask",
    "AiAction",
    "AiDraft",
    "BizRisk",
    "CrmCustomer",
    "CrmDailyReport",
    "CrmFollow",
    "Department",
    "Enterprise",
    "InventoryMovement",
    "Item",
    "KbChatHistory",
    "KbChunk",
    "KbDocument",
    "Notice",
    "OperLog",
    "PartnerConfig",
    "PartnerPerformance",
    "PartnerSettleFlow",
    "PartnerSettleRule",
    "Payable",
    "Payment",
    "PurchaseApproval",
    "PurchaseRequest",
    "PurchaseRequestItem",
    "Receipt",
    "ReceiptItem",
    "Role",
    "SalesOrder",
    "SalesOrderItem",
    "StockWarn",
    "Supplier",
    "SysConfig",
    "User",
    "WorkOrder",
]
