"""AI 场景枚举。

一个场景 = 一类业务问题的固定提示词与工具集。**场景由服务端代码决定，不由前端传字符串**
（前端只能传枚举值，未知值直接 422），否则等于把提示词注入面开给客户端。
"""

from __future__ import annotations

from enum import StrEnum


class Scene(StrEnum):
    # 补货建议：看库存/在途，给出该补什么
    PURCHASE_REPLENISH = "purchase_replenish"
    # 库存体检：只说事实与异常，不建单
    STOCK_INSIGHT = "stock_insight"
    # 供应商情况：报价与交期
    SUPPLIER_INSIGHT = "supplier_insight"
    # 草稿解释：为什么这么填（期二下半段接）
    DRAFT_EXPLAIN = "draft_explain"
    # 智能体晨报：把规则算好的事实写成一段人话。**没有工具可调**——
    # 它不是"让模型去查"，是"让模型把已经查好的结果说清楚"。
    AGENT_DIGEST = "agent_digest"
    # 智能体搭建（4B）：配置里写死的只读工具，按顺序跑完再让模型写摘要。
    # 模型**也不能在这里挑工具**——`tools` / `chain` 是人在页面上勾的。
    AGENT_BUILD = "agent_build"


# 场景 → 允许使用的工具。**不在表里的场景没有工具可调**（默认拒绝）。
SCENE_TOOLS: dict[Scene, tuple[str, ...]] = {
    Scene.PURCHASE_REPLENISH: (
        "query_stock",
        "query_supplier",
        "query_price_history",
        "query_pending_requests",
        "draft_purchase_request",
        "revise_draft",
    ),
    Scene.STOCK_INSIGHT: ("query_stock",),
    Scene.SUPPLIER_INSIGHT: ("query_supplier", "query_price_history"),
    Scene.DRAFT_EXPLAIN: ("revise_draft",),
    Scene.AGENT_DIGEST: (),
    # 只给只读工具：搭建页试跑不建单，避免和"草稿确认协议"纠缠（那条路必须人工点确认）
    Scene.AGENT_BUILD: (
        "query_stock",
        "query_supplier",
        "query_price_history",
        "query_pending_requests",
    ),
}


def tools_of(scene: Scene) -> tuple[str, ...]:
    return SCENE_TOOLS.get(scene, ())
