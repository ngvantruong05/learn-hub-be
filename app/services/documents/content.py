import math
from dataclasses import dataclass

from app.core.exceptions import AppError
from app.schemas.generation import ExtractionInfo, SourceType
from app.services.documents.normalize import CHUNK_SEPARATOR, fit_to_budget

# Hard cap on text sent to the AI, roughly 30-40k tokens
MAX_TEXT_CHARS = 120_000
# A dense page of text, used to measure files that have no real pages
CHARS_PER_PAGE = 3_500


class ExtractionError(AppError):
    status_code = 422


def estimate_pages(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_PAGE)


def check_page_count(pages: int, max_pages: int) -> None:
    if pages > max_pages:
        raise ExtractionError(f"Tài liệu vượt quá giới hạn {max_pages} trang.")


@dataclass
class SourceContent:
    source_type: SourceType
    extraction: ExtractionInfo
    # Text sources are kept as chunks (pages or paragraph groups) so they can be trimmed
    chunks: list[str] | None = None
    # The file itself, which the AI reads instead of the text when both are set
    data: bytes | None = None
    mime_type: str | None = None
    title: str | None = None
    # Set for stored materials, whose content never changes, so work done on it can be reused
    cache_key: str | None = None

    @property
    def text(self) -> str | None:
        return CHUNK_SEPARATOR.join(self.chunks) if self.chunks is not None else None

    def limit_to(self, budget: int) -> None:
        # Nothing is trimmed when the whole file is sent
        if self.chunks is None or self.data is not None:
            return
        self.chunks, truncated = fit_to_budget(self.chunks, budget)
        self.extraction.chars = len(self.text)
        self.extraction.truncated = self.extraction.truncated or truncated
