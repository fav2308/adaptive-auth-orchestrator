"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from orchestrator import __version__
from orchestrator.api import decisions, health
from orchestrator.api.errors import register_error_handlers
from orchestrator.application.decision_service import DecisionService
from orchestrator.bootstrap import decision_runtime
from orchestrator.config import get_settings


def create_app(decision_service: DecisionService | None = None) -> FastAPI:
    """Create the app. Without an injected service, backends open in the lifespan."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if decision_service is not None:
            app.state.decision_service = decision_service
            yield
            return
        async with decision_runtime(get_settings()) as service:
            app.state.decision_service = service
            yield

    app = FastAPI(
        title="Adaptive Auth Orchestrator",
        version=__version__,
        description="Risk-based authentication orchestration with cost attribution per consumer.",
        lifespan=lifespan,
    )
    if decision_service is not None:
        app.state.decision_service = decision_service
    app.include_router(health.router)
    app.include_router(decisions.router)
    register_error_handlers(app)
    return app


app = create_app()
