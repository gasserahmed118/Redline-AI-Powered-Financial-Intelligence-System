import asyncio
from app.db_store import store as db_store
from app.config import get_settings
import os

async def test():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.db import SessionLocal
    from app.models.core import Run
    from sqlalchemy import select
    
    client = TestClient(create_app())
    
    # Create live run
    live_run = client.post("/runs", json={
        "name": "Live",
        "sample": False,
        "live": True,
        "ticker": "AAPL"
    }).json()
    print(f'Live run API response: mode={live_run.get("mode")}, status={live_run["status"]}')
    
    # Check database directly
    async with SessionLocal() as session:
        result = await session.execute(select(Run).where(Run.run_id == live_run["id"]))
        db_run = result.scalar_one_or_none()
        if db_run:
            print(f'DB live run: mode={db_run.mode}, status={db_run.status}')
            print(f'  run.mode attr: {getattr(db_run, "mode", "NOT FOUND")}')
            print(f'  run.__dict__: {db_run.__dict__}')
    
    # Now test get_run directly
    from app.db_store import store as db_store
    run_dict = await db_store.get_run(live_run["id"])
    print(f'db_store.get_run result: mode={run_dict.get("mode")}')

asyncio.run(test())