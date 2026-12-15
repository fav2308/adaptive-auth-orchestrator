"""FastAPI application entrypoint."""

from fastapi import FastAPI

from orchestrator import __version__
from orchestrator.api import health

app = FastAPI(
    title="Adaptive Auth Orchestrator",
    version=__version__,
    description="Risk-based authentication orchestration with cost attribution per consumer.",
)
app.include_router(health.router)
