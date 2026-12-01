"""知识库上传护栏（4D）。

扩展名是用户写的，**不能当事实**。这组用例守两件事：

1. 文件内容与扩展名不符 → 拒，不把字节喂给它没预期的解析器；
2. 两类"解析会吃内存"的格式加闸门：docx 本质是 ZIP（压缩炸弹）、pdf 逐页抽文本（页数）。

都不连库：直接调 `parse_document()`。
"""

from __future__ import annotations

import zipfile
from io import BytesIO

import pytest
from app.kb.parsing import ParseError, parse_document


def _docx_bytes(text: str = "正文一段") -> bytes:
    from docx import Document

    document = Document()
    document.add_paragraph(text)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf_bytes(pages: int = 1) -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_real_docx_still_parses() -> None:
    """加了护栏不能把正常文件挡在门外。"""
    blocks = parse_document("制度.docx", _docx_bytes("撤销收货要满足三个条件"))
    assert "撤销收货" in blocks[0].text


def test_pdf_renamed_as_docx_is_rejected() -> None:
    with pytest.raises(ParseError, match="不是 docx"):
        parse_document("伪装.docx", _pdf_bytes())


def test_zip_renamed_as_pdf_is_rejected() -> None:
    with pytest.raises(ParseError, match="不是 PDF"):
        parse_document("伪装.pdf", _docx_bytes())


def test_binary_renamed_as_text_is_rejected() -> None:
    with pytest.raises(ParseError, match="不是纯文本"):
        parse_document("伪装.txt", b"\x00\x01\x02\x03" * 64)


def test_zip_without_word_part_is_rejected() -> None:
    """xlsx / 普通 zip 改成 .docx 后缀：ZIP 头对得上，但没有 word/document.xml。"""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("hello.txt", "我不是 Word 文档")
    with pytest.raises(ParseError, match="不是 Word 文档"):
        parse_document("表格.docx", buffer.getvalue())


def test_docx_zip_bomb_is_rejected() -> None:
    """10 MB 的零字节压成几十 KB：压缩比远超 100 倍。"""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"\x00" * (10 * 1024 * 1024))
    payload = buffer.getvalue()
    assert len(payload) < 1024 * 1024, "样本应当是：小文件解压出大内容"
    with pytest.raises(ParseError, match="压缩炸弹"):
        parse_document("炸弹.docx", payload)


def test_too_many_pdf_pages_is_rejected() -> None:
    with pytest.raises(ParseError, match="页上限"):
        parse_document("厚书.pdf", _pdf_bytes(301))
