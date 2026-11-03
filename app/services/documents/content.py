from dataclasses import dataclass

from app.core.exceptions import AppError
from app.schemas.generation import ExtractionInfo, SourceType
from app.services.documents.normalize import CHUNK_SEPARATOR, fit_to_budget

# Hard cap on text sent to the AI, roughly 30-40k tokens
MAX_TEXT_CHARS = 120_000


class ExtractionError(AppError):
    status_code = 422


@dataclass
class SourceContent:
    source_type: SourceType
    extraction: ExtractionInfo
    # Text sources are kept as chunks (pages or paragraph groups) so they can be trimmed
    chunks: list[str] | None = None
    data: bytes | None = None
    mime_type: str | None = None
    title: str | None = None

    @property
    def text(self) -> str | None:
        return CHUNK_SEPARATOR.join(self.chunks) if self.chunks is not None else None

    def limit_to(self, budget: int) -> None:
        if self.chunks is None:
            return
        self.chunks, truncated = fit_to_budget(self.chunks, budget)
        self.extraction.chars = len(self.text)
        self.extraction.truncated = self.extraction.truncated or truncated
