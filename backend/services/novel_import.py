import codecs
import re
import unicodedata

from backend.schemas.projects import ChapterRange, NovelPreview, SourceEncoding

CHAPTER_HEADING = re.compile(
    r"第\s*[0-9零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]+\s*[章回节節]"
    r"(?:[\s:、.\-—]+.{0,65}|[^。！？!?；;，,]{0,40})"
)
NUMBER_HEADING = re.compile(r"[0-9]{1,5}")


def decode_novel(data: bytes) -> tuple[str, SourceEncoding]:
    encodings: tuple[SourceEncoding, ...]
    if data.startswith(codecs.BOM_UTF8):
        encodings = ("utf-8-sig",)
    elif data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encodings = ("utf-16",)
    else:
        encodings = ("utf-8", "gb18030")

    for encoding in encodings:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\0" in text:
            break
        if not text.strip():
            raise ValueError("TXT 文件没有可导入的正文")
        return text.replace("\r\n", "\n").replace("\r", "\n"), encoding
    raise ValueError("无法读取该 TXT，支持 UTF-8、带 BOM 的 UTF-16 和 GB18030")


def _numbered_headings(lines: list[str], normalized: list[str]) -> list[tuple[int, str]]:
    candidates = [(i, int(text)) for i, text in enumerate(normalized) if NUMBER_HEADING.fullmatch(text)]
    matched: set[int] = set()
    for (left, number), (right, next_number) in zip(candidates, candidates[1:]):
        if next_number != number + 1 or not any(normalized[left + 1:right]):
            continue
        matched.add(left)
        matched.add(right)
    if candidates and not any(normalized[candidates[-1][0] + 1:]):
        matched.discard(candidates[-1][0])
    return [(index, lines[index].strip()) for index in sorted(matched)] if len(matched) >= 2 else []


def preview_novel(data: bytes) -> NovelPreview:
    source, encoding = decode_novel(data)
    lines = source.split("\n")
    normalized = [unicodedata.normalize("NFKC", line.strip()) for line in lines]
    headings = [
        (i, lines[i].strip()) for i, text in enumerate(normalized)
        if len(text) <= 80 and CHAPTER_HEADING.fullmatch(text)
    ]
    method = "heading"
    if not headings:
        headings = _numbered_headings(lines, normalized)
        method = "number" if headings else "plain"

    if not headings:
        chapters = [ChapterRange(title="正文", start_line=0, end_line=len(lines))]
    else:
        first_line, first_title = headings[0]
        if first_line and any(normalized[:first_line]):
            headings.insert(0, (0, "前置内容"))
        else:
            headings[0] = (0, first_title)

        ends = [line for line, _ in headings[1:]] + [len(lines)]
        chapters = [
            ChapterRange(title=title, start_line=start, end_line=end)
            for (start, title), end in zip(headings, ends)
        ]

    return NovelPreview(source=source, encoding=encoding, method=method, chapters=chapters)


def validate_chapters(source: str, chapters: list[ChapterRange]) -> int:
    if "\0" in source or not source.strip():
        raise ValueError("原文不能为空或包含无效字符")
    lines = source.split("\n")
    cursor = 0
    for chapter in chapters:
        if chapter.start_line != cursor or not cursor < chapter.end_line <= len(lines):
            raise ValueError("章节范围必须连续，且不能重叠或超出原文")
        if not any(line.strip() for line in lines[cursor:chapter.end_line]):
            raise ValueError("章节不能只包含空行")
        cursor = chapter.end_line
    if cursor != len(lines):
        raise ValueError("章节必须覆盖整份原文")
    return sum(not char.isspace() for char in source)
