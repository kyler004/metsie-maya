"""Cursor pagination enforcing deterministic ordering and bounded page sizes."""

from rest_framework.pagination import CursorPagination


class DefaultCursorPagination(CursorPagination):
    page_size = 25
    page_size_query_param = "limit"
    max_page_size = 100
    # Secondary tie-breaker ensures deterministic keyset paging on identical timestamps.
    ordering = ("-created_at", "-id")
