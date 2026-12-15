"""Liveness/readiness endpoints."""

from fastapi import APIRouter

from orchestrator import __version__
from orchestrator.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    settings = get_settings()
    return {"status": "ok", "version": __version__, "environment": settings.environment}
