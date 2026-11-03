import io
import zipfile

import pymupdf
from docx import Document


def make_text_pdf(pages: list[str]) -> bytes:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=11)
    return document.tobytes()


def make_scanned_pdf(page_count: int = 2) -> bytes:
    """A PDF whose pages are only images, like a scan."""
    document = pymupdf.open()
    png = make_png()
    for _ in range(page_count):
        page = document.new_page()
        page.insert_image(pymupdf.Rect(50, 50, 300, 300), stream=png)
    return document.tobytes()


def make_png() -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
    pixmap.clear_with(200)
    return pixmap.tobytes("png")


def make_docx() -> bytes:
    document = Document()
    document.add_heading("Photosynthesis", level=1)
    document.add_paragraph("Plants turn light into chemical energy.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Stage"
    table.cell(0, 1).text = "Place"
    table.cell(1, 0).text = "Calvin cycle"
    table.cell(1, 1).text = "Stroma"
    document.add_paragraph("Oxygen is released as a by-product.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_zip_bomb_docx() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "<w:document/>")
        archive.writestr("word/media/huge.bin", b"\0" * (60 * 1024 * 1024))
    return buffer.getvalue()
