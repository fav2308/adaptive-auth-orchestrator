"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from orchestrator import __version__
from orchestrator.api import challenges, decisions, health, inspect, ops, showback
from orchestrator.api.errors import register_error_handlers
from orchestrator.bootstrap import Runtime, app_runtime
from orchestrator.config import check_inspect, get_settings


def _bind(app: FastAPI, runtime: Runtime) -> None:
    app.state.decision_service = runtime.decisions
    app.state.identity = runtime.identity
    app.state.search = runtime.search
    app.state.challenge_service = runtime.challenges
    app.state.authenticator = runtime.authenticator
    app.state.operator_authenticator = runtime.operators
    app.state.finops = runtime.finops
    app.state.review_desk = runtime.review_desk
    app.state.explorer = runtime.explorer
    app.state.overview = runtime.overview
    app.state.policies = runtime.decisions.policies
    app.state.inspection = runtime.inspection
    app.state.showback = runtime.showback
    app.state.explanation_service = runtime.explanations
    app.state.review_status = runtime.reviews


def create_app(runtime: Runtime | None = None, *, inspect_enabled: bool | None = None) -> FastAPI:
    """Create the app. Without an injected runtime, backends open in the lifespan.

    The inspection page has no authentication: it is mounted only when enabled, and never in
    production (``InspectForbiddenError``).
    """
    settings = get_settings()
    if inspect_enabled is None:
        inspect_enabled = settings.inspect_enabled
    check_inspect(settings.environment, inspect_enabled)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if runtime is not None:
            _bind(app, runtime)
            yield
            return
        async with app_runtime(get_settings()) as built:
            _bind(app, built)
            yield

    app = FastAPI(
        title="Adaptive Auth Orchestrator",
        version=__version__,
        description="Risk-based authentication orchestration with cost attribution per consumer.",
        lifespan=lifespan,
    )
    if runtime is not None:
        _bind(app, runtime)
    app.include_router(health.router)
    app.include_router(decisions.router)
    app.include_router(challenges.router)
    app.include_router(showback.router)
    app.include_router(ops.router)
    if inspect_enabled:
        app.include_router(inspect.router)
    register_error_handlers(app)
    return app


app = create_app()
