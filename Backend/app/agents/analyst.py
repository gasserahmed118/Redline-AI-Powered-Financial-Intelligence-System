try:
    from pydantic_ai import Agent  # noqa: F401
except Exception:
    Agent = None
from app.agents.fake_model import DeterministicFakeModel
class AnalystAgent:
    def __init__(self, model=None): self.model=model or DeterministicFakeModel()
    async def run(self, text:str, analyst_id:str="risk"): return await self.model.analyze(text, analyst_id)
