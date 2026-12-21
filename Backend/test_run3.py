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
    
    # Check the run in the store directly
    from app.db_store import store as db_store
    run2 = await db_store.get_run(run["id"])
    print(f'DB run status: {run2["status"]}')
    print(f'DB run timeline: {run2.get("timeline", [])}')
    print(f'DB run events: {run2.get("events", [])}')
    if run2.get("error"):
        print(f'Error: {run2["error"]}')
    if run2.get("failedStage"):
        print(f'Failed stage: {run2["failedStage"]}')

asyncio.run(test())