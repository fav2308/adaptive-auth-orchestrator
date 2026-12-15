"""Map domain errors to HTTP responses with stable error codes."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.idempotency import IdempotencyConflictError, IdempotencyErrorCode


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code, "message": message})


async def _consumer_rejected(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ConsumerRejectedError):  # pragma: no cover - registered by type
        raise exc
    return _error(403, exc.code, exc.message)


async def _idempotency_conflict(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, IdempotencyConflictError):  # pragma: no cover - registered by type
        raise exc
    status = 409 if exc.code is IdempotencyErrorCode.REQUEST_IN_PROGRESS else 422
    return _error(status, exc.code, exc.message)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ConsumerRejectedError, _consumer_rejected)
    app.add_exception_handler(IdempotencyConflictError, _idempotency_conflict)
