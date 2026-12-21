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
    from app.models.core import Run, BriefingClaim
    from sqlalchemy import select
    
    client = TestClient(create_app())
    
    # Create live run
    live_run = client.post("/runs", json={
        "name": "Live",
        "sample": False,
        "live": True,
        "ticker": "AAPL"
    }).json()
    print(f'Live run: {live_run["id"]}, mode: {live_run.get("mode")}')
    
    # Create sample run  
    sample_run = client.post("/runs", json={
        "name": "Sample",
        "sample": True,
        "live": False,
        "ticker": "AAPL"
    }).json()
    print(f'Sample run: {sample_run["id"]}, mode: {sample_run.get("mode")}')
    
    # Add briefings with claims
    await db_store.put_briefing(
        live_run["id"],
        {"claims": [{"badges": [{"state": "xbrl_verified", "count": 2}]}]},
    )
    await db_store.put_briefing(
        sample_run["id"],
        {"claims": [{"badges": [{"state": "source_supported", "count": 5}]}]},
    )
    
    # Check database directly
    async with SessionLocal() as session:
        # Check runs
        result = await session.execute(select(Run))
        runs = result.scalars().all()
        for r in runs:
            print(f'Run: {r.run_id}, mode={r.mode}, status={r.status}')
        
        # Check briefing claims
        for r in runs:
            claims_result = await session.execute(
                select(BriefingClaim).where(BriefingClaim.run_id == r.id)
            )
            claims = claims_result.scalars().all()
            print(f'Run {r.run_id} (mode={r.mode}): {len(claims)} claims')
            for c in claims:
                print(f'  Claim: numeric_state={c.numeric_state}, text={c.text[:50]}')
    
    dash = await db_store.dashboard()
    print(f'verifiedClaimsLive: {dash["verifiedClaimsLive"]}')
    print(f'verifiedClaimsSample: {dash["verifiedClaimsSample"]}')
    print(f'liveRuns: {dash["liveRuns"]}')
    print(f'sampleRuns: {dash["sampleRuns"]}')

asyncio.run(test())