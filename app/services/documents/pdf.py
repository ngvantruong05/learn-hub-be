import pymupdf

from app.services.documents.content import ExtractionError
from app.services.documents.normalize import clean_pages

MIN_PAGE_CHARS = 50
MIN_TEXT_PAGE_RATIO = 0.8


def extract_pdf_pages(data: bytes, max_pages: int) -> tuple[int, list[str] | None]:
    """Returns the page count and the cleaned text of every page. The text is None when
    the PDF is mostly scanned images and should be read by the AI directly."""
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:
        raise ExtractionError("Cannot read the PDF file") from e

    with document:
        if document.needs_pass:
            raise ExtractionError("Password-protected PDFs are not supported")
        page_count = document.page_count
        if page_count == 0:
            raise ExtractionError("The PDF has no pages")
        if page_count > max_pages:
            raise ExtractionError(f"The PDF has more than {max_pages} pages")

        raw_pages = [page.get_text("text", sort=True) for page in document]

    text_pages = sum(1 for page in raw_pages if len(page.strip()) >= MIN_PAGE_CHARS)
    if text_pages / page_count < MIN_TEXT_PAGE_RATIO:
        return page_count, None
    return page_count, clean_pages(raw_pages)
