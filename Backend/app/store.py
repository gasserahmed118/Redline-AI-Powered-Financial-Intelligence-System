"""Synchronous wrapper around the async DbStore for test compatibility."""

from __future__ import annotations

import asyncio
from typing import Any

from app.db_store import store as _db_store


class _SyncWrapper:
    def __init__(self) -> None:
        self._db = _db_store

    def _run(self, coro):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        else:
            # If we're already in an event loop, we can't use asyncio.run
            # This shouldn't happen in tests but handle it gracefully
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future = pool.submit(asyncio.run, coro)
                return future.result()

    def snapshot_watchlist(self) -> list[dict[str, Any]]:
        return self._run(self._db.snapshot_watchlist())

    def list_companies(self) -> list[dict[str, Any]]:
        return self._run(self._db.list_companies())

    def find_company_by_ticker(self, ticker: str) -> dict[str, Any] | None:
        return self._run(self._db.find_company_by_ticker(ticker))

    def add_company(self, ticker: str, cik: str, name: str) -> dict[str, Any]:
        return self._run(self._db.add_company(ticker, cik, name))

    def remove_company(self, company_id: str) -> bool:
        return self._run(self._db.remove_company(company_id))

    def list_contacts(self) -> list[dict[str, Any]]:
        return self._run(self._db.list_contacts())

    def add_contact(self, name: str, email: str, organization: str, *, role: str = "", department: str = "") -> dict[str, Any]:
        return self._run(self._db.add_contact(name, email, organization, role=role, department=department))

    def remove_contact(self, contact_id: str) -> bool:
        return self._run(self._db.remove_contact(contact_id))

    def allowlisted_emails(self) -> set[str]:
        return self._run(self._db.allowlisted_emails())

    def contact_by_email(self, email: str) -> dict[str, Any] | None:
        return self._run(self._db.contact_by_email(email))

    def put_run(self, run: dict[str, Any]) -> None:
        return self._run(self._db.put_run(run))

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self._run(self._db.get_run(run_id))

    def list_runs(self) -> list[dict[str, Any]]:
        return self._run(self._db.list_runs())

    def update_run(self, run_id: str, **fields: Any) -> dict[str, Any] | None:
        return self._run(self._db.update_run(run_id, **fields))

    def put_briefing(self, run_id: str, briefing: dict[str, Any]) -> None:
        return self._run(self._db.put_briefing(run_id, briefing))

    def get_briefing(self, run_id: str) -> dict[str, Any] | None:
        return self._run(self._db.get_briefing(run_id))

    def put_approval(self, approval: dict[str, Any]) -> None:
        return self._run(self._db.put_approval(approval))

    def list_approvals(self, pending_only: bool = True) -> list[dict[str, Any]]:
        return self._run(self._db.list_approvals(pending_only))

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        return self._run(self._db.get_approval(approval_id))

    def update_approval(self, approval_id: str, **fields: Any) -> dict[str, Any] | None:
        return self._run(self._db.update_approval(approval_id, **fields))

    def update_run(self, run_id: str, **fields: Any) -> dict[str, Any] | None:
        return self._run(self._db.update_run(run_id, **fields))

    def add_action(self, action: dict[str, Any]) -> None:
        return self._run(self._db.add_action(action))

    def add_activity(self, action: dict[str, Any]) -> None:
        return self._run(self._db.add_activity(action))

    def list_actions(self) -> list[dict[str, Any]]:
        return self._run(self._db.list_actions())

    def dashboard(self) -> dict[str, Any]:
        return self._run(self._db.dashboard())


store = _SyncWrapper()

# Backward compatibility
AppStore = _SyncWrapper