import math
import re
import unicodedata
from collections import Counter

from app.services.documents.normalize import CHUNK_SEPARATOR

TOKEN_PATTERN = re.compile(r"[a-z0-9]+")


def fold_text(text: str) -> str:
    """Lowercases and strips Vietnamese/Unicode diacritics for resilient matching."""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    without_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return without_marks.lower()


def tokenize(text: str) -> list[str]:
    return [tok for tok in TOKEN_PATTERN.findall(fold_text(text)) if len(tok) >= 2]


def select_relevant_chunks(
    chunks: list[str], query: str, budget: int
) -> tuple[list[str], bool]:
    """Selects the highest-relevance chunks for `query` within `budget` characters.

    Preserves the original document order of chosen chunks.
    """
    if not chunks:
        return [], False

    sep = len(CHUNK_SEPARATOR)
    total_chars = sum(len(c) for c in chunks) + sep * max(0, len(chunks) - 1)
    if total_chars <= budget:
        return list(chunks), False

    query_terms = list(dict.fromkeys(tokenize(query)))
    folded_query = " ".join(tokenize(query))

    if not query_terms:
        selected_indices = _greedy_prefix(chunks, budget, sep)
        return _materialize(chunks, selected_indices, budget, sep), True

    chunk_tokens = [Counter(tokenize(c)) for c in chunks]
    doc_freq = Counter(term for counts in chunk_tokens for term in counts)
    total_docs = len(chunks)

    scores: list[tuple[float, int]] = []
    for idx, counts in enumerate(chunk_tokens):
        score = 0.0
        for term in query_terms:
            tf = counts.get(term, 0)
            if tf == 0:
                continue
            idf = math.log((total_docs + 1) / (doc_freq[term] + 1)) + 1.0
            score += idf * (tf / (tf + 1.5))

        if folded_query and len(query_terms) > 1 and folded_query in fold_text(chunks[idx]):
            score += 5.0

        # Prefer earlier chunks slightly as tie-breaker
        scores.append((score, -idx))

    ranked = sorted(range(total_docs), key=lambda i: scores[i], reverse=True)

    chosen: list[int] = []
    used = 0

    def try_add(idx: int) -> bool:
        nonlocal used
        chunk_len = min(len(chunks[idx]), budget)
        cost = chunk_len + (sep if chosen else 0)
        if used + cost > budget:
            return False
        chosen.append(idx)
        used += cost
        return True

    # Always try to keep top-ranked chunks first; include chunk 0 if space permits.
    for idx in ranked:
        if len(chosen) == 0 or scores[idx][0] > 0:
            try_add(idx)

    if 0 not in chosen:
        try_add(0)

    for idx in ranked:
        if idx not in chosen:
            try_add(idx)

    chosen.sort()
    return _materialize(chunks, chosen, budget, sep), True


def _greedy_prefix(chunks: list[str], budget: int, sep: int) -> list[int]:
    chosen: list[int] = []
    used = 0
    for idx, chunk in enumerate(chunks):
        cost = min(len(chunk), budget) + (sep if chosen else 0)
        if used + cost > budget:
            break
        chosen.append(idx)
        used += cost
    return chosen or [0]


def _materialize(
    chunks: list[str], indices: list[int], budget: int, sep: int
) -> list[str]:
    result: list[str] = []
    used = 0
    for idx in indices:
        chunk = chunks[idx]
        remaining = budget - used - (sep if result else 0)
        if remaining <= 0:
            break
        piece = chunk[:remaining] if len(chunk) > remaining else chunk
        result.append(piece)
        used += len(piece) + (sep if len(result) > 1 else 0)
    return result
