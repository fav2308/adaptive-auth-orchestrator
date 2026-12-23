"""Every endpoint of the bank. Each state-changing call needs an ``Idempotency-Key``
(UUIDv4); a retry with the same key and body replays the answer (``Idempotent-Replayed``)."""

from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import JSONResponse

from bank_sim.application import access, challenges, money, reads
from bank_sim.application.core import (
    Authenticated,
    BankContext,
    BankError,
    Call,
    authenticate,
    run_idempotent,
)
from bank_sim.application.outcomes import ActionResult, ChallengeOut, OperationOut, operation_out
from bank_sim.domain.credit import Simulation
from bank_sim.domain.ids import sha256_hex
from bank_sim.domain.pix import PixLimits, Recipient

router = APIRouter(prefix="/v1")


def get_ctx(request: Request) -> BankContext:
    ctx: BankContext = request.app.state.ctx
    return ctx


Ctx = Annotated[BankContext, Depends(get_ctx)]
IdempotencyKey = Annotated[UUID, Header(alias="Idempotency-Key")]


def bearer(authorization: Annotated[str | None, Header()] = None) -> str | None:
    if authorization is None:
        return None
    scheme, _, token = authorization.partition(" ")
    return token.strip() or None if scheme.lower() == "bearer" else None


Bearer = Annotated[str | None, Depends(bearer)]


async def session_of(ctx: Ctx, token: Bearer) -> Authenticated:
    return await authenticate(ctx, token)


Auth = Annotated[Authenticated, Depends(session_of)]


def demo_only(ctx: Ctx) -> None:
    if not ctx.settings.demo:
        raise BankError(404, "NOT_FOUND", "not found")


async def _idempotent(
    ctx: BankContext,
    *,
    scope: str,
    key: UUID,
    request: dict[str, Any],
    operation: Callable[[Call], Awaitable[dict[str, Any]]],
) -> JSONResponse:
    answer = await run_idempotent(
        ctx, scope=scope, key=str(key), request=request, operation=operation
    )
    return JSONResponse(
        status_code=answer.status_code,
        content=answer.body,
        headers={"Idempotent-Replayed": "true" if answer.replayed else "false"},
    )


# --- Onboarding and access ---------------------------------------------------------------


@router.get(
    "/onboarding/identities",
    response_model=list[access.IdentityOut],
    tags=["onboarding"],
    dependencies=[Depends(demo_only)],
    responses={404: {}},
)
async def list_identities(ctx: Ctx) -> list[access.IdentityOut]:
    """Demo mode only: the SYNTHETIC identities a new customer picks from (no CPF is ever
    typed in)."""
    return await access.identities(ctx)


@router.post(
    "/onboarding/accounts",
    response_model=ActionResult,
    tags=["onboarding"],
    responses={404: {}, 409: {}, 422: {}, 503: {}},
)
async def open_account(
    body: access.OpenAccountRequest, key: IdempotencyKey, ctx: Ctx
) -> JSONResponse:
    """Open the account and bind this install: one ``profile_change`` decision (face)."""
    return await _idempotent(
        ctx,
        scope=f"install:{body.install_id}",
        key=key,
        request={"op": "open_account", **body.model_dump(mode="json")},
        operation=lambda call: access.open_account(ctx, call, body),
    )


@router.get(
    "/customers",
    response_model=list[access.CustomerCard],
    tags=["access"],
    dependencies=[Depends(demo_only)],
    responses={404: {}},
)
async def list_customers(ctx: Ctx) -> list[access.CustomerCard]:
    """Demo mode only: customers with an account (handle, first name, masked CPF), the demo
    picker for a new phone (QA 5.3 m6)."""
    return await access.customer_cards(ctx)


@router.post(
    "/sessions",
    response_model=ActionResult,
    tags=["access"],
    responses={401: {}, 409: {}, 422: {}, 423: {}, 503: {}},
)
async def login(body: access.LoginRequest, key: IdempotencyKey, ctx: Ctx) -> JSONResponse:
    """Log in on a bound install: password + device credential, then a ``login`` decision."""
    return await _idempotent(
        ctx,
        scope=f"install:{body.install_id}",
        key=key,
        request={"op": "login", **body.model_dump(mode="json")},
        operation=lambda call: access.login(ctx, call, body),
    )


@router.post(
    "/bindings",
    response_model=ActionResult,
    tags=["access"],
    responses={401: {}, 404: {}, 409: {}, 422: {}, 423: {}, 503: {}},
)
async def bind_install(body: access.BindRequest, key: IdempotencyKey, ctx: Ctx) -> JSONResponse:
    """Bind a new install (login on a new phone): a ``profile_change`` decision (face)."""
    return await _idempotent(
        ctx,
        scope=f"install:{body.install_id}",
        key=key,
        request={"op": "bind", **body.model_dump(mode="json")},
        operation=lambda call: access.bind_install(ctx, call, body),
    )


@router.post("/sessions/logout", tags=["access"], status_code=204, responses={401: {}})
async def logout(token: Bearer, key: IdempotencyKey, ctx: Ctx) -> Response:
    """End the session. A retry with the same key replays the 204 (QA 5.3 m2)."""
    if not token:
        raise BankError(401, "UNAUTHENTICATED", "a session token is required")

    async def revoke(call: Call) -> dict[str, Any]:
        auth = await authenticate(ctx, token)
        await ctx.store.revoke_session(auth.session.token_sha256, ctx.clock())
        return {}

    answer = await run_idempotent(
        ctx,
        scope=f"logout:{sha256_hex(token)}",
        key=str(key),
        request={"op": "logout"},
        operation=revoke,
    )
    return Response(
        status_code=204,
        headers={"Idempotent-Replayed": "true" if answer.replayed else "false"},
    )


@router.put("/me/password", tags=["access"], responses={401: {}, 409: {}, 422: {}})
async def set_password(
    body: access.SetPasswordRequest, auth: Auth, key: IdempotencyKey, ctx: Ctx
) -> JSONResponse:
    """The first 4-digit password, after onboarding."""
    return await _idempotent(
        ctx,
        scope=f"cust:{auth.customer.customer_no}",
        key=key,
        request={"op": "password", **body.model_dump(mode="json")},
        operation=lambda call: access.set_password(ctx, auth.customer, body),
    )


# --- Challenges --------------------------------------------------------------------------


@router.get(
    "/challenges/{challenge_id}",
    response_model=ChallengeOut,
    tags=["challenges"],
    responses={401: {}, 404: {}, 503: {}},
)
async def get_challenge(challenge_id: UUID, token: Bearer, ctx: Ctx) -> ChallengeOut:
    pending = await challenges.authorize(ctx, challenge_id, token)
    return await challenges.view(ctx, pending)


@router.post(
    "/challenges/{challenge_id}/dispatch",
    response_model=ActionResult,
    tags=["challenges"],
    responses={401: {}, 404: {}, 409: {}, 422: {}, 503: {}},
)
async def dispatch_challenge(
    challenge_id: UUID, token: Bearer, key: IdempotencyKey, ctx: Ctx
) -> JSONResponse:
    """Send the code (OTP factors)."""
    pending = await challenges.authorize(ctx, challenge_id, token)
    return await _idempotent(
        ctx,
        scope=f"challenge:{challenge_id}",
        key=key,
        request={"op": "dispatch"},
        operation=lambda call: challenges.dispatch(ctx, call, pending),
    )


@router.post(
    "/challenges/{challenge_id}/attempts",
    response_model=ActionResult,
    tags=["challenges"],
    responses={401: {}, 404: {}, 409: {}, 422: {}, 503: {}},
)
async def attempt_challenge(
    challenge_id: UUID,
    body: challenges.AttemptRequest,
    token: Bearer,
    key: IdempotencyKey,
    ctx: Ctx,
) -> JSONResponse:
    """Answer the factor; on a pass the bank finishes the action and answers its result."""
    pending = await challenges.authorize(ctx, challenge_id, token)
    return await _idempotent(
        ctx,
        scope=f"challenge:{challenge_id}",
        key=key,
        request={"op": "attempt", **body.model_dump(mode="json")},
        operation=lambda call: challenges.attempt(ctx, call, pending, body),
    )


# --- Account -----------------------------------------------------------------------------


@router.get("/me", response_model=reads.Me, tags=["account"], responses={401: {}})
async def me(auth: Auth, ctx: Ctx) -> reads.Me:
    return await reads.me(ctx, auth)


@router.get("/me/statement", response_model=reads.Statement, tags=["account"], responses={401: {}})
async def statement(auth: Auth, ctx: Ctx) -> reads.Statement:
    return await reads.statement(ctx, auth)


# --- Pix ---------------------------------------------------------------------------------


@router.post(
    "/pix/keys/lookup", response_model=Recipient, tags=["pix"], responses={401: {}, 422: {}}
)
async def lookup_key(body: money.KeyLookupRequest, auth: Auth) -> Recipient:
    """The SYNTHETIC recipient of a key (a read; POST keeps the key out of URLs)."""
    return money.lookup_key(body)


@router.post(
    "/pix",
    response_model=ActionResult,
    tags=["pix"],
    responses={401: {}, 409: {}, 422: {}},
)
async def send_pix(
    body: money.PixRequest, auth: Auth, key: IdempotencyKey, ctx: Ctx
) -> JSONResponse:
    """Send a Pix: a ``pix`` decision. Orchestrator unreachable: denied, never queued."""
    return await _idempotent(
        ctx,
        scope=f"cust:{auth.customer.customer_no}",
        key=key,
        request={"op": "pix", **body.model_dump(mode="json")},
        operation=lambda call: money.send_pix(ctx, call, auth, body),
    )


@router.get(
    "/pix/{operation_id}", response_model=OperationOut, tags=["pix"], responses={401: {}, 404: {}}
)
async def get_pix(operation_id: UUID, auth: Auth, ctx: Ctx) -> OperationOut:
    """The Pix; while held, its review status is read from the orchestrator."""
    return operation_out(await money.refresh_operation(ctx, auth, operation_id))


# --- Credit ------------------------------------------------------------------------------


@router.get("/credit/offer", response_model=money.CreditOffer, tags=["credit"], responses={401: {}})
async def credit_offer(auth: Auth, ctx: Ctx) -> money.CreditOffer:
    return await money.credit_offer(ctx, auth)


@router.post(
    "/credit/simulations", response_model=Simulation, tags=["credit"], responses={401: {}, 422: {}}
)
async def simulate_credit(body: money.SimulationRequest, auth: Auth, ctx: Ctx) -> Simulation:
    """A read: nothing is recorded."""
    return await money.simulate_credit(ctx, auth, body)


@router.post(
    "/credit/requests",
    response_model=ActionResult,
    tags=["credit"],
    responses={401: {}, 409: {}, 422: {}},
)
async def request_credit(
    body: money.CreditRequest, auth: Auth, key: IdempotencyKey, ctx: Ctx
) -> JSONResponse:
    """Contract the loan: a ``credit_request`` decision."""
    return await _idempotent(
        ctx,
        scope=f"cust:{auth.customer.customer_no}",
        key=key,
        request={"op": "credit", **body.model_dump(mode="json")},
        operation=lambda call: money.request_credit(ctx, call, auth, body),
    )


@router.get(
    "/credit/requests/{operation_id}",
    response_model=OperationOut,
    tags=["credit"],
    responses={401: {}, 404: {}},
)
async def get_credit(operation_id: UUID, auth: Auth, ctx: Ctx) -> OperationOut:
    return operation_out(await money.refresh_operation(ctx, auth, operation_id))


# --- Security center ---------------------------------------------------------------------


@router.get(
    "/security/devices", response_model=reads.Devices, tags=["security"], responses={401: {}}
)
async def devices(auth: Auth, ctx: Ctx) -> reads.Devices:
    return await reads.devices(ctx, auth)


@router.get(
    "/security/logins", response_model=list[reads.LoginLine], tags=["security"], responses={401: {}}
)
async def recent_logins(auth: Auth, ctx: Ctx) -> list[reads.LoginLine]:
    return await reads.recent_logins(ctx, auth)


@router.get(
    "/security/pix-limits", response_model=PixLimits, tags=["security"], responses={401: {}}
)
async def pix_limits(auth: Auth, ctx: Ctx) -> PixLimits:
    return reads.limits(ctx)


# --- Demo (BANK_DEMO=true only) ----------------------------------------------------------


@router.get(
    "/demo",
    response_model=reads.DemoStatus,
    tags=["demo"],
    dependencies=[Depends(demo_only)],
    responses={404: {}},
)
async def demo_status(ctx: Ctx) -> reads.DemoStatus:
    return reads.demo_status(ctx)


@router.get(
    "/demo/events",
    response_model=list[reads.DemoEvent],
    tags=["demo"],
    dependencies=[Depends(demo_only)],
    responses={401: {}, 404: {}},
)
async def demo_events(auth: Auth, ctx: Ctx) -> list[reads.DemoEvent]:
    return await reads.demo_events(ctx, auth)
