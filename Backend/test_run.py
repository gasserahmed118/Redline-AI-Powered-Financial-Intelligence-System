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
    print(f'Run status: {run["status"]}')
    print(f'Run ID: {run["id"]}')

asyncio.run(test())