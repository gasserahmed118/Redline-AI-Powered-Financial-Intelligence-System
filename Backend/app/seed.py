import asyncio
from sqlalchemy import select
from app.db import SessionLocal
from app.models.core import Company, Contact, WatchlistItem
SEED=[("AAPL","0000320193","Apple Inc.","Technology"),("MSFT","0000789019","Microsoft Corporation","Technology"),("NVDA","0001045810","NVIDIA Corporation","Semiconductors")]
async def main():
    async with SessionLocal() as s:
        for ticker,cik,name,sector in SEED:
            existing=await s.scalar(select(Company).where(Company.ticker==ticker))
            if not existing:
                c=Company(ticker=ticker,cik=cik,name=name,sector=sector); s.add(c); await s.flush(); s.add(WatchlistItem(company_id=c.id,active=True,notes="demo watchlist"))
        for email,name in [("analyst@example.com","Demo Analyst"),("approver@example.com","Demo Approver")]:
            if not await s.scalar(select(Contact).where(Contact.email==email)): s.add(Contact(email=email,name=name,allowlisted=True))
        await s.commit()
if __name__=="__main__": asyncio.run(main())
