"""Database batching helpers enforcing Phase 2 chunking and parameter safety."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

BULK_CHUNK_SIZE = 500
MAX_SAFE_CHUNK_SIZE = 1000


def iter_chunks[T](items: Iterable[T], size: int = BULK_CHUNK_SIZE) -> Iterator[list[T]]:
    """Yield bounded batches so bulk writes never spike memory or bind-parameter limits."""
    if size < 1 or size > MAX_SAFE_CHUNK_SIZE:
        raise ValueError(f"Chunk size must be between 1 and {MAX_SAFE_CHUNK_SIZE}, got {size}.")

    batch: list[T] = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch
