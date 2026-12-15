import math

import pymupdf

from app.services.documents.content import ExtractionError, check_page_count
from app.services.documents.normalize import clean_pages

MIN_PAGE_CHARS = 50
MIN_TEXT_PAGE_RATIO = 0.8

# A page has a figure when pictures, or a chart, diagram or table, cover this share of it
FIGURE_AREA_SHARE = 0.15
# Drawings with fewer parts are boxes or lines rather than figures
MIN_FIGURE_DRAWING_ITEMS = 10
# Grouping drawings slows down sharply with their number, a page this busy is a figure
MANY_DRAWINGS = 200
# Share of pages with a figure that makes the PDF worth sending whole
FIGURE_PAGE_SHARE = 0.2
# Borders and header or footer rules lie within this share of the page edges
EDGE_SHARE = 0.1
# A drawing of a few lines covering this share of the page width and height is a page
# frame or background
FRAME_SHARE = 0.6
FRAME_MAX_ITEMS = 8
WHITE = (1.0, 1.0, 1.0)


def count_pdf_pages(data: bytes) -> int:
    with _open(data) as document:
        return document.page_count


def extract_pdf_pages(data: bytes, max_pages: int) -> tuple[int, list[str] | None]:
    """Returns the page count and the cleaned text of every page. The text is None when
    the PDF is mostly scanned images and should be read by the AI directly."""
    with _open(data) as document:
        page_count = document.page_count
        if page_count == 0:
            raise ExtractionError("Tệp PDF không có trang nào.")
        check_page_count(page_count, max_pages)

        raw_pages = [page.get_text("text", sort=True) for page in document]

    text_pages = sum(1 for page in raw_pages if len(page.strip()) >= MIN_PAGE_CHARS)
    if text_pages / page_count < MIN_TEXT_PAGE_RATIO:
        return page_count, None
    return page_count, clean_pages(raw_pages)


def has_many_figures(data: bytes) -> bool:
    """Whether enough pages show pictures, charts, diagrams or tables that the text
    alone would miss part of the material."""
    with _open(data) as document:
        needed = max(1, math.ceil(document.page_count * FIGURE_PAGE_SHARE))
        found = 0
        for page in document:
            if _has_figure(page):
                found += 1
                if found >= needed:
                    return True
    return False


def _has_figure(page: pymupdf.Page) -> bool:
    min_area = abs(page.rect) * FIGURE_AREA_SHARE
    pictures = sum(abs(pymupdf.Rect(info["bbox"]) & page.rect) for info in page.get_image_info())
    if pictures >= min_area:
        return True

    drawings = _content_drawings(page)
    if len(drawings) >= MANY_DRAWINGS:
        return True
    for cluster in page.cluster_drawings(drawings=drawings):
        if abs(cluster & page.rect) < min_area:
            continue
        parts = sum(len(d["items"]) for d in drawings if cluster.contains(d["rect"]))
        if parts >= MIN_FIGURE_DRAWING_ITEMS:
            return True
    return False


def _content_drawings(page: pymupdf.Page) -> list[dict]:
    """The drawings that may belong to a figure. Invisible white fills, page frames and
    backgrounds, and borders or rules along the page edges are left out, as a frame
    would join everything inside it into one big drawing."""
    area = page.rect
    dx, dy = area.width * EDGE_SHARE, area.height * EDGE_SHARE
    inner = pymupdf.Rect(area.x0 + dx, area.y0 + dy, area.x1 - dx, area.y1 - dy)

    kept = []
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if drawing["type"] == "f" and drawing["fill"] == WHITE:
            continue
        if (
            len(drawing["items"]) <= FRAME_MAX_ITEMS
            and rect.width >= area.width * FRAME_SHARE
            and rect.height >= area.height * FRAME_SHARE
        ):
            continue
        if rect.x1 <= inner.x0 or rect.x0 >= inner.x1 or rect.y1 <= inner.y0 or rect.y0 >= inner.y1:
            continue
        kept.append(drawing)
    return kept


def _open(data: bytes) -> pymupdf.Document:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:
        raise ExtractionError("Không đọc được tệp PDF.") from e

    if document.needs_pass:
        document.close()
        raise ExtractionError("Chưa hỗ trợ tệp PDF có mật khẩu.")
    return document
