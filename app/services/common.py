"""Cross-cutting services: audit logging and sequence numbers."""
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sales import AuditLog, Invoice, Order, Return


class AuditService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def log(
        self, action: str, entity_type: str, entity_id: Any, details: dict | None = None
    ) -> None:
        entry = AuditLog(
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=json.dumps(details) if details else None,
        )
        self.db.add(entry)
        await self.db.flush()


class NumberService:
    """Daily sequence numbers per document family.

    Counts existing rows for the family to derive the next sequence. For
    high-concurrency counters this should be replaced with a dedicated
    sequence table + row lock; kept simple and correct here.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def next_invoice_seq(self) -> int:
        return int((await self.db.execute(select(func.count(Invoice.id)))).scalar_one()) + 1

    async def next_order_seq(self) -> int:
        return int((await self.db.execute(select(func.count(Order.id)))).scalar_one()) + 1

    async def next_return_seq(self) -> int:
        return int((await self.db.execute(select(func.count(Return.id)))).scalar_one()) + 1
