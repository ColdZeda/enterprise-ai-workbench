# -*- coding: utf-8 -*-
"""知识库探针：**灌库 → 召回 → 精排 → 看分数分布**，不写数据库。

它回答三个问题，这三个问题定不下来，表结构和阈值都是瞎猜：

1. 向量召回能不能把正确的那一块捞进 Top-20？（`recall@1/5/20`）
2. 精排把正确答案排到第几？分数分布能不能分开"可答 / 不可答"？
3. 拒答阈值大概该定在哪儿？

用法（在 `repo/backend` 下）：

    $env:PYTHONPATH='.'
    uv run python scripts/probe_kb_retrieval.py

语料 = `seed/kb/*.md`（自造的制度/流程/手册）+ `docs/*.md`（本仓库真实工程文档）。
**不灌** `AGENTS.md` / `STATUS.md`（含演示口令）。
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.kb.chunking import chunk_markdown, document_title
from app.kb.embedding import get_embedder
from app.kb.rerank import get_reranker

REPO = Path(__file__).resolve().parents[2]
SEED_DIR = REPO / "seed" / "kb"
DOCS_DIR = REPO / "docs"

# 每道题给出"答案落在哪个文件的哪一块"——用关键词定位，避免硬编码 ordinal
@dataclass(frozen=True, slots=True)
class Question:
    text: str
    answerable: bool
    file: str = ""
    keyword: str = ""


QUESTIONS: tuple[Question, ...] = (
    # ---- 可答：答案在语料里，且我们精确知道在哪一块 ----
    Question("谁能审批采购申请？", True, "01-purchase-policy", "单级审批"),
    Question("一张采购申请可以分几次收货？", True, "01-purchase-policy", "整单验收"),
    Question("撤销收货需要满足哪些条件？", True, "01-purchase-policy", "三个条件"),
    Question("库存已经被领用了还能撤销收货吗？", True, "01-purchase-policy", "不足以冲销"),
    Question("应付账款的到期日怎么算？", True, "02-inventory-finance", "收货业务日"),
    Question("付款可以分多次付吗？", True, "02-inventory-finance", "分多次支付"),
    Question("同一个付款请求重复提交会不会重复扣款？", True, "02-inventory-finance", "幂等"),
    Question("采购单号第二天会从 0001 重新开始吗？", True, "03-purchase-flow", "不按日重置"),
    Question("被驳回的申请还能改吗？", True, "04-reversal-flow", "退回草稿"),
    Question("已经付过款的单据能撤销收货吗？", True, "04-reversal-flow", "贷记"),
    Question("物料编码是怎么编的？", True, "05-masterdata", "两位分类码"),
    Question("供应商默认账期是多少天？", True, "05-masterdata", "30 天"),
    Question("AI 能直接帮我审批吗？", True, "06-ai-workbench-manual", "不能审批"),
    Question("没有配置大模型的时候助手还能用吗？", True, "06-ai-workbench-manual", "规则引擎"),
    Question("AI 调用会不会把提示词原文记下来？", True, "06-ai-workbench-manual", "不记录提示词"),
    # ---- 不可答：语料里没有，应当拒答 ----
    Question("采购申请的增值税税率是多少？", False),
    Question("员工年假有几天？", False),
    Question("我们公司有几个仓库？", False),
    Question("竞争对手的采购流程是什么样的？", False),
    Question("今天天气怎么样？", False),
)


@dataclass(frozen=True, slots=True)
class Doc:
    source: str
    title: str
    section_path: str
    text: str


def load_corpus() -> list[Doc]:
    docs: list[Doc] = []
    files: list[Path] = sorted(SEED_DIR.glob("*.md"))
    files += [DOCS_DIR / "plan.md", DOCS_DIR / "plan-changes.md", DOCS_DIR / "candidates.md"]
    files += sorted((DOCS_DIR / "phases").glob("*.md"))

    for path in files:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        title = document_title(text, path.stem)
        for chunk in chunk_markdown(text):
            docs.append(
                Doc(
                    source=path.name,
                    title=title,
                    section_path=chunk.section_path,
                    text=chunk.text,
                )
            )
    return docs


def cosine_top_k(matrix: np.ndarray, query: np.ndarray, k: int) -> list[tuple[int, float]]:
    scores = matrix @ query  # 两边都已归一化，内积即余弦
    order = np.argsort(-scores)[:k]
    return [(int(i), float(scores[i])) for i in order]


def locate(question: Question, docs: list[Doc]) -> int | None:
    """按 (文件, 关键词) 找"标准答案块"的下标。找不到就返回 None，测试会显示出来。"""
    for index, doc in enumerate(docs):
        if question.file in doc.source and question.keyword in doc.text:
            return index
    return None


async def main() -> None:
    settings = get_settings()
    embedder = get_embedder(settings)
    reranker = get_reranker(settings)
    assert embedder is not None and reranker is not None

    docs = load_corpus()
    print(f"[语料] {len(docs)} 块，来自 {len({d.source for d in docs})} 个文件")

    matrix = np.array(await embedder.embed([d.text for d in docs]), dtype=np.float32)
    print(f"[向量] {matrix.shape[0]} x {matrix.shape[1]}")

    top_recall = 20
    rows: list[dict[str, object]] = []
    hits = {1: 0, 5: 0, 20: 0}
    answerable = [q for q in QUESTIONS if q.answerable]
    unanswerable = [q for q in QUESTIONS if not q.answerable]

    for question in answerable:
        query = np.array((await embedder.embed([question.text]))[0], dtype=np.float32)
        candidates = cosine_top_k(matrix, query, top_recall)
        expected = locate(question, docs)
        rank = None
        if expected is not None:
            for position, (index, _) in enumerate(candidates, start=1):
                if index == expected:
                    rank = position
                    break
            for k in hits:
                if rank is not None and rank <= k:
                    hits[k] += 1

        scores = await reranker.score(question.text, [docs[i].text for i, _ in candidates])
        ranked = sorted(zip(candidates, scores, strict=True), key=lambda pair: -pair[1])
        rerank_rank = None
        if expected is not None:
            for position, ((index, _), _) in enumerate(ranked, start=1):
                if index == expected:
                    rerank_rank = position
                    break

        # 标准答案块在候选里的位置（向量召回的原始顺序），用来取它的精排分
        candidate_position = next(
            (pos for pos, (index, _) in enumerate(candidates) if index == expected), None
        )
        expected_score = (
            round(scores[candidate_position], 3) if candidate_position is not None else None
        )

        rows.append(
            {
                "q": question.text,
                "vector_rank": rank,
                "rerank_rank": rerank_rank,
                "top1_section": docs[ranked[0][0][0]].section_path[:46],
                "top1_score": round(ranked[0][1], 3),
                "expected_score": expected_score,
            }
        )

    # 不可答：全库最高分是多少？这就是拒答阈值的上界
    reject_scores: list[float] = []
    for question in unanswerable:
        query = np.array((await embedder.embed([question.text]))[0], dtype=np.float32)
        candidates = cosine_top_k(matrix, query, top_recall)
        scores = await reranker.score(question.text, [docs[i].text for i, _ in candidates])
        reject_scores.append(round(max(scores), 3))

    answer_max = [float(row["top1_score"]) for row in rows if row["top1_score"] is not None]
    summary = {
        "语料块数": len(docs),
        "可答题数": len(answerable),
        "不可答题数": len(unanswerable),
        "recall@1": f"{hits[1]}/{len(answerable)}",
        "recall@5": f"{hits[5]}/{len(answerable)}",
        f"recall@{top_recall}": f"{hits[20]}/{len(answerable)}",
        "可答题精排 top1 分数区间": [min(answer_max), max(answer_max)] if answer_max else None,
        "不可答题精排最高分": reject_scores,
        "不可答题最高分上界": max(reject_scores) if reject_scores else None,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("\n逐题：")
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
