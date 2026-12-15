"""Domain errors. Each carries a stable, machine-readable code."""


class DomainError(Exception):
    """Base class for expected, business-level failures."""

    code: str = "DOMAIN_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ConsumerRejectedError(DomainError):
    """The request's consumption context is not acceptable (FR-1, ADR-0003)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
