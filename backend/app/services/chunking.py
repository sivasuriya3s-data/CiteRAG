"""Split page text into overlapping word windows.

Why chunk at all? One embedding per page blurs many topics; small chunks retrieve precisely.
Why overlap? A sentence cut at a boundary still appears whole in one of the two neighbours.
"""
from collections.abc import Iterator


def chunk_words(text: str, size: int, overlap: int) -> Iterator[str]:
    if not 0 <= overlap < size:
        raise ValueError("overlap must satisfy 0 <= overlap < size")
    words = text.split()
    step = size - overlap
    for start in range(0, len(words), step):
        yield " ".join(words[start:start + size])
        if start + size >= len(words):
            break
