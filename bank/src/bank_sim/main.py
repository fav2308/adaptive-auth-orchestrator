"""The bank's FastAPI app: ``uvicorn --factory bank_sim.main:create_app``."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from bank_sim.adapters.memory_store import MemoryStore
from bank_sim.adapters.orchestrator_http import HttpOrchestrator
from bank_sim.api import errors
from bank_sim.api.routes import router
from bank_sim.application.core import BankContext, make_hasher
from bank_sim.application.seed import seed_rows
from bank_sim.config import Settings, get_settings
from bank_sim.domain.synthetic import IDENTITY_POOL
from bank_sim.ports.orchestrator import Orchestrator
from bank_sim.ports.store import BankStore


async def memory_store(settings: Settings) -> MemoryStore:
    """An in-memory store with the 5 SYNTHETIC customers and the identity pool."""
    store = MemoryStore(IDENTITY_POOL)
    hasher = make_hasher(settings)
    for customer, opening in seed_rows(lambda p: str(hasher.hash(p))):
        await store.seed_customer(customer, opening)
    return store


def create_app(
    settings: Settings | None = None,
    *,
    store: BankStore | None = None,
    orchestrator: Orchestrator | None = None,
) -> FastAPI:
    """The app; tests pass a store and an orchestrator, the service builds them from env."""
    settings = settings or get_settings()
    settings.check()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client: httpx.AsyncClient | None = None
        engine_close = None
        chosen_store = store
        chosen_orchestrator = orchestrator
        if chosen_store is None:
            if settings.database_url:
                from bank_sim.adapters.postgres_store import PostgresStore

                pg = PostgresStore.from_url(settings.database_url)
                chosen_store, engine_close = pg, pg.close
            else:
                chosen_store = await memory_store(settings)
        if chosen_orchestrator is None:
            client = httpx.AsyncClient(
                base_url=settings.aao_base_url, timeout=settings.aao_timeout_s
            )
            chosen_orchestrator = HttpOrchestrator(client, settings.aao_api_key.get_secret_value())
        app.state.ctx = BankContext(
            settings=settings, store=chosen_store, orchestrator=chosen_orchestrator
        )
        try:
            yield
        finally:
            if client is not None:
                await client.aclose()
            if engine_close is not None:
                await engine_close()

    app = FastAPI(
        title="Orla bank (simulated)",
        version="0.1.0",
        description="SYNTHETIC bank backend of the Orla app (ADR-0052). Consumer `bank-app` of "
        "the adaptive auth orchestrator. No real data.",
        lifespan=lifespan,
    )
    errors.install(app)
    app.include_router(router)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "demo": "on" if settings.demo else "off"}

    return app
