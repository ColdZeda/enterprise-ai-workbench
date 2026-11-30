"""切片器的单元测试：标题边界、代码块保护、段落优先、超长兜底。"""

from __future__ import annotations

import pytest
from app.kb.chunking import chunk_markdown, document_title


def test_heading_becomes_section_boundary() -> None:
    text = """# 采购管理办法

## 第一章 总则

第一条 为规范公司采购行为，制定本办法。

第二条 本办法适用于全部采购业务。

## 第二章 审批

第八条 公司采购实行单级审批，由申请部门负责人审批。
"""
    chunks = chunk_markdown(text, max_chars=500)

    assert [c.section_path for c in chunks] == [
        "采购管理办法 > 第一章 总则",
        "采购管理办法 > 第二章 审批",
    ]
    assert "第一条" in chunks[0].text and "第二条" in chunks[0].text
    assert chunks[1].text.startswith("第八条")
    assert [c.ordinal for c in chunks] == [0, 1]


def test_nested_headings_build_full_path() -> None:
    text = """## 第三章 审批权限

### 第九条 审批意见

驳回必须填写意见，意见永久保存。
"""
    chunks = chunk_markdown(text)
    assert chunks[0].section_path == "第三章 审批权限 > 第九条 审批意见"


def test_code_fence_is_never_split_or_treated_as_heading() -> None:
    text = """## 实现

下面这段 SQL 不能断开：

```sql
SELECT id
# 这一行是注释，不是标题
FROM md_item
WHERE stock_num < safety_stock;
```

结束。
"""
    chunks = chunk_markdown(text, max_chars=500)
    assert len(chunks) == 1
    assert "# 这一行是注释，不是标题" in chunks[0].text
    assert chunks[0].section_path == "实现"


def test_long_paragraph_splits_on_sentences_with_overlap() -> None:
    sentence = "这是一句用来测试切片长度的话，大约二十来个字。"
    text = "## 长条款\n\n" + sentence * 40
    chunks = chunk_markdown(text, max_chars=200, overlap=30)

    assert len(chunks) > 1
    assert all(c.length <= 200 + 30 for c in chunks), "每块不应明显超过上限"
    # 相邻块之间应当有重叠内容
    assert chunks[0].text[-20:] in chunks[1].text


def test_paragraphs_are_packed_but_not_merged_over_limit() -> None:
    paragraph = "第X条 " + "甲" * 120
    text = "## 装块\n\n" + "\n\n".join([paragraph] * 5)
    chunks = chunk_markdown(text, max_chars=300)

    assert len(chunks) >= 2
    assert all(c.length <= 300 for c in chunks)
    for chunk in chunks:
        # 每个段落都是完整的，不会从中间劈开
        assert chunk.text.count("第X条") == chunk.text.count("第X条 ")


def test_standalone_short_fragment_is_dropped() -> None:
    # 单独成块的碎片没有检索价值，丢掉
    assert chunk_markdown("## 标题\n\n太短\n") == []


def test_short_line_inside_a_block_is_kept() -> None:
    # 但它如果跟着正常段落一起被装进同一块，就留着——那是原文的一部分
    text = "## 标题\n\n太短\n\n这是一段足够长的正文内容，应当被保留下来。\n"
    chunks = chunk_markdown(text)
    assert len(chunks) == 1
    assert "太短" in chunks[0].text


def test_plain_text_without_headings_falls_back_to_length_split() -> None:
    text = "无标题的纯文本。" * 100
    chunks = chunk_markdown(text, max_chars=200, overlap=20)
    assert len(chunks) > 1
    assert all(c.section_path == "" for c in chunks)


def test_empty_input_returns_nothing() -> None:
    assert chunk_markdown("") == []
    assert chunk_markdown("   \n\n  ") == []


def test_invalid_arguments() -> None:
    with pytest.raises(ValueError, match="max_chars"):
        chunk_markdown("正文", max_chars=0)
    with pytest.raises(ValueError, match="overlap"):
        chunk_markdown("正文", max_chars=100, overlap=100)


def test_document_title_prefers_h1() -> None:
    assert document_title("# 采购管理办法\n\n## 第一章") == "采购管理办法"
    assert document_title("## 只有二级标题\n\n正文") == "只有二级标题"
    assert document_title("没有标题的正文", fallback="a.md") == "a.md"
