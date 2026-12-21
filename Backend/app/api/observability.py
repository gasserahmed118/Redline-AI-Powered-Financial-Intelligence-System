from fastapi import APIRouter
from app.workflow.orchestrator import orchestrator
router=APIRouter(prefix="/api/observability", tags=["observability"])
@router.get("/summary")
async def summary(): return {"runs":len(orchestrator.list()),"status_counts":{s:sum(1 for r in orchestrator.list() if r.status==s) for s in {"queued","running","awaiting_approval","succeeded","failed","cancelled"}}}
