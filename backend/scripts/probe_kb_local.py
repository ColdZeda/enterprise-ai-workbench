# -*- coding: utf-8 -*-
"""dev 本机实测：本地 provider（向量 + 精排）的真实延迟、显存/内存、**分数形态**。

用法（在 `repo/backend` 下）：

    uv run python scripts/probe_kb_local.py

为什么要有这个脚本：
2C2G 服务器上"能不能跑"已经量过了（见 docs/candidates.md），dev 上还没量过。
而且**精排分数的形态（logit 还是 sigmoid 后的概率）直接决定拒答阈值怎么标**，
这个必须打出来看，不能猜。
"""

from __future__ import annotations

import asyncio
import json
import time

import torch

from app.core.config import get_settings
from app.kb.embedding import get_embedder
from app.kb.rerank import get_reranker

QUERY = "采购金额超过五万元需要谁审批？"
CHUNK = (
    "第八条 公司采购实行单级审批：所有采购申请均由申请部门负责人审批，"
    "不设金额分级、不设多级会签。第九条 审批只有两个结果：通过或驳回。"
    "驳回必须填写意见，意见会随审批记录永久保存。第十条 审批人不得审批自己提交的申请。"
)


def vram_mb() -> float | None:
    if not torch.cuda.is_available():
        return None
    return round(torch.cuda.max_memory_allocated() / 1024 / 1024, 1)


def pct(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    mid = ordered[len(ordered) // 2]
    return {
        "p50_ms": round(mid, 1),
        "p95_ms": round(ordered[min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))], 1),
        "min_ms": round(ordered[0], 1),
    }


async def timed(coro_factory, rounds: int = 5) -> dict[str, float]:
    for _ in range(2):  # 暖机，别把首次分配算进延迟
        await coro_factory()
    samples = []
    for _ in range(rounds):
        started = time.perf_counter()
        await coro_factory()
        samples.append((time.perf_counter() - started) * 1000)
    return pct(samples)


async def main() -> None:
    settings = get_settings()
    report: dict[str, object] = {
        "embed_model": settings.embed_model,
        "embed_device": settings.embed_device,
        "rerank_model": settings.rerank_model,
        "rerank_device": settings.rerank_device,
        "cuda_available": torch.cuda.is_available(),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    }

    embedder = get_embedder(settings)
    reranker = get_reranker(settings)
    assert embedder is not None and reranker is not None, "本脚本要求 EAW_*_PROVIDER=local"

    started = time.perf_counter()
    vectors = await embedder.embed([QUERY])
    report["embed_load_s"] = round(time.perf_counter() - started, 1)
    report["embed_dim_actual"] = len(vectors[0])
    report["embed_dim_config"] = embedder.dim
    report["vram_after_embed_mb"] = vram_mb()

    report["embed_1x_query"] = await timed(lambda: embedder.embed([QUERY]))
    report["embed_1x_chunk"] = await timed(lambda: embedder.embed([CHUNK]))
    report["embed_8x_chunk"] = await timed(lambda: embedder.embed([CHUNK] * 8), rounds=3)

    started = time.perf_counter()
    scores = await reranker.score(QUERY, [CHUNK])
    report["rerank_load_s"] = round(time.perf_counter() - started, 1)
    report["vram_both_models_mb"] = vram_mb()

    report["rerank_5_pairs"] = await timed(lambda: reranker.score(QUERY, [CHUNK] * 5))
    report["rerank_10_pairs"] = await timed(lambda: reranker.score(QUERY, [CHUNK] * 10))

    # ---- 分数形态：这是标阈值的前提 ----
    related = await reranker.score(QUERY, [CHUNK])
    unrelated = await reranker.score(QUERY, ["公司食堂每周三供应红烧肉，午餐时间十一点半到一点。"])
    report["score_related"] = [round(s, 4) for s in related]
    report["score_unrelated"] = [round(s, 4) for s in unrelated]
    report["score_note"] = (
        "若两组都落在 0–1，说明模型自带 sigmoid；"
        "若出现负数或大于 1，说明是 logit，阈值要按 logit 标。"
    )

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
