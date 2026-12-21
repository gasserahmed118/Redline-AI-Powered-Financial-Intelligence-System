try:
    from pydantic_ai import Agent  # noqa: F401
except Exception:
    Agent = None
from app.agents.fake_model import DeterministicFakeModel
class PlannerAgent:
    def __init__(self, model=None): self.model=model or DeterministicFakeModel()
    async def run(self, brief:str): return await self.model.plan(brief)
