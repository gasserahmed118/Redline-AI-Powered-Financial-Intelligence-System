from fastapi import APIRouter
router=APIRouter(prefix="/api/documents", tags=["documents"])
@router.get("/{document_id}")
async def document(document_id:int): return {"id":document_id}
@router.get("/{document_id}/sections")
async def sections(document_id:int): return {"document_id":document_id,"sections":[]}
@router.get("/{document_id}/evidence")
async def evidence(document_id:int): return {"document_id":document_id,"evidence":[]}
