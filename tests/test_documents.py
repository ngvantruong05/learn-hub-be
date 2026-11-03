import unicodedata

import pytest
from factories import make_scanned_pdf, make_text_pdf, make_zip_bomb_docx

from app.services.documents.content import ExtractionError
from app.services.documents.normalize import clean_pages, clean_text, fit_to_budget
from app.services.documents.pdf import extract_pdf_pages
from app.services.documents.validation import check_file


def test_clean_text_normalizes_vietnamese_and_whitespace():
    decomposed = unicodedata.normalize("NFD", "Quang hợp")
    text = f"  {decomposed}​   là\tquá trình\r\n\r\n\r\n\r\nQuang hợp\nQuang hợp\x00"

    assert clean_text(text) == "Quang hợp là quá trình\n\nQuang hợp"


def test_clean_pages_drops_headers_footers_and_page_numbers():
    pages = [f"Sinh học 10\nNội dung trang {i}\n{i}" for i in range(1, 6)]

    assert clean_pages(pages) == [f"Nội dung trang {i}" for i in range(1, 6)]


def test_fit_to_budget_spreads_over_the_document():
    chunks = [f"chunk-{i}:" + "x" * 90 for i in range(100)]

    kept, truncated = fit_to_budget(chunks, budget=1000)

    indexes = [int(c.split(":")[0].removeprefix("chunk-")) for c in kept]
    assert truncated
    assert len("\n\n".join(kept)) <= 1000
    assert indexes[0] == 0
    assert indexes[-1] >= 80
    assert indexes == sorted(indexes)


def test_fit_to_budget_keeps_short_documents():
    assert fit_to_budget(["a", "b"], budget=100) == (["a", "b"], False)


def test_extract_text_pdf():
    page_count, pages = extract_pdf_pages(make_text_pdf(["Cells are the unit of life. " * 4]), 10)

    assert page_count == 1
    assert "Cells are the unit of life." in pages[0]


def test_scanned_pdf_returns_no_text():
    assert extract_pdf_pages(make_scanned_pdf(2), 10) == (2, None)


def test_pdf_page_limit():
    with pytest.raises(ExtractionError, match="more than 1 pages"):
        extract_pdf_pages(make_text_pdf(["a", "b"]), 1)


def test_zip_bomb_docx_is_rejected():
    with pytest.raises(ExtractionError, match="too large once uncompressed"):
        check_file("bomb.docx", make_zip_bomb_docx())


@pytest.mark.parametrize(
    ("filename", "data"),
    [
        ("image.png", b"\xff\xd8\xff not a png"),
        ("photo.jpg", b"\x89PNG\r\n\x1a\n"),
        ("doc.docx", b"%PDF-1.7"),
        ("notes.txt", b"\x00\x01\x02binary"),
    ],
)
def test_signature_mismatch_is_rejected(filename, data):
    with pytest.raises(ExtractionError, match="does not match"):
        check_file(filename, data)
