import asyncio
from app.db_store import store as db_store
from app.config import get_settings
import os

async def test():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    from app.workflow.orchestrator import Orchestrator
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.db import SessionLocal
    from app.models.core import Run
    from sqlalchemy import select
    
    client = TestClient(create_app())
    run = client.post("/runs", json={"name": "Guided demo", "sample": True, "live": False}).json()
    print(f'Run: {run["id"]}, status: {run["status"]}, conflicts: {run.get("conflicts", "NOT SET")}')
    
    # Update conflicts via db_store directly
    result = await db_store.update_run(run["id"], conflicts=1)
    print(f'Update result: {result["id"]}, conflicts: {result.get("conflicts", "NOT SET")}')
    
    # Check database directly
    async with SessionLocal() as session:
        result = await session.execute(select(Run).where(Run.run_id == run["id"]))
        db_run = result.scalar_one_or_none()
        if db_run:
            print(f'DB run: {db_run.run_id}, conflicts attr: {db_run.conflicts}, type: {type(db_run.conflicts)}')
            print(f'  All attrs: {[attr for attr in dir(db_run) if not attr.startswith("_")]}')
        else:
            print('DB run not found')
    
    # Get run again
    run2 = await db_store.get_run(run["id"])
    print(f'Get run: {run2["id"]}, conflicts: {run2.get("conflicts", "NOT SET")}')

asyncio.run(test())