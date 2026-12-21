import asyncio
from app.db_store import store as db_store
from app.workflow.orchestrator import Orchestrator
from app.config import get_settings
import os

async def test_reconciliation():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    orch = Orchestrator()
    run = await orch.start_run('Test reconciliation', sample=True, live=False)
    print(f'Started run: {run["id"]}, status: {run["status"]}')
    
    # Simulate crash by not waiting for completion
    # In real scenario, process would die here
    
    # On restart, check if run can be recovered
    run2 = await db_store.get_run(run['id'])
    print(f'After restart: {run2["id"]}, status: {run2["status"]}')
    
    # The run should be in a recoverable state (queued/running/failed)
    # not stuck in 'running' forever

asyncio.run(test_reconciliation())