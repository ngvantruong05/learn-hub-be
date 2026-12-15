from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.schemas.generation import ExtractionInfo, SourceType
from app.services.documents.content import (
    ExtractionError,
    SourceContent,
    check_page_count,
    estimate_pages,
)
from app.services.documents.normalize import clean_text, split_paragraphs
from app.services.documents.pdf import count_pdf_pages, extract_pdf_pages, has_many_figures
from app.services.documents.validation import DOCX, IMAGE_MIME_TYPES, PDF, check_file
from app.services.documents.web import extract_web_page
from app.services.documents.word import extract_docx_text


def check_upload(filename: str, data: bytes, max_pages: int) -> str:
    """check_file plus the page limit, so a too long document is refused before any
    work is queued or stored for it."""
    ext = check_file(filename, data)
    check_page_count(count_pages(ext, data), max_pages)
    return ext


def count_pages(ext: str, data: bytes) -> int:
    """Real pages of a PDF. Other documents have no fixed pages, so their text length
    is turned into pages."""
    if ext == PDF:
        return count_pdf_pages(data)
    if ext in IMAGE_MIME_TYPES:
        return 1
    text = extract_docx_text(data) if ext == DOCX else clean_text(data.decode("utf-8"))
    return estimate_pages(text)


def from_text(
    text: str, source_type: SourceType = SourceType.TEXT, method: str = "text"
) -> SourceContent:
    """Keeps the whole text: generation trims it to its budget and chat searches all of it."""
    text = clean_text(text)
    if not text:
        raise ExtractionError("Không đọc được chữ nào trong tài liệu.")

    return SourceContent(source_type, ExtractionInfo(method=method), chunks=split_paragraphs(text))


async def from_file(filename: str, data: bytes) -> SourceContent:
    ext = check_file(filename, data)
    settings = get_settings()
    max_pages = settings.max_document_pages

    if ext in IMAGE_MIME_TYPES:
        return SourceContent(
            SourceType.IMAGE,
            ExtractionInfo(method="image"),
            data=data,
            mime_type=IMAGE_MIME_TYPES[ext],
        )

    if ext == PDF:
        page_count, pages = await run_in_threadpool(extract_pdf_pages, data, max_pages)
        if pages is None:
            # Scanned PDF, Gemini reads the page images itself
            return SourceContent(
                SourceType.FILE,
                ExtractionInfo(method="pdf_native", pages=page_count),
                data=data,
                mime_type="application/pdf",
            )
        content = _from_pages(pages)
        if page_count <= settings.max_figure_pdf_pages and await run_in_threadpool(
            has_many_figures, data
        ):
            # Quizzes are made from the file so the AI sees the figures, chat keeps
            # searching the text
            content.data, content.mime_type = data, "application/pdf"
            content.extraction.method = "pdf_figures"
        return content

    if ext == DOCX:
        text = await run_in_threadpool(extract_docx_text, data)
        content = from_text(text, SourceType.FILE, method="docx")
    else:
        content = from_text(data.decode("utf-8"), SourceType.FILE, method="plain_text")
    check_page_count(estimate_pages(content.text), max_pages)
    return content


async def from_link(url: str) -> SourceContent:
    title, text = await extract_web_page(url)
    content = from_text(text, SourceType.LINK, method="web")
    content.title = title
    return content


def _from_pages(pages: list[str]) -> SourceContent:
    # Page markers let the AI cite where each question comes from
    marked = [f"[Page {i}]\n{page}" for i, page in enumerate(pages, 1) if page]
    if not marked:
        raise ExtractionError("Không đọc được chữ nào trong tài liệu.")

    return SourceContent(
        SourceType.FILE, ExtractionInfo(method="pdf_text", pages=len(pages)), chunks=marked
    )
