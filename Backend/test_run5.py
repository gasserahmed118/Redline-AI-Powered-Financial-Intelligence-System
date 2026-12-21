import asyncio
from app.workflow.orchestrator import Orchestrator
from app.config import get_settings
import os

async def test():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    orch = Orchestrator()
    
    # Monkey-patch to add debug output
    original_execute = orch.execute
    
    async def debug_execute(run_id):
        print(f'>>> execute called for {run_id}')
        try:
            result = await original_execute(run_id)
            print(f'<<< execute completed for {run_id}, status: {result["status"]}')
            return result
        except Exception as e:
            print(f'!!! execute failed for {run_id}: {e}')
            import traceback
            traceback.print_exc()
            raise
    
    orch.execute = debug_execute
    
    run = await orch.start_run('Test run', sample=True, live=False)
    print(f'Initial run status: {run["status"]}')
    print(f'Run ID: {run["id"]}')
    
    from app.db_store import store as db_store
    run2 = await db_store.get_run(run["id"])
    print(f'DB run status: {run2["status"]}')
    print(f'DB run timeline: {run2.get("timeline", [])}')
    print(f'DB run events: {run2.get("events", [])}')
    if run2.get("error"):
        print(f'Error: {run2["error"]}')
    if run2.get("failedStage"):
        print(f'Failed stage: {run2["failedStage"]}')
    
    # Check approvals
    approvals = await db_store.list_approvals(pending_only=True)
    print(f'Approvals: {approvals}')
    
    # Check briefing
    briefing = await db_store.get_briefing(run["id"])
    print(f'Briefing: {briefing}')

asyncio.run(test())