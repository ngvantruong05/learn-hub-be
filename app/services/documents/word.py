import io

from docx import Document
from docx.table import Table

from app.services.documents.content import ExtractionError
from app.services.documents.normalize import clean_text


def extract_docx_text(data: bytes) -> str:
    try:
        document = Document(io.BytesIO(data))
    except Exception as e:
        raise ExtractionError("Cannot read the .docx file") from e

    # Walk the body in order so tables stay next to the paragraphs around them
    lines = []
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = [cell.text.strip() for cell in row.cells]
                lines.append(" | ".join(dict.fromkeys(cells)))
            lines.append("")
            continue

        text = block.text.strip()
        if not text:
            continue
        style = (block.style.name if block.style else "").lower()
        if style.startswith("heading") or style == "title":
            lines.extend(["", f"## {text}"])
        else:
            lines.append(text)

    return clean_text("\n".join(lines))
