try:
    from pydantic_ai import Agent  # noqa: F401
except Exception:
    Agent = None
from app.agents.fake_model import DeterministicFakeModel
class CriticAgent:
    def __init__(self, model=None): self.model=model or DeterministicFakeModel()
    async def run(self, claims): return await self.model.critique(claims)
