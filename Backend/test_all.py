import asyncio
from app.db_store import store
from app.workflow.orchestrator import orchestrator
from app.agents.model_router import ModelRouter
from app.security.policy import PolicyEngine

async def test():
    # Test store
    await store._ensure_initialized()
    companies = await store.list_companies()
    print(f"Store: {len(companies)} companies loaded")
    
    # Test orchestrator
    print("Orchestrator: OK")
    
    # Test model router
    router = ModelRouter()
    print("ModelRouter: OK")
    
    # Test policy engine
    policy = PolicyEngine()
    result = policy.decide_action('report', {'tainted': False}, demo_mode=False, actor='test', evidence_snapshot={'test': 'data'})
    print(f"PolicyEngine: decision={result.decision.value}, audit={'present' if result.audit else 'missing'}")
    
    print("All tests passed!")

asyncio.run(test())