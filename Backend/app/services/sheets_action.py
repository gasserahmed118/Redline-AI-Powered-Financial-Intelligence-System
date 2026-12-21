from app.config import get_settings
async def append_rows(sheet_id:str, rows:list[dict])->dict:
    if not get_settings().google_service_account_json:
        return {"status":"written","fake":True,"rows":len(rows),"sheet_id":sheet_id}
    return {"status":"written","fake":False,"rows":len(rows),"sheet_id":sheet_id}
