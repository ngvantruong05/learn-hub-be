import io
import zipfile
from pathlib import PurePath

from app.services.documents.content import ExtractionError

PDF = ".pdf"
DOCX = ".docx"
IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
TEXT_EXTENSIONS = {".txt", ".md"}
SUPPORTED_EXTENSIONS = {PDF, DOCX, *IMAGE_MIME_TYPES, *TEXT_EXTENSIONS}

MAX_DOCX_UNCOMPRESSED = 50 * 1024 * 1024
# Images inside a .docx barely compress, so a big file legitimately unpacks to about its size
MAX_DOCX_EXPANSION = 2
MAX_DOCX_ENTRIES = 2000


def extension_of(filename: str) -> str:
    return PurePath(filename).suffix.lower()


def check_file(filename: str, data: bytes) -> str:
    """Returns the extension after checking the content really matches it."""
    ext = extension_of(filename)
    if ext not in SUPPORTED_EXTENSIONS:
        raise ExtractionError(f"Unsupported file type: {ext or 'unknown'}")
    if not data:
        raise ExtractionError("File is empty")
    if not _matches_signature(ext, data):
        raise ExtractionError("File content does not match its extension")
    if ext == DOCX:
        _check_docx_archive(data)
    return ext


def _matches_signature(ext: str, data: bytes) -> bool:
    match ext:
        case ".pdf":
            return b"%PDF-" in data[:1024]
        case ".png":
            return data.startswith(b"\x89PNG\r\n\x1a\n")
        case ".jpg" | ".jpeg":
            return data.startswith(b"\xff\xd8\xff")
        case ".webp":
            return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        case ".docx":
            return data.startswith(b"PK\x03\x04")
        case _:
            if b"\x00" in data[:8192]:
                return False
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                return False
            return True


def _check_docx_archive(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = {e.filename for e in entries}
    except zipfile.BadZipFile as e:
        raise ExtractionError("Cannot read the .docx file") from e

    if "word/document.xml" not in names:
        raise ExtractionError("Cannot read the .docx file")
    # Guards against zip bombs before python-docx unpacks anything
    max_size = max(MAX_DOCX_UNCOMPRESSED, len(data) * MAX_DOCX_EXPANSION)
    if len(entries) > MAX_DOCX_ENTRIES or sum(e.file_size for e in entries) > max_size:
        raise ExtractionError("The .docx file is too large once uncompressed")
