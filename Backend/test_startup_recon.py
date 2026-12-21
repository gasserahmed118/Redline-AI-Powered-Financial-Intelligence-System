import asyncio
from app.db_store import store as db_store
from app.workflow.orchestrator import Orchestrator
from app.config import get_settings
import os

async def test_startup_reconciliation():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    # Manually create a stale run in the database
    await db_store._ensure_initialized()
    from app.db import SessionLocal
    from app.models.core import Run
    from datetime import UTC, datetime
    
    async with SessionLocal() as session:
        run = Run(
            run_id="run-stale-test",
            status="running",
            brief_text="Stale test run",
            watchlist_snapshot={"companies": []},
            plan={},
            timeline=[],
            mode="live",
            model_resolved=None,
            error=None,
            idempotency_key="idem-stale-test",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(run)
        await session.commit()
        print(f'Created stale run: {run.run_id}')
    
    # Now simulate application startup with lifespan handler
    from app.main import lifespan
    from fastapi import FastAPI
    
    app = FastAPI(lifespan=lifespan)
    # Manually trigger lifespan startup
    async with lifespan(app):
        pass
    
    # Check if stale run was reconciled
    run = await db_store.get_run("run-stale-test")
    print(f'After reconciliation: {run["id"]}, status: {run["status"]}, error: {run.get("error")}')
    
    if run["status"] == "failed" and "reconciled" in run.get("error", ""):
        print("SUCCESS: Stale run was reconciled!")
    else:
        print("FAIL: Stale run was not reconciled")

asyncio.run(test_startup_reconciliation())