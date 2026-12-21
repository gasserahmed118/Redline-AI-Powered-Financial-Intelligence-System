try:
    from pydantic_ai import Agent  # noqa: F401
except Exception:
    Agent = None
from app.agents.fake_model import DeterministicFakeModel
class EditorAgent:
    def __init__(self, model=None): self.model=model or DeterministicFakeModel()
    async def run(self, findings): return await self.model.edit(findings)
