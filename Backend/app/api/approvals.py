from fastapi import APIRouter, HTTPException
router=APIRouter(prefix="/api/approvals", tags=["approvals"])
_store=[]
@router.get("")
async def list_items(): return _store
@router.post("")
async def create_item(item:dict):
    item.setdefault("id", len(_store)+1)
    item.setdefault("status", "pending")
    _store.append(item)
    return item
def _get(action_id:int)->dict:
    for item in _store:
        if item.get("id") == action_id:
            return item
    raise HTTPException(404, "approval not found")
@router.post("/{action_id}/approve")
async def approve(action_id:int, payload:dict|None=None):
    item=_get(action_id); item["status"]="approved"; item["approver"]=(payload or {}).get("approver"); return item
@router.post("/{action_id}/reject")
async def reject(action_id:int, payload:dict|None=None):
    item=_get(action_id); item["status"]="rejected"; item["reason"]=(payload or {}).get("reason"); return item
@router.patch("/{action_id}")
async def edit(action_id:int, patch:dict):
    item=_get(action_id); item.update(patch); return item
