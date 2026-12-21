import asyncio
from app.db_store import store as db_store
from app.config import get_settings
import os

async def test():
    get_settings.cache_clear()
    os.environ['MODEL_MODE'] = 'fake'
    get_settings.cache_clear()
    
    from app.workflow.orchestrator import Orchestrator
    from fastapi.testclient import TestClient
    from app.main import create_app
    
    client = TestClient(create_app())
    
    # Create run
    response = client.post("/runs", json={"name": "Guided demo"})
    run = response.json()
    print(f'Run: {run["id"]}, status: {run["status"]}')
    
    # Get approvals
    approvals_response = client.get("/approvals")
    approvals = approvals_response.json()
    approval = next(a for a in approvals if a["runId"] == run["id"])
    print(f'Approval: {approval["id"]}')
    
    # Get actions before
    actions_before = client.get("/actions").json()
    print(f'Actions before: {len(actions_before)}')
    
    # Approve
    approve_response = client.post(f"/approvals/{approval['id']}/approve")
    action = approve_response.json()
    print(f'Approve action: {action["id"]}')
    
    # Get actions after
    actions_after = client.get("/actions").json()
    print(f'Actions after: {len(actions_after)}')
    
    # Check if action is in list
    found = any(a["id"] == action["id"] for a in actions_after)
    print(f'Action found: {found}')
    
    # Print all action IDs
    for a in actions_after:
        print(f'  {a["id"]}: {a.get("actionType")} {a.get("status")}')

asyncio.run(test())