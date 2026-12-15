import sys
from collections import OrderedDict
from dataclasses import replace
from functools import lru_cache

from app.core.config import get_settings
from app.services.documents.content import SourceContent


class SourceCache:
    """Materials read recently, kept in memory up to a size limit so that follow-up
    questions about a material don't download and extract the file again."""

    def __init__(self, max_bytes: int):
        self.max_bytes = max_bytes
        self._entries: OrderedDict[str, tuple[SourceContent, int]] = OrderedDict()
        self._size = 0

    def get(self, key: str) -> SourceContent | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        self._entries.move_to_end(key)
        return _copy(entry[0])

    def put(self, key: str, source: SourceContent) -> None:
        self.discard(key)
        size = _size_of(source)
        if size > self.max_bytes:
            return
        self._entries[key] = (_copy(source), size)
        self._size += size
        while self._size > self.max_bytes:
            _, (_, evicted_size) = self._entries.popitem(last=False)
            self._size -= evicted_size

    def discard(self, key: str) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            self._size -= entry[1]


def _size_of(source: SourceContent) -> int:
    # PDFs with figures keep both the file and its text
    size = len(source.data) if source.data is not None else 0
    return size + sum(sys.getsizeof(chunk) for chunk in source.chunks or [])


def _copy(source: SourceContent) -> SourceContent:
    # Callers trim the chunks and update the extraction info, the cached copy must not change
    chunks = list(source.chunks) if source.chunks is not None else None
    return replace(source, chunks=chunks, extraction=source.extraction.model_copy())


@lru_cache
def get_source_cache() -> SourceCache:
    return SourceCache(get_settings().material_cache_mb * 1024 * 1024)
