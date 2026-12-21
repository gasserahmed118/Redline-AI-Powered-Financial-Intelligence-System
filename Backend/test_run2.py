import asyncio
from app.workflow.orchestrator import Orchestrator
from app.config import get_settings
import os

async def test():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    orch = Orchestrator()
    run = await orch.start_run('Test run', sample=True, live=False)
    print(f'Initial run status: {run["status"]}')
    print(f'Run ID: {run["id"]}')
    
    # Wait a bit and check again
    await asyncio.sleep(2)
    
    from app.db_store import store
    run2 = await store.get_run(run["id"])
    print(f'After 2s run status: {run2["status"]}')
    if run2.get("error"):
        print(f'Error: {run2["error"]}')
    if run2.get("failedStage"):
        print(f'Failed stage: {run2["failedStage"]}')
    print(f'Timeline: {run2.get("timeline", [])}')

asyncio.run(test())