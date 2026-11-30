"""知识库切片：**按标题层级切，不按固定字数硬切**。

三条设计取舍（每条都是为了"引用能展开"和"检索不被切碎"）：

1. **标题是切片的天然边界。** 我们的语料是制度、流程、手册，条款编号（"第八条"）就是语义单元。
   按字数硬切会把"第八条"劈成两半，检索命中后引用给用户看的是半句话。
2. **代码块整体保留。** 工程文档里的 SQL / JSON / 命令一旦被切断就没意义了，
   所以围栏代码块（```）内部一律不切。
3. **超长条款才按句子切，并带 overlap。** 中文句子以 。！？； 结尾，
   在句子边界上切，重叠 60 字是为了不让"前半句在上一块、后半句在下一块"。

输出带上 `section_path`（如"采购管理办法 > 第三章 审批权限 > 第九条"），
这就是"引用可展开"的落点——前端点开引用时能显示到具体条款，而不是只给个文件名。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from app.kb.parsing import Block

# 目标块长（字符）。500 字对中文约等于 350–450 token，落在 bge 系 512 上下文以内。
DEFAULT_MAX_CHARS: Final = 500
# 超长条款按句切时的重叠字数
DEFAULT_OVERLAP: Final = 60
# 少于这个长度的块没信息量，直接丢（和参照项目的 `>= 5` 一个意思）
MIN_CHARS: Final = 12

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_SENTENCE_SPLIT = re.compile(r"(?<=[。！？；!?;])")


@dataclass(frozen=True, slots=True)
class Chunk:
    """一个切片。`ordinal` 是它在整篇文档中的序号，用于稳定排序与引用定位。"""

    ordinal: int
    text: str
    section_path: str

    @property
    def length(self) -> int:
        return len(self.text)


def _split_long(text: str, max_chars: int, overlap: int) -> list[str]:
    """超长段落按句子切，并带 overlap。切不动就硬切（宁可难看，不可丢内容）。"""
    sentences = [s for s in _SENTENCE_SPLIT.split(text) if s]
    pieces: list[str] = []
    buffer = ""
    for sentence in sentences:
        if len(buffer) + len(sentence) <= max_chars:
            buffer += sentence
            continue
        if buffer:
            pieces.append(buffer)
            # 重叠：把上一块的尾巴接到新块前面，避免句子跨块丢上下文
            buffer = (buffer[-overlap:] if overlap > 0 else "") + sentence
        else:
            buffer = sentence
        # 单句本身就超长：硬切
        while len(buffer) > max_chars:
            pieces.append(buffer[:max_chars])
            buffer = buffer[max_chars - overlap :] if overlap > 0 else buffer[max_chars:]
    if buffer:
        pieces.append(buffer)
    return pieces


def _pack(body: str, max_chars: int, overlap: int) -> list[str]:
    """**段落优先**装块：按空行分段，能装进一块的就装，装不下另起。

    只有"单个段落本身就超过 max_chars"时才退到按句子切。这样"第九条……"这种
    条款段落不会被劈开，引用能精确到条款。
    """
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    pieces: list[str] = []
    buffer = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if buffer:
                pieces.append(buffer)
                buffer = ""
            pieces.extend(_split_long(paragraph, max_chars, overlap))
            continue
        candidate = f"{buffer}\n\n{paragraph}" if buffer else paragraph
        if len(candidate) <= max_chars:
            buffer = candidate
        else:
            pieces.append(buffer)
            buffer = paragraph
    if buffer:
        pieces.append(buffer)
    return pieces


def chunk_markdown(
    text: str,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap: int = DEFAULT_OVERLAP,
) -> list[Chunk]:
    """把一篇 markdown 切成带章节路径的块。"""
    if max_chars <= 0:
        raise ValueError("max_chars 必须为正")
    if not 0 <= overlap < max_chars:
        raise ValueError("overlap 必须满足 0 <= overlap < max_chars")

    lines = text.replace("\r\n", "\n").split("\n")
    heading_stack: list[tuple[int, str]] = []  # (级别, 标题)
    blocks: list[tuple[str, str]] = []  # (章节路径, 正文)
    buffer: list[str] = []
    in_fence = False

    def flush() -> None:
        nonlocal buffer
        body = "\n".join(buffer).strip()
        if body:
            path = " > ".join(title for _, title in heading_stack)
            blocks.append((path, body))
        buffer = []

    for line in lines:
        if _FENCE.match(line):
            in_fence = not in_fence
            buffer.append(line)
            continue
        heading = None if in_fence else _HEADING.match(line)
        if heading is not None:
            flush()
            level = len(heading.group(1))
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, heading.group(2).strip()))
            continue
        buffer.append(line)
    flush()

    chunks: list[Chunk] = []
    ordinal = 0
    for path, body in blocks:
        pieces = _pack(body, max_chars, overlap)
        for piece in pieces:
            cleaned = piece.strip()
            if len(cleaned) < MIN_CHARS:
                continue
            chunks.append(Chunk(ordinal=ordinal, text=cleaned, section_path=path))
            ordinal += 1

    # 极端情况：整篇没有标题也没有空行（比如纯 txt），兜底按长度切
    if not chunks and text.strip():
        for piece in _split_long(text.strip(), max_chars, overlap):
            cleaned = piece.strip()
            if len(cleaned) >= MIN_CHARS:
                chunks.append(Chunk(ordinal=ordinal, text=cleaned, section_path=""))
                ordinal += 1
    return chunks


def build_chunks(blocks: list[Block]) -> list[Chunk]:
    """把解析出来的块（PDF 每页一块）拼成最终的切片序列。

    PDF 的定位是"第 N 页"，md / txt / docx 是标题链——两者在这里统一成 `section_path`：
    PDF 把页号垫在前面（"第 3 页 > 附则"），其余原样用标题链。
    """
    result: list[Chunk] = []
    ordinal = 0
    for block in blocks:
        for piece in chunk_markdown(block.text):
            path = piece.section_path
            if block.page is not None:
                path = f"第 {block.page} 页" + (f" > {path}" if path else "")
            result.append(Chunk(ordinal=ordinal, text=piece.text, section_path=path))
            ordinal += 1
    return result


def document_title(text: str, fallback: str = "") -> str:
    """取第一个一级标题作为文档标题；没有就用文件名。"""
    for line in text.replace("\r\n", "\n").split("\n"):
        match = _HEADING.match(line)
        if match and len(match.group(1)) == 1:
            return match.group(2).strip()
    for line in text.replace("\r\n", "\n").split("\n"):
        match = _HEADING.match(line)
        if match:
            return match.group(2).strip()
    return fallback
