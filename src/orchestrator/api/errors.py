"""Map domain errors to HTTP responses with stable error codes."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from orchestrator.agents.case_review import CaseNotFoundError, OpinionUnavailableError
from orchestrator.agents.explainer import (
    DecisionNotFoundError,
    ExplainerDisabledError,
    ExplanationUnavailableError,
)
from orchestrator.application.operations import OpinionDisabledError
from orchestrator.application.review_status import ReviewStatusUnavailableError
from orchestrator.domain.api_key import AuthenticationError
from orchestrator.domain.app_signals import ConflictingContextError, InvalidAppSignalsError
from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.challenge import ChallengeError, ChallengeNotFoundError
from orchestrator.domain.cpf import InvalidCpfError
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.idempotency import IdempotencyConflictError, IdempotencyErrorCode
from orchestrator.domain.identity import IdentityConflictError
from orchestrator.domain.operator import ForbiddenError


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code, "message": message})


async def _consumer_rejected(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ConsumerRejectedError):  # pragma: no cover - registered by type
        raise exc
    return _error(403, exc.code, exc.message)


async def _forbidden(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ForbiddenError):  # pragma: no cover - registered by type
        raise exc
    return _error(403, exc.code, exc.message)


async def _idempotency_conflict(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, IdempotencyConflictError):  # pragma: no cover - registered by type
        raise exc
    status = 409 if exc.code is IdempotencyErrorCode.REQUEST_IN_PROGRESS else 422
    return _error(status, exc.code, exc.message)


#: Request is wrong whatever the state; the others conflict with the challenge's current state.
_UNPROCESSABLE_CHALLENGE_CODES = frozenset({"CHALLENGE_WRONG_FACTOR", "CHALLENGE_NOT_DISPATCHABLE"})


async def _unauthenticated(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AuthenticationError):  # pragma: no cover - registered by type
        raise exc
    response = _error(401, exc.code, exc.message)
    response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _challenge_not_found(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ChallengeNotFoundError):  # pragma: no cover - registered by type
        raise exc
    return _error(404, exc.code, exc.message)


async def _challenge_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ChallengeError):  # pragma: no cover - registered by type
        raise exc
    status = 422 if exc.code in _UNPROCESSABLE_CHALLENGE_CODES else 409
    return _error(status, exc.code, exc.message)


async def _duplicate_entry(_: Request, exc: Exception) -> JSONResponse:
    """A concurrent writer took an id or sequence first: nothing was written; retry."""
    if not isinstance(exc, DuplicateEntryError):  # pragma: no cover - registered by type
        raise exc
    return _error(409, "DUPLICATE_ENTRY", "a concurrent request was recorded first; retry")


async def _decision_not_found(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, DecisionNotFoundError):  # pragma: no cover - registered by type
        raise exc
    return _error(404, exc.code, str(exc))


async def _explainer_disabled(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ExplainerDisabledError):  # pragma: no cover - registered by type
        raise exc
    return _error(503, exc.code, str(exc))


async def _explanation_unavailable(_: Request, exc: Exception) -> JSONResponse:
    """The explainer run did not complete (recorded with its status); the decision stands."""
    if not isinstance(exc, ExplanationUnavailableError):  # pragma: no cover - registered by type
        raise exc
    return _error(503, exc.code, str(exc))


async def _review_status_unavailable(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ReviewStatusUnavailableError):  # pragma: no cover - registered by type
        raise exc
    return _error(503, exc.code, str(exc))


async def _case_not_found(_: Request, exc: Exception) -> JSONResponse:
    """No pending case: unknown event, not a manual review, or already reviewed."""
    if not isinstance(exc, CaseNotFoundError):  # pragma: no cover - registered by type
        raise exc
    return _error(404, CaseNotFoundError.code, str(exc))


async def _opinion_disabled(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, OpinionDisabledError):  # pragma: no cover - registered by type
        raise exc
    return _error(503, exc.code, exc.message)


async def _opinion_unavailable(_: Request, exc: Exception) -> JSONResponse:
    """The agent run did not complete (recorded with its status); nothing was decided."""
    if not isinstance(exc, OpinionUnavailableError):  # pragma: no cover - registered by type
        raise exc
    return _error(503, "OPINION_UNAVAILABLE", str(exc))


#: App signals (ADR-0052): location, network and behavioral biometrics. Their errors keep
#: only where and what went wrong, never the value or the constraint context.
_APP_SIGNALS = ("body", "app_signals")
_APP_SIGNALS_KEYS = ("type", "loc", "msg")
#: Placeholder for an unknown key's name inside ``app_signals``: a buggy app could use a
#: network name or another value as a key, and the 422 must not echo it back.
_UNKNOWN_KEY = "<unknown>"


def _loc(error: dict[str, Any]) -> tuple[str, ...]:
    return tuple(map(str, error.get("loc", ())))


def _clean(error: dict[str, Any]) -> dict[str, Any]:
    """A validation error without any value the client sent (ADR-0051, ADR-0052).

    ``input`` is dropped from every error: for a missing or mistyped top-level field it holds
    the whole body, CPF and app signals included.
    """
    loc = _loc(error)
    if loc[:2] == _APP_SIGNALS:
        cleaned = {k: error[k] for k in _APP_SIGNALS_KEYS if k in error}
        if error.get("type") == "extra_forbidden" and len(loc) > 2:
            cleaned["loc"] = [*error["loc"][:-1], _UNKNOWN_KEY]
        return cleaned
    return {k: v for k, v in error.items() if k != "input"}


async def _invalid_request(_: Request, exc: Exception) -> JSONResponse:
    """FastAPI's 422 body, without any ``input`` value (ADR-0051, ADR-0052).

    Any error inside ``app_signals`` answers ``INVALID_APP_SIGNALS`` with the same ``detail``
    list, stripped of values (ADR-0052).
    """
    if not isinstance(exc, RequestValidationError):  # pragma: no cover - registered by type
        raise exc
    raw = [dict(error) for error in exc.errors()]
    detail = jsonable_encoder([_clean(error) for error in raw])
    if any(_loc(error)[:2] == _APP_SIGNALS for error in raw):
        return JSONResponse(
            status_code=422,
            content={
                "error": InvalidAppSignalsError.code,
                "message": "app_signals do not match app-signals-v1",
                "detail": detail,
            },
        )
    return JSONResponse(status_code=422, content={"detail": detail})


async def _invalid_app_signals(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, InvalidAppSignalsError):  # pragma: no cover - registered by type
        raise exc
    return _error(422, exc.code, exc.message)


async def _conflicting_context(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ConflictingContextError):  # pragma: no cover - registered by type
        raise exc
    return _error(422, exc.code, exc.message)


async def _invalid_cpf(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, InvalidCpfError):  # pragma: no cover - registered by type
        raise exc
    return _error(422, exc.code, exc.message)


async def _identity_conflict(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, IdentityConflictError):  # pragma: no cover - registered by type
        raise exc
    return _error(409, exc.code, exc.message)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(InvalidCpfError, _invalid_cpf)
    app.add_exception_handler(InvalidAppSignalsError, _invalid_app_signals)
    app.add_exception_handler(ConflictingContextError, _conflicting_context)
    app.add_exception_handler(IdentityConflictError, _identity_conflict)
    app.add_exception_handler(AuthenticationError, _unauthenticated)
    app.add_exception_handler(ConsumerRejectedError, _consumer_rejected)
    app.add_exception_handler(ForbiddenError, _forbidden)
    app.add_exception_handler(IdempotencyConflictError, _idempotency_conflict)
    app.add_exception_handler(ChallengeNotFoundError, _challenge_not_found)
    app.add_exception_handler(ChallengeError, _challenge_error)
    app.add_exception_handler(DuplicateEntryError, _duplicate_entry)
    app.add_exception_handler(DecisionNotFoundError, _decision_not_found)
    app.add_exception_handler(ExplanationUnavailableError, _explanation_unavailable)
    app.add_exception_handler(ExplainerDisabledError, _explainer_disabled)
    app.add_exception_handler(ReviewStatusUnavailableError, _review_status_unavailable)
    app.add_exception_handler(CaseNotFoundError, _case_not_found)
    app.add_exception_handler(OpinionDisabledError, _opinion_disabled)
    app.add_exception_handler(OpinionUnavailableError, _opinion_unavailable)
