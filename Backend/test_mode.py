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
        from sqlalchemy import select
        result = await session.execute(select(Run).where(Run.run_id == live_run["id"]))
        db_run = result.scalar_one_or_none()
        if db_run:
            print(f'DB live run: mode={db_run.mode}, status={db_run.status}')
    
    # Create sample run  
    sample_run = client.post("/runs", json={
        "name": "Sample",
        "sample": True,
        "live": False,
        "ticker": "AAPL"
    }).json()
    print(f'Sample run API response: mode={sample_run.get("mode")}, status={sample_run["status"]}')
    
    async with SessionLocal() as session:
        result = await session.execute(select(Run).where(Run.run_id == sample_run["id"]))
        db_run = result.scalar_one_or_none()
        if db_run:
            print(f'DB sample run: mode={db_run.mode}, status={db_run.status}')

asyncio.run(test())