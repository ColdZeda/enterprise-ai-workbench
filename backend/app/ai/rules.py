"""确定性规则引擎：无模型时它负责"听懂"和"说人话"。

要求：

- **可复现**：同样的输入必然同样的输出，不掺随机、不掺时间。
- **敢说不懂**：认不出意图就明确说"我没听懂，可以这样问"，不许硬猜然后编数据。
- **数据只能来自工具返回值**：这里只做字符串组装，不查库、不臆造数字。
"""

from __future__ import annotations

import re
from typing import Any, Final

from app.ai.scenes import Scene

# 意图关键词。顺序有意义：先匹配更具体的（价格 → 供应商 → 库存 → 在途）
_INTENT_RULES: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    (
        "query_price_history",
        ("价格", "报价", "多少钱", "贵", "便宜", "历史价", "采购价", "单价"),
    ),
    ("query_supplier", ("供应商", "厂商", "交期", "账期", "谁供")),
    ("query_pending_requests", ("在途", "待审", "审批中", "还没到", "申请")),
    ("query_stock", ("库存", "备货", "补货", "低", "缺", "安全线", "还剩")),
)

_WANTS_LOW_STOCK: Final = re.compile(r"低|缺|补货|安全线|不够")

# 物料编码形如 IT-002。查历史价必须有具体物料，所以从问题里抠编码，
# 抠不到就不猜——宁可走"没听懂"，也不能拿别的物料的价格冒充。
_ITEM_CODE: Final = re.compile(r"\b([A-Z]{2}-\d{2,4})\b")


def detect(message: str, scene: Scene) -> tuple[str | None, dict[str, Any]]:
    """返回（工具名, 参数）。认不出来返回 (None, {})。"""
    text = message.strip()
    item_code = _ITEM_CODE.search(text)
    for tool, keywords in _INTENT_RULES:
        if not any(keyword in text for keyword in keywords):
            continue
        if tool == "query_stock":
            args: dict[str, Any] = {"below_safety": bool(_WANTS_LOW_STOCK.search(text))}
            if item_code:
                args["keyword"] = item_code.group(1)
            return tool, args
        if tool == "query_price_history":
            if item_code is None:
                # 问价格但没说是哪个物料 → 不猜，交给 help_text
                return None, {}
            return tool, {"item_code": item_code.group(1)}
        return tool, {}
    # 场景本身就有默认动作：补货场景下，说不清就先看低库存
    if scene is Scene.PURCHASE_REPLENISH:
        return "query_stock", {"below_safety": True}
    return None, {}


def help_text() -> str:
    return (
        "我可以查这几件事，你换个说法再问一次：\n"
        "· 哪些物料库存低于安全线（补货）\n"
        "· 某个物料的库存与最近采购价\n"
        "· 现有供应商的账期与联系方式\n"
        "· 还在审批中、没到货的采购申请"
    )


def _money(value: Any) -> str:
    return f"{value}"


def compose_reply(tool_name: str, result: dict[str, Any]) -> str:
    """把工具结果说成人话。**不加任何工具没给的数据。**"""
    if tool_name == "query_stock":
        items = result.get("items") or []
        if not items:
            scope = "低于安全线的" if result.get("below_safety") else ""
            return f"当前没有{scope}物料需要处理。"
        lines = [
            f"共 {len(items)} 个物料需要关注："
            if result.get("below_safety")
            else f"共 {len(items)} 个物料："
        ]
        for row in items[:5]:
            lines.append(
                f"· {row['code']} {row['name']}：库存 {row['stock_num']}{row['unit']}，"
                f"安全线 {row['safety_stock']}{row['unit']}"
            )
        if len(items) > 5:
            lines.append(f"（还有 {len(items) - 5} 个，去库存页看全部）")
        return "\n".join(lines)

    if tool_name == "query_supplier":
        rows = result.get("items") or []
        if not rows:
            return "没有查到供应商。"
        lines = [f"共 {len(rows)} 家供应商："]
        for row in rows[:5]:
            lines.append(
                f"· {row['name']}（{row['code']}）账期 {row['credit_days']} 天，"
                f"联系人 {row.get('contact_name') or '未填'}"
            )
        return "\n".join(lines)

    if tool_name == "query_price_history":
        rows = result.get("items") or []
        if not rows:
            return "这个物料还没有历史采购价。"
        lines = [f"{result.get('item_code')} 最近 {len(rows)} 次采购价："]
        for row in rows[:5]:
            lines.append(f"· {row['unit_price']} 元 / {row['no']}（{row['receipt_no']}）")
        return "\n".join(lines)

    if tool_name == "query_pending_requests":
        rows = result.get("items") or []
        if not rows:
            return "没有在途的采购申请。"
        lines = [f"共 {len(rows)} 张在途申请："]
        for row in rows[:5]:
            lines.append(f"· {row['no']}：{row['total_amount']} 元，状态 {row['approval_status']}")
        return "\n".join(lines)

    return "查询已完成。"


def compose_degraded_note(reason: str | None) -> str:
    """把降级原因翻译成用户能懂的一句话。**必须显式标注降级**，不能假装是模型答的。"""
    if reason == "no_endpoint":
        return "（当前为规则模式：未配置模型端点，结果是按固定规则查出来的）"
    if reason == "timeout":
        return "（模型超时，本次已降级为规则模式）"
    if reason and reason.startswith("http_"):
        return f"（模型返回 {reason.removeprefix('http_')}，本次已降级为规则模式）"
    if reason:
        return "（模型不可用，本次已降级为规则模式）"
    return ""
