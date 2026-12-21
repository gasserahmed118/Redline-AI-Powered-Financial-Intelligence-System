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
    client = TestClient(create_app())
    
    # Create live run
    live_run = client.post("/runs", json={
        "name": "Live",
        "sample": False,
        "live": True,
        "ticker": "AAPL"
    }).json()
    print(f'Live run: {live_run["id"]}, mode: {live_run.get("mode")}, status: {live_run["status"]}')
    
    # Create sample run  
    sample_run = client.post("/runs", json={
        "name": "Sample",
        "sample": True,
        "live": False,
        "ticker": "AAPL"
    }).json()
    print(f'Sample run: {sample_run["id"]}, mode: {sample_run.get("mode")}, status: {sample_run["status"]}')
    
    # Add briefings with claims
    await db_store.put_briefing(
        live_run["id"],
        {"claims": [{"badges": [{"state": "xbrl_verified", "count": 2}]}]},
    )
    await db_store.put_briefing(
        sample_run["id"],
        {"claims": [{"badges": [{"state": "source_supported", "count": 5}]}]},
    )
    
    dash = await db_store.dashboard()
    print(f'verifiedClaimsLive: {dash["verifiedClaimsLive"]}')
    print(f'verifiedClaimsSample: {dash["verifiedClaimsSample"]}')
    print(f'liveRuns: {dash["liveRuns"]}')
    print(f'sampleRuns: {dash["sampleRuns"]}')

asyncio.run(test())