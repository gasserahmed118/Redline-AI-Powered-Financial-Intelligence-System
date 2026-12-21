from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.contract import router as contract_router
from app.config import get_settings
from app.observability.otel import configure_otel
from app.db_store import store as db_store
from app.workflow.orchestrator import Orchestrator


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: reconcile any stale runs left in queued/running state
    await db_store._ensure_initialized()
    orch = Orchestrator()
    stale_runs = await db_store.list_runs()
    stale = [r for r in stale_runs if r["status"] in {"queued", "running"}]
    for r in stale:
        run_id = r["id"]
        # Mark as failed with reconciliation note
        await db_store.update_run(run_id, status="failed", error="reconciled: process terminated unexpectedly")
        # Also cancel any background task if it exists
        task = orch._tasks.get(run_id)
        if task and not task.done():
            task.cancel()
    yield
    # Shutdown: cancel any running background tasks
    for task in orch._tasks.values():
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


def create_app() -> FastAPI:
    settings = get_settings()
    configure_otel()
    app = FastAPI(
        title="Redline Backend",
        version="0.1.0",
        description="Evidence-grade SEC filing and Federal Register change intelligence",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(contract_router)
    # Also expose under /api for compatibility
    app.include_router(contract_router, prefix="/api")
    return app


app = create_app()
