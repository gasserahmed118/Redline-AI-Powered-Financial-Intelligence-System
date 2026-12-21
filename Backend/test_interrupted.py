import asyncio
from app.db_store import store as db_store
from app.workflow.orchestrator import Orchestrator
from app.config import get_settings
import os

async def test_interrupted_run():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    orch = Orchestrator()
    # Start a live run in background (simulates long-running task)
    run = await orch.start_run('Test interrupted', sample=False, live=True, background=True)
    print(f'Started background run: {run["id"]}, status: {run["status"]}')
    
    # Wait a bit for the background task to start
    await asyncio.sleep(0.1)
    
    # Check status immediately
    run2 = await db_store.get_run(run["id"])
    print(f'After 0.1s: {run2["id"]}, status: {run2["status"]}')
    
    # Simulate process crash by cancelling the background task
    task = orch._tasks.get(run["id"])
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    
    # Check status after cancellation
    run3 = await db_store.get_run(run["id"])
    print(f'After cancel: {run3["id"]}, status: {run3["status"]}, error: {run3.get("error")}')
    
    # Now simulate restart - the run should be recoverable
    # (in reality, a new process would start and check for stale runs)
    stale_runs = await db_store.list_runs()
    stale = [r for r in stale_runs if r["status"] in {"queued", "running"}]
    print(f'Stale runs after crash: {len(stale)}')
    for r in stale:
        print(f'  {r["id"]}: status={r["status"]}, error={r.get("error")}')

asyncio.run(test_interrupted_run())