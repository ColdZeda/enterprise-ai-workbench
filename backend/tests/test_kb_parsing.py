"""解析器的单元测试：编码回退、docx 标题保留、PDF 页码、不支持的类型。"""

from __future__ import annotations

from io import BytesIO

import pytest
from app.kb.chunking import build_chunks
from app.kb.parsing import Block, ParseError, parse_document, suffix_of


def test_markdown_is_returned_as_is() -> None:
    data = "# 采购管理办法\n\n第八条 单级审批。\n".encode()
    blocks = parse_document("a.md", data)
    assert len(blocks) == 1
    assert blocks[0].text.startswith("# 采购管理办法")
    assert blocks[0].page is None


def test_gbk_text_file_is_decoded() -> None:
    # 中文 Windows 上导出的 txt 常见 GBK，不能直接当 UTF-8 读
    blocks = parse_document("b.txt", "第八条 单级审批。".encode("gbk"))
    assert "单级审批" in blocks[0].text


def test_docx_heading_style_becomes_markdown_heading() -> None:
    """这是和参照项目关键的一处差别：Word 的标题层级必须保住，否则引用展不开。"""
    from docx import Document

    document = Document()
    document.add_heading("采购管理办法", level=1)
    document.add_paragraph("第八条 公司采购实行单级审批。")
    document.add_heading("第三章 审批权限", level=2)
    document.add_paragraph("第九条 驳回必须填写意见。")
    buffer = BytesIO()
    document.save(buffer)

    blocks = parse_document("c.docx", buffer.getvalue())
    text = blocks[0].text
    assert "# 采购管理办法" in text
    assert "## 第三章 审批权限" in text

    # 转成 markdown 之后，切片器能直接按标题切开
    chunks = build_chunks(blocks)
    assert [chunk.section_path for chunk in chunks] == [
        "采购管理办法",
        "采购管理办法 > 第三章 审批权限",
    ]


def test_pdf_blocks_carry_page_numbers() -> None:
    blocks = [
        Block(text="第一页的内容足够长，可以被切出来。", page=1),
        Block(text="第二页的内容也写够长度，不然会被当成碎片丢掉。", page=2),
    ]
    chunks = build_chunks(blocks)
    assert chunks[0].section_path == "第 1 页"
    assert chunks[1].section_path == "第 2 页"


def test_unsupported_suffix_is_rejected() -> None:
    with pytest.raises(ParseError, match="不支持的文件类型"):
        parse_document("x.exe", b"whatever")


def test_empty_file_is_rejected() -> None:
    with pytest.raises(ParseError, match="文件是空的"):
        parse_document("empty.md", b"")


def test_whitespace_only_text_is_rejected() -> None:
    with pytest.raises(ParseError, match="没有文字"):
        parse_document("blank.txt", b"   \n\n  ")


def test_corrupt_docx_reports_parse_error() -> None:
    # 4D 之后先验 magic bytes：不是 ZIP 就不进 python-docx，提示更具体
    with pytest.raises(ParseError, match="不是 docx"):
        parse_document("bad.docx", b"not really a zip")


def test_corrupt_pdf_reports_parse_error() -> None:
    with pytest.raises(ParseError, match="不是 PDF"):
        parse_document("bad.pdf", b"not really a pdf")


def test_suffix_of() -> None:
    assert suffix_of("A.MD") == ".md"
    assert suffix_of("noext") == ""
