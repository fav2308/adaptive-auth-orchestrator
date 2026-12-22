"""Error answers: ``{"error": CODE, "message": ...}``. A 422 never echoes a submitted value."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from bank_sim.application.core import BankError


def _error(
    status: int, code: str, message: str, extra: dict[str, Any] | None = None
) -> JSONResponse:
    content: dict[str, Any] = {"error": code, "message": message, **(extra or {})}
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(status_code=status, content=content, headers=headers)


async def _bank_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, BankError):  # pragma: no cover - registered by type
        raise exc
    return _error(exc.status, exc.code, exc.message, exc.extra)


def _location(error: dict[str, Any]) -> str:
    """Where the error is, without a value: the name of an unknown field is replaced, since
    it could be data (``"MyHomeWiFi": ...``)."""
    loc = [str(part) for part in error.get("loc", ()) if part != "body"]
    if error.get("type") == "extra_forbidden" and loc:
        loc[-1] = "<unknown>"
    return ".".join(loc)


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover - registered by type
        raise exc
    errors = list(exc.errors())
    fields = sorted({_location(e) for e in errors})
    in_signals = any("app_signals" in [str(p) for p in e.get("loc", ())] for e in errors)
    code = "INVALID_APP_SIGNALS" if in_signals else "INVALID_REQUEST"
    return _error(422, code, "the request does not match the contract", {"fields": fields})


def install(app: FastAPI) -> None:
    app.add_exception_handler(BankError, _bank_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
