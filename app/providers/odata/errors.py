from __future__ import annotations


class ODataFetchError(Exception):
    """Raised when an OData fetch operation fails."""

    def __init__(self, message: str, *, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


class ODataChangeError(Exception):
    """Raised when an OData change (POST) operation fails."""

    def __init__(self, message: str, *, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status
