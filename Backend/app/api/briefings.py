from fastapi import APIRouter, HTTPException
from app.workflow.orchestrator import orchestrator
router=APIRouter(prefix="/api/briefings", tags=["briefings"])
@router.get("/{run_id}")
async def briefing(run_id:int):
    r=orchestrator.get(run_id)
    if not r: raise HTTPException(404,"run not found")
    return {"run_id":run_id,"markdown":r.brief_text}
