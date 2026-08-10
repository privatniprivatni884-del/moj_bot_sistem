from __future__ import annotations

from sqlalchemy import select

from src.models.child import Owner


async def get_owner_is_worker(sm, owner_id: int) -> bool:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.id == owner_id))
        owner = result.scalar_one_or_none()
        return bool(owner.is_worker) if owner else False


async def set_owner_is_worker(sm, owner_id: int, value: bool) -> None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.id == owner_id))
        owner = result.scalar_one_or_none()
        if not owner:
            return
        owner.is_worker = value
        await session.commit()
