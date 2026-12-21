import asyncio
from app.db_store import store as db_store
from app.config import get_settings
import os

async def test():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    from app.workflow.orchestrator import Orchestrator
    orch = Orchestrator()
    run = await orch.start_run('Test run', sample=True, live=False)
    print(f'Run status: {run["status"]}')
    print(f'Run ID: {run["id"]}')
    
    # Check approvals via db_store directly
    approvals = await db_store.list_approvals(pending_only=True)
    print(f'Direct db_store approvals: {approvals}')
    
    # Check briefing
    briefing = await db_store.get_briefing(run["id"])
    print(f'Briefing: {briefing}')

asyncio.run(test())