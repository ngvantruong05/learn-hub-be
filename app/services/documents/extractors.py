from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.schemas.generation import ExtractionInfo, SourceType
from app.services.documents.content import MAX_TEXT_CHARS, ExtractionError, SourceContent
from app.services.documents.normalize import clean_text, split_paragraphs
from app.services.documents.pdf import extract_pdf_pages
from app.services.documents.validation import DOCX, IMAGE_MIME_TYPES, PDF, check_file
from app.services.documents.web import extract_web_page
from app.services.documents.word import extract_docx_text


def from_text(
    text: str, source_type: SourceType = SourceType.TEXT, method: str = "text"
) -> SourceContent:
    text = clean_text(text)
    if not text:
        raise ExtractionError("No readable text found")

    content = SourceContent(
        source_type, ExtractionInfo(method=method), chunks=split_paragraphs(text)
    )
    content.limit_to(MAX_TEXT_CHARS)
    return content


async def from_file(filename: str, data: bytes) -> SourceContent:
    ext = check_file(filename, data)

    if ext in IMAGE_MIME_TYPES:
        return SourceContent(
            SourceType.IMAGE,
            ExtractionInfo(method="image"),
            data=data,
            mime_type=IMAGE_MIME_TYPES[ext],
        )

    if ext == PDF:
        max_pages = get_settings().max_pdf_pages
        page_count, pages = await run_in_threadpool(extract_pdf_pages, data, max_pages)
        if pages is None:
            # Scanned PDF, Gemini reads the page images itself
            return SourceContent(
                SourceType.FILE,
                ExtractionInfo(method="pdf_native", pages=page_count),
                data=data,
                mime_type="application/pdf",
            )
        return _from_pages(pages)

    if ext == DOCX:
        text = await run_in_threadpool(extract_docx_text, data)
        return from_text(text, SourceType.FILE, method="docx")

    return from_text(data.decode("utf-8"), SourceType.FILE, method="plain_text")


async def from_link(url: str) -> SourceContent:
    title, text = await extract_web_page(url)
    content = from_text(text, SourceType.LINK, method="web")
    content.title = title
    return content


def _from_pages(pages: list[str]) -> SourceContent:
    # Page markers let the AI cite where each question comes from
    marked = [f"[Page {i}]\n{page}" for i, page in enumerate(pages, 1) if page]
    if not marked:
        raise ExtractionError("No readable text found")

    content = SourceContent(
        SourceType.FILE, ExtractionInfo(method="pdf_text", pages=len(pages)), chunks=marked
    )
    content.limit_to(MAX_TEXT_CHARS)
    return content
