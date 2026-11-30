"""菜单码常量。

一个码 = 一个功能权限 = 前端一个路由的准入条件。
**新增页面必须先在这里加码**，否则 `require_menu` 没有可用的判定依据。
命名规则：`域:动作`，全小写，冒号分隔，不用中文。
"""

from __future__ import annotations

from typing import Final


class Menu:
    # 待办工作台
    TODO: Final = "workbench:todo"
    # 组织
    DEPT: Final = "system:dept"
    ROLE: Final = "system:role"
    USER: Final = "system:user"
    # 主数据
    ITEM: Final = "md:item"
    SUPPLIER: Final = "md:supplier"
    # 采购
    PURCHASE_REQUEST: Final = "purchase:request"
    PURCHASE_APPROVE: Final = "purchase:approve"
    # 库存
    STOCK: Final = "inv:stock"
    # 库存预警台账（自动开自动关，不需要人处理；与待办中心的风险项分工）
    STOCK_WARN: Final = "inv:warn"
    # 财务
    PAYABLE: Final = "fin:payable"
    # 知识库
    KB_DOC: Final = "kb:doc"
    KB_ASK: Final = "kb:ask"
    # CRM
    CRM_CUSTOMER: Final = "crm:customer"
    CRM_PUBLIC: Final = "crm:public"
    CRM_FOLLOW: Final = "crm:follow"
    CRM_DAILY: Final = "crm:daily"
    # 销售订单
    SO_ORDER: Final = "so:order"
    SO_SHIP: Final = "so:ship"
    SO_REPORT: Final = "so:report"
    # 生产
    PROD_WORKORDER: Final = "prod:workorder"
    # 合伙人（4 个 tab 各一个码；风险不在这里，在待办中心）
    PARTNER_CONFIG: Final = "partner:config"
    PARTNER_RULE: Final = "partner:rule"
    PARTNER_PERFORMANCE: Final = "partner:performance"
    PARTNER_SETTLE: Final = "partner:settle"
    # 智能体任务（执行日志走抽屉，不单设码）
    AGENT_TASK: Final = "agent:task"
    # 智能体搭建（4B）：改配置与看试跑记录是两件事，分开
    AGENT_BUILD: Final = "agent:build"
    AGENT_RECORD: Final = "agent:record"
    # 设置：改配置与看操作日志是两件事，不合成一个码
    SYSTEM_CONFIG: Final = "system:config"
    SYSTEM_LOG: Final = "system:log"


ALL_MENU_CODES: Final = (
    Menu.TODO,
    Menu.DEPT,
    Menu.ROLE,
    Menu.USER,
    Menu.ITEM,
    Menu.SUPPLIER,
    Menu.PURCHASE_REQUEST,
    Menu.PURCHASE_APPROVE,
    Menu.STOCK,
    Menu.STOCK_WARN,
    Menu.PAYABLE,
    Menu.KB_DOC,
    Menu.KB_ASK,
    Menu.CRM_CUSTOMER,
    Menu.CRM_PUBLIC,
    Menu.CRM_FOLLOW,
    Menu.CRM_DAILY,
    Menu.SO_ORDER,
    Menu.SO_SHIP,
    Menu.SO_REPORT,
    Menu.PROD_WORKORDER,
    Menu.PARTNER_CONFIG,
    Menu.PARTNER_RULE,
    Menu.PARTNER_PERFORMANCE,
    Menu.PARTNER_SETTLE,
    Menu.AGENT_TASK,
    Menu.AGENT_BUILD,
    Menu.AGENT_RECORD,
    Menu.SYSTEM_CONFIG,
    Menu.SYSTEM_LOG,
)
