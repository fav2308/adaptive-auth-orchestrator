"""FastAPI application entrypoint."""

from fastapi import FastAPI

from orchestrator import __version__
from orchestrator.api import decisions, health
from orchestrator.api.errors import register_error_handlers
from orchestrator.application.decision_service import DecisionService
from orchestrator.bootstrap import build_decision_service
from orchestrator.config import get_settings


def create_app(decision_service: DecisionService | None = None) -> FastAPI:
    app = FastAPI(
        title="Adaptive Auth Orchestrator",
        version=__version__,
        description="Risk-based authentication orchestration with cost attribution per consumer.",
    )
    app.state.decision_service = decision_service or build_decision_service(get_settings())
    app.include_router(health.router)
    app.include_router(decisions.router)
    register_error_handlers(app)
    return app


app = create_app()
