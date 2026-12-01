"""文档解析：md / txt / docx / pdf → 带定位信息的文本块。

docx 把 Word 的 Heading 样式转成 markdown 的 `#`，复用同一个切片器（抽纯文本会丢掉标题层级）。
pdf 逐页抽、每页一块，引用记"第 N 页"；扫描件直接报错，不做 OCR。
解析失败抛 `ParseError`，由调用方记进 `vector_status`，不静默吞掉。
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from io import BytesIO
from typing import Final

from app.kb.errors import KBError

SUPPORTED_SUFFIXES: tuple[str, ...] = (".md", ".markdown", ".txt", ".docx", ".pdf")

# Word 里中文模板的标题样式名是"标题 1"，英文是 "Heading 1"，两套都要认
_HEADING_PREFIXES: tuple[str, ...] = ("heading", "标题")

# ---- 上传护栏（4D）----
# 扩展名是用户写的，**不能当事实**：把 zip 改名成 .pdf 传上来，解析器会去解一个它不认识的格式。
# 这里按 magic bytes 认一遍真实类型，再对两类"解析会吃内存"的格式加体积闸门。
MAGIC_PDF: Final = b"%PDF-"
MAGIC_ZIP: Final = b"PK\x03\x04"
# 解压后总量上限：正常的 Word 文档（含图片）远小于这个数
MAX_DOCX_UNCOMPRESSED: Final = 64 * 1024 * 1024
MAX_DOCX_MEMBERS: Final = 2048
# 压缩比：纯文本 docx 通常 10~30 倍，100 倍以上基本是炸弹
MAX_COMPRESSION_RATIO: Final = 100
# 逐页抽文本是 O(页数)，300 页足够覆盖制度/手册类文档
MAX_PDF_PAGES: Final = 300


class ParseError(KBError):
    """文档解析失败：格式不支持、文件损坏、PDF 没有文本层。"""


@dataclass(frozen=True, slots=True)
class Block:
    """解析出来的一段文本。`page` 只有 PDF 才有值。"""

    text: str
    page: int | None = None


def suffix_of(filename: str) -> str:
    index = filename.rfind(".")
    return filename[index:].lower() if index >= 0 else ""


def detect_content_kind(data: bytes) -> str:
    """按文件头判断"实际是什么"。返回值：`pdf` / `zip` / `text` / `binary`。"""
    if data.startswith(MAGIC_PDF):
        return "pdf"
    if data.startswith(MAGIC_ZIP):
        return "zip"
    # 纯文本里不该出现 NUL；有就是二进制（图片、可执行、加密包…）
    if b"\x00" not in data[:4096]:
        return "text"
    return "binary"


def _assert_real_kind(suffix: str, data: bytes) -> None:
    """扩展名与真实内容对不上就拒——不给解析器喂它没预期的字节。"""
    kind = detect_content_kind(data)
    if suffix == ".pdf" and kind != "pdf":
        raise ParseError("文件内容不是 PDF（扩展名写的是 .pdf），请确认文件没改过后缀名")
    if suffix == ".docx" and kind != "zip":
        raise ParseError("文件内容不是 docx（不是 ZIP 包）")
    if suffix in (".md", ".markdown", ".txt") and kind != "text":
        raise ParseError(f"文件内容不是纯文本（识别为 {kind}）")


def _guard_docx(data: bytes) -> None:
    """docx 本质是 ZIP：先看条目数、解压总量与压缩比，再交给 python-docx。"""
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ParseError("docx 不是有效的 ZIP 包（文件可能损坏）") from exc

    infos = archive.infolist()
    if len(infos) > MAX_DOCX_MEMBERS:
        raise ParseError(f"docx 里有 {len(infos)} 个条目，超过 {MAX_DOCX_MEMBERS} 个上限")
    total = sum(info.file_size for info in infos)
    if total > MAX_DOCX_UNCOMPRESSED:
        raise ParseError(
            f"docx 解压后约 {total // (1024 * 1024)} MB，"
            f"超过 {MAX_DOCX_UNCOMPRESSED // (1024 * 1024)} MB 上限"
        )
    if len(data) and total / len(data) > MAX_COMPRESSION_RATIO:
        raise ParseError("docx 压缩比异常（解压后远大于文件本身），疑似压缩炸弹")
    if "word/document.xml" not in archive.namelist():
        raise ParseError(
            "这不是 Word 文档（缺少 word/document.xml）；.xlsx / .zip 请改扩展名后再传"
        )


def _decode(data: bytes) -> str:
    """文本文件解码：UTF-8 优先，失败退 GBK（中文 Windows 上很常见）。"""
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    # 全失败也给出内容，不让一份乱码文件把整批上传卡住
    return data.decode("utf-8", errors="replace")


def _heading_level(style_name: str | None) -> int | None:
    """把 Word 的样式名翻译成 markdown 的 `#` 层级。"""
    if not style_name:
        return None
    lowered = style_name.strip().lower()
    if not lowered.startswith(_HEADING_PREFIXES):
        return None
    digits = "".join(ch for ch in lowered if ch.isdigit())
    if not digits:
        return None
    return min(max(int(digits), 1), 6)


def _parse_docx(data: bytes) -> list[Block]:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover - 依赖已进主依赖，正常不会触发
        raise ParseError("解析 docx 需要 python-docx：uv add python-docx") from exc

    try:
        document = Document(BytesIO(data))
    except Exception as exc:
        raise ParseError(f"docx 解析失败：{type(exc).__name__}") from exc

    lines: list[str] = []
    for paragraph in document.paragraphs:
        content = paragraph.text.strip()
        if not content:
            continue
        level = _heading_level(paragraph.style.name if paragraph.style is not None else None)
        # 标题转成 markdown，段落保持原样；切片器按 `#` 和空行处理
        lines.append(f"{'#' * level} {content}" if level else content)

    text = "\n\n".join(lines)
    if not text.strip():
        raise ParseError("docx 里没有可解析的文字（可能是纯图片文档）")
    return [Block(text=text)]


def _parse_pdf(data: bytes) -> list[Block]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise ParseError("解析 pdf 需要 pypdf：uv add pypdf") from exc

    try:
        reader = PdfReader(BytesIO(data))
    except Exception as exc:
        raise ParseError(f"pdf 解析失败：{type(exc).__name__}") from exc

    if len(reader.pages) > MAX_PDF_PAGES:
        raise ParseError(
            f"pdf 有 {len(reader.pages)} 页，超过 {MAX_PDF_PAGES} 页上限，请拆分后再传"
        )

    blocks: list[Block] = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        if text:
            blocks.append(Block(text=text, page=number))

    if not blocks:
        raise ParseError("pdf 没有文本层（可能是扫描件），本系统不做 OCR")
    return blocks


def parse_document(filename: str, data: bytes) -> list[Block]:
    """按扩展名解析。返回按阅读顺序排列的块；PDF 每页一块。"""
    suffix = suffix_of(filename)
    if suffix not in SUPPORTED_SUFFIXES:
        raise ParseError(
            f"不支持的文件类型 {suffix or '（无扩展名）'}，仅支持 {'、'.join(SUPPORTED_SUFFIXES)}"
        )
    if not data:
        raise ParseError("文件是空的")

    # 先验"真实是什么"，再决定交给谁解析（扩展名只是用户的一句话）
    _assert_real_kind(suffix, data)

    if suffix in (".md", ".markdown", ".txt"):
        text = _decode(data).strip()
        if not text:
            raise ParseError("文件里没有文字")
        return [Block(text=text)]
    if suffix == ".docx":
        _guard_docx(data)
        return _parse_docx(data)
    return _parse_pdf(data)
