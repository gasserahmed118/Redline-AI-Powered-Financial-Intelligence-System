import asyncio
from app.db_store import store

async def test():
    await store._ensure_initialized()
    companies = await store.list_companies()
    print(f"Companies: {len(companies)}")
    for c in companies:
        print(f"  {c['ticker']}: {c['name']} ({c['cik']})")
    
    contacts = await store.list_contacts()
    print(f"Contacts: {len(contacts)}")
    for c in contacts:
        print(f"  {c['email']}: {c['name']}")

asyncio.run(test())