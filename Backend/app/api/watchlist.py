from fastapi import APIRouter
router=APIRouter(prefix="/api/watchlist", tags=["watchlist"])
_store=[]
@router.get("")
async def list_items(): return _store
@router.post("")
async def create_item(item:dict): _store.append(item); return item
