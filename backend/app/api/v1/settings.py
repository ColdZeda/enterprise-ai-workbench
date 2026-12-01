"""设置页接口：参数配置（可改）+ 模型与环境（只读）+ 操作日志（只读）+ 横幅。

**两个菜单码分开**：`system:config` 管"能看到参数配置并改"，`system:log` 管操作日志。
合成一个码的后果是二选一的坏事——要么谁都看不到日志，要么"能改配置"顺手把全公司
的操作记录也放开了。

`/banner` 故意不要菜单码：工作台人人能进，横幅只是一句文案，卡权限只会让文案空着。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.db import get_session
from app.core.deps import PrincipalDep, require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.kb import providers
from app.kb.embedding import clear_embedder_cache, fingerprint_for
from app.kb.rerank import clear_reranker_cache
from app.models.system import GROUP_KB, VALUE_BOOL, VALUE_STR
from app.schemas.common import PageResult
from app.schemas.settings import (
    AiGroupIn,
    AiGroupOut,
    AiProbeIn,
    AiSecretsIn,
    AiSecretsOut,
    ConfigBatchIn,
    ConfigOut,
    KbProvidersIn,
    OperLogOut,
    ProviderSlotOut,
    RuntimeOut,
)
from app.services import ai_config
from app.services import kb as kb_service
from app.services import settings as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
ConfigAccess = Annotated[Principal, Depends(require_menu(Menu.SYSTEM_CONFIG))]
LogAccess = Annotated[Principal, Depends(require_menu(Menu.SYSTEM_LOG))]

_SOURCE_LABELS = {
    providers.SOURCE_PAGE: "页面设置",
    providers.SOURCE_ENV: "环境变量",
    providers.SOURCE_FALLBACK: "自动降级",
}

_PROVIDER_REMARK = {
    "embed": "空 = 不覆盖，用 .env 的 EAW_EMBED_PROVIDER；填 local / remote / off 则覆盖 .env。",
    "rerank": (
        "空 = 不覆盖，用 .env 的 EAW_RERANK_PROVIDER；"
        "精排 off 时问答不出结论（拿不到可信分数就拒答）。"
    ),
}
_FALLBACK_REMARK = (
    "开：选了 local 但这台机器没装本地依赖时，自动退到 remote；"
    "关：直接退到 off（关键词检索）。两种情况都会在页面上写明原因。"
)


def _slot_out(slot: providers.Slot) -> ProviderSlotOut:
    return ProviderSlotOut(
        choice=slot.choice,
        page_value=slot.page_value,
        effective=slot.effective,
        source=slot.source,
        available=slot.available,
        ready_reason=slot.ready_reason,
        model=slot.model,
        degraded=slot.degraded,
    )


async def _runtime_payload(session: AsyncSession, conf: Any) -> dict[str, Any]:
    """`GET /runtime` 与 `PUT /kb-providers` 共用：解析一次，回一份完整状态。"""
    eff = await providers.resolve(session, conf)
    expected = (
        None
        if eff.embed.effective == providers.KIND_OFF
        else fingerprint_for(eff.embed.effective, eff.embed.model)
    )
    stats = await kb_service.vector_stats(session, expected)
    # 模型名要用**生效值**（`eff.settings` 已经把页面上的模型接入盖进来），
    # 否则页面会显示 .env 的模型名、实际跑的是另一个。
    # 注意 `embed_model` / `rerank_model` 这两个旧字段给的是**当前档位实际会用**的模型名：
    # 云端档在 `_REMOTE_MODEL` 里，直接读 `live.embed_model` 会显示成本地那个（D-037）。
    live = eff.settings
    return RuntimeOut(
        app_name=live.app_name,
        app_env=live.app_env,
        # 旧字段给的是**生效值**，否则前端两处会各说各的
        embed_provider=eff.embed.effective,
        embed_model=eff.embed.model,
        embed_dim=live.embed_dim,
        rerank_provider=eff.rerank.effective,
        rerank_model=eff.rerank.model,
        llm_model=live.llm_model,
        llm_temperature=live.llm_temperature,
        embed=_slot_out(eff.embed),
        rerank=_slot_out(eff.rerank),
        fallback=eff.fallback,
        vector=stats,
    ).model_dump()


@router.get("/configs", response_model=ApiEnvelope, summary="参数配置列表")
async def list_configs(
    principal: ConfigAccess,
    session: SessionDep,
    group_code: Annotated[str | None, Query(max_length=16)] = None,
) -> ApiEnvelope:
    rows = await service.list_configs(session, group_code=group_code)
    return ok([ConfigOut.model_validate(row).model_dump() for row in rows])


@router.put("/configs", response_model=ApiEnvelope, summary="批量改参数配置")
async def update_configs(
    request: Request,
    principal: ConfigAccess,
    session: SessionDep,
    payload: ConfigBatchIn,
) -> ApiEnvelope:
    changes = await service.update_configs(
        session, items=payload.items, updated_by=principal.user_id
    )
    await session.commit()
    audit.set_detail(
        request,
        "；".join(changes) if changes else "提交了配置但没有任何值变化",
        module="settings",
        action="update_config",
        target_type="sys_config",
    )
    return ok({"changed": len(changes), "changes": changes})


@router.get("/runtime", response_model=ApiEnvelope, summary="模型与检索环境（含当前生效档位）")
async def runtime(principal: ConfigAccess, session: SessionDep) -> ApiEnvelope:
    conf = get_settings()
    return ok(await _runtime_payload(session, conf))


@router.put("/kb-providers", response_model=ApiEnvelope, summary="切检索档位（向量 / 精排）")
async def update_kb_providers(
    request: Request,
    principal: ConfigAccess,
    session: SessionDep,
    payload: KbProvidersIn,
) -> ApiEnvelope:
    """页面设置覆盖 `.env`。**只有超管能改**：这一档决定全公司问答走哪个模型。

    三件事一件都不能少（`plan-changes.md` D-027）：

    1. 写 `sys_config`（空字符串 = 不覆盖，回到只信 `.env`）；
    2. **清三处缓存**：`sys_config` 的 60 秒缓存、provider 的 `lru_cache`、能力检测缓存——
       少清一处就变成"页面切了、要重启才生效"；
    3. 审计只记档位变化，不记密钥（密钥根本不在这张表里）。
    """
    principal.require_super()
    conf = get_settings()

    # 先算"改之前"的生效值，好写出一句人能读的审计
    before = await providers.resolve(session, conf)

    changes: list[str] = []
    for key, value, name, remark in (
        (
            providers.CONFIG_EMBED_PROVIDER,
            payload.embed_provider,
            "向量档位",
            _PROVIDER_REMARK["embed"],
        ),
        (
            providers.CONFIG_RERANK_PROVIDER,
            payload.rerank_provider,
            "精排档位",
            _PROVIDER_REMARK["rerank"],
        ),
        (
            providers.CONFIG_FALLBACK,
            "true" if payload.fallback else "false",
            "本地不可用时自动退云端",
            _FALLBACK_REMARK,
        ),
    ):
        value_type = VALUE_BOOL if key == providers.CONFIG_FALLBACK else VALUE_STR
        changed = await service.upsert_config(
            session,
            key=key,
            value=value,
            value_type=value_type,
            name=name,
            group_code=GROUP_KB,
            remark=remark,
            updated_by=principal.user_id,
        )
        if changed:
            changes.append(f"{name}（{key}）")

    await session.commit()

    service.clear_cache()
    clear_embedder_cache()
    clear_reranker_cache()
    providers.clear_capability_cache()

    after = await providers.resolve(session, conf)
    summary = "；".join(
        f"{label} {getattr(before, attr).effective} → {getattr(after, attr).effective}"
        f"（{_SOURCE_LABELS.get(getattr(after, attr).source, getattr(after, attr).source)}）"
        for label, attr in (("向量", "embed"), ("精排", "rerank"))
        if getattr(before, attr).effective != getattr(after, attr).effective
    )
    audit.set_detail(
        request,
        summary or f"提交了档位但没有变化（{'、'.join(changes) or '值相同'}）",
        module="settings",
        action="update_kb_provider",
        target_type="sys_config",
    )
    return ok(await _runtime_payload(session, conf))


async def _ai_payload(session: AsyncSession) -> dict[str, Any]:
    """三组的**生效视图**：页面值 + `.env` 兜底（D-039）。

    只回页面值的话，`.env` 配好、页面没存过时会显示"未就绪"，而同屏档位卡写着"云端生效"——
    管理员照着这张表重填一遍，就把页面值写进库、从此压住 `.env`。
    """
    views = await ai_config.read_views(session)
    return AiSecretsOut(
        groups=[
            AiGroupOut(
                kind=kind,
                label=ai_config.KIND_LABELS.get(kind, kind),
                base_url=view.page.base_url,
                model=view.page.model,
                api_key_set=view.page.api_key_set,
                api_key_masked=view.page.api_key_masked,
                undecryptable=view.page.undecryptable,
                ready=view.ready,
                env_base_url=view.env_base_url,
                env_model=view.env_model,
                env_key_set=view.env_key_set,
                key_from=view.key_from,
                source=view.source,
            )
            for kind, view in views.items()
        ],
        embed_dim=get_settings().embed_dim,
    ).model_dump()


@router.get("/ai-secrets", response_model=ApiEnvelope, summary="模型接入（密钥只回显尾 4 位）")
async def get_ai_secrets(principal: ConfigAccess, session: SessionDep) -> ApiEnvelope:
    return ok(await _ai_payload(session))


@router.put("/ai-secrets", response_model=ApiEnvelope, summary="保存模型接入（加密存库）")
async def save_ai_secrets(
    request: Request,
    principal: ConfigAccess,
    session: SessionDep,
    payload: AiSecretsIn,
) -> ApiEnvelope:
    """三组各一份 `base_url` / `api_key` / `model`。**空字符串 = 不动这一项。**

    四条纪律（`plan-changes.md` D-029）：密钥加密存库、接口不回传明文、审计不记值、
    改完清 provider 缓存（否则进程里还是旧密钥建出来的实例）。
    """
    principal.require_super()
    changes: list[str] = []
    for kind in ai_config.KINDS:
        item: AiGroupIn = getattr(payload, kind)
        if not (item.base_url or item.api_key or item.model):
            continue
        changes += await ai_config.save_group(
            session,
            kind=kind,
            base_url=item.base_url,
            api_key=item.api_key,
            model=item.model,
            updated_by=principal.user_id,
        )

    await session.commit()
    service.clear_cache()
    clear_embedder_cache()
    clear_reranker_cache()
    providers.clear_capability_cache()

    audit.set_detail(
        request,
        "；".join(changes) or "提交了模型接入但没有变化（空值 = 保持原值）",
        module="settings",
        action="update_ai_secret",
        target_type="sys_config",
    )
    return ok(await _ai_payload(session))


@router.post("/ai-secrets/probe", response_model=ApiEnvelope, summary="测试模型端点连通性")
async def probe_ai_secret(
    request: Request,
    principal: ConfigAccess,
    session: SessionDep,
    payload: AiProbeIn,
) -> ApiEnvelope:
    """发一次最小请求验证 `base_url` + `key` + `model` 能不能通。

    三条限制在 `core/net_guard.py` 与 `ai_config.test_connection` 里：只 http(s)、
    5 秒超时且不跟随重定向、拒绝 `169.254.0.0/16`。**故意放行 localhost 与内网**
    （dev 要连本机 ollama / 内网 vLLM），dev 与 prod 同一套规则。
    """
    principal.require_super()
    # 兜底值取**生效**配置（页面 + `.env` + 精排 key 继承），否则 `.env` 配好时点测试
    # 会得到"还没填端点"，与同屏的"云端生效"自相矛盾（D-039）
    stored = await ai_config.read_effective_group(session, payload.kind)
    merged = ai_config.GroupConfig(
        base_url=(payload.base_url or "").strip() or stored.base_url,
        api_key=(payload.api_key or "").strip() or stored.api_key,
        model=(payload.model or "").strip() or stored.model,
        api_key_set=stored.api_key_set,
        api_key_masked=stored.api_key_masked,
        undecryptable=stored.undecryptable,
    )
    result = await ai_config.test_connection(payload.kind, merged)
    label = ai_config.KIND_LABELS.get(payload.kind, payload.kind)
    audit.set_detail(
        request,
        f"{label}连通性测试：{'通过' if result['ok'] else '失败'}（{result['message']}）",
        module="settings",
        action="probe_ai_secret",
        target_type="sys_config",
    )
    return ok(result)


@router.get("/banner", response_model=ApiEnvelope, summary="工作台横幅文案（无菜单码）")
async def banner(principal: PrincipalDep, session: SessionDep) -> ApiEnvelope:
    text = await service.get_str(session, "demo.banner", default="")
    return ok({"text": text, "enabled": bool(text)})


@router.get("/oper-logs", response_model=ApiEnvelope, summary="操作日志")
async def list_oper_logs(
    principal: LogAccess,
    session: SessionDep,
    module: Annotated[str | None, Query(max_length=32)] = None,
    action: Annotated[str | None, Query(max_length=32)] = None,
    user_id: Annotated[int | None, Query(ge=1)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_oper_logs(
        session,
        module=module,
        action=action,
        user_id=user_id,
        page=page,
        page_size=page_size,
    )
    page_result = PageResult[OperLogOut](
        items=[OperLogOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())
