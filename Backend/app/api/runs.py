from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.workflow.orchestrator import orchestrator
router=APIRouter(prefix="/api/runs", tags=["runs"])
class RunCreate(BaseModel):
    brief_text:str=""
    watchlist_snapshot:dict={}
@router.post("")
async def create_run(payload:RunCreate):
    r=await orchestrator.create_run(payload.brief_text,payload.watchlist_snapshot); return r.__dict__
@router.get("")
async def list_runs(): return [r.__dict__ for r in orchestrator.list()]
@router.get("/{run_id}")
async def get_run(run_id:int):
    r=orchestrator.get(run_id)
    if not r: raise HTTPException(404,"run not found")
    return r.__dict__
@router.get("/{run_id}/timeline")
async def timeline(run_id:int):
    r=orchestrator.get(run_id)
    if not r: raise HTTPException(404,"run not found")
    return {"events":r.events}
@router.post("/{run_id}/cancel")
async def cancel(run_id:int): return {"cancelled":orchestrator.cancel(run_id)}
