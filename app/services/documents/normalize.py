import re
import unicodedata
from collections import Counter

CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‍﻿]")
SPACES = re.compile(r"[ \t ]+")
BLANK_LINES = re.compile(r"\n{3,}")
PAGE_NUMBER = re.compile(r"^(page|trang)?\s*\d{1,4}(\s*/\s*\d{1,4})?$", re.IGNORECASE)


def clean_text(text: str) -> str:
    # PDFs often store Vietnamese diacritics decomposed, NFC keeps them as one character
    text = unicodedata.normalize("NFC", text)
    text = CONTROL_CHARS.sub("", text).replace("\r\n", "\n").replace("\r", "\n")

    lines = []
    for line in text.split("\n"):
        line = SPACES.sub(" ", line).strip()
        if line and lines and line == lines[-1]:
            continue
        lines.append(line)
    return BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def clean_pages(pages: list[str]) -> list[str]:
    """Cleans every page and drops running headers, footers and page numbers."""
    cleaned = [clean_text(page) for page in pages]
    repeated = _repeated_lines(cleaned)

    result = []
    for page in cleaned:
        lines = [
            line
            for line in page.split("\n")
            if line not in repeated and not PAGE_NUMBER.match(line)
        ]
        result.append("\n".join(lines).strip())
    return result


def _repeated_lines(pages: list[str]) -> set[str]:
    if len(pages) < 4:
        return set()
    counts = Counter(
        line for page in pages for line in set(page.split("\n")) if 0 < len(line) <= 100
    )
    threshold = max(3, len(pages) * 0.6)
    return {line for line, count in counts.items() if count >= threshold}


CHUNK_SEPARATOR = "\n\n"


def fit_to_budget(chunks: list[str], budget: int) -> tuple[list[str], bool]:
    """Keeps chunks spread evenly over the document so that, joined with
    CHUNK_SEPARATOR, long files stay within budget."""
    sep = len(CHUNK_SEPARATOR)
    total = sum(len(c) for c in chunks) + sep * max(0, len(chunks) - 1)
    if total <= budget:
        return chunks, False

    keep = max(1, round(len(chunks) * budget / total))
    step = len(chunks) / keep
    picked = [chunks[int(i * step)] for i in range(keep)]

    result, used = [], 0
    for chunk in picked:
        cost = len(chunk) + (sep if result else 0)
        if used + cost > budget:
            remaining = budget - used - (sep if result else 0)
            if remaining > 500:
                result.append(chunk[:remaining])
            break
        result.append(chunk)
        used += cost
    return result, True


def split_paragraphs(text: str, size: int = 2000) -> list[str]:
    """Groups paragraphs into chunks of about `size` characters. Word files and pasted text
    rarely have blank lines between paragraphs, so a bigger block is split at its lines."""
    chunks, current = [], ""
    for block in text.split(CHUNK_SEPARATOR):
        pieces = [block] if len(block) <= size else block.split("\n")
        for i, piece in enumerate(pieces):
            if current and len(current) + len(piece) > size:
                chunks.append(current)
                current = ""
            joint = "\n" if i else CHUNK_SEPARATOR
            current = f"{current}{joint}{piece}" if current else piece
    if current:
        chunks.append(current)
    return chunks
