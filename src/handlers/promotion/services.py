from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.models.child import Owner, Promotion, PromotionService, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


async def get_active_promotions(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    on_date: date | None = None,
) -> list[Promotion]:
    """Get active promotions for an owner on a specific date."""
    if not sm:
        return []
    day = on_date or date.today()
    async with sm() as session:
        result = await session.execute(
            select(Promotion)
            .where(
                Promotion.owner_id == owner_id,
                Promotion.is_active.is_(True),
                Promotion.start_date <= day,
                Promotion.end_date >= day,
            )
            .order_by(Promotion.end_date)
        )
        return list(result.scalars().all())


def compute_promo_price(price: float, discount_type: str, discount_value: float) -> float:
    """Compute promotional price based on discount type and value."""
    if discount_type == "percent":
        return round(price * (1 - discount_value / 100.0), 2)
    if discount_type == "amount":
        return max(0.0, round(price - discount_value, 2))
    if discount_type == "fixed_price":
        return round(discount_value, 2)
    return price


async def get_promo_price_for_service(
    sm: async_sessionmaker[AsyncSession] | None,
    owner_id: int,
    service_id: int,
    service_price: float,
    on_date: date | None = None,
) -> float | None:
    """Get promotional price for a specific service if any active promotion applies."""
    if not sm:
        return None
    promos = await get_active_promotions(sm, owner_id, on_date=on_date)
    if not promos:
        return None
    async with sm() as session:
        promo_ids = [p.id for p in promos]
        result = await session.execute(
            select(PromotionService.promotion_id).where(
                PromotionService.promotion_id.in_(promo_ids),
                PromotionService.service_id == service_id,
            )
        )
        matched_ids = {row[0] for row in result.all()}
    if not matched_ids:
        return None
    promo = next(p for p in promos if p.id in matched_ids)
    return compute_promo_price(service_price, promo.discount_type, promo.discount_value)


async def get_owner_db_id(
    sm: async_sessionmaker[AsyncSession], owner_tg_id: int
) -> int | None:
    """Get database ID for owner by Telegram ID."""
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


async def get_owner_and_services(
    sm: async_sessionmaker[AsyncSession],
    bot_id: str,
    owner_tg_id: int,
) -> tuple[Owner | None, list[Service]]:
    """Get owner and their active services for promotion creation."""
    from src.config import load_config

    cfg = load_config(bot_id)
    async with sm() as session:
        owner_result = await session.execute(
            select(Owner).where(Owner.telegram_id == owner_tg_id)
        )
        owner_obj = owner_result.scalar_one_or_none()
        if not owner_obj:
            return None, []
        services_result = await session.execute(
            select(Service).where(Service.owner_id == owner_obj.id, Service.is_active)
        )
        services = services_result.scalars().all()
        return owner_obj, list(services)


async def save_promotion(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    title: str,
    start_date: date,
    end_date: date,
    discount_type: str,
    discount_value: float,
    service_ids: list[int],
) -> Promotion:
    """Save a new promotion with associated services."""
    async with sm() as session:
        promo = Promotion(
            owner_id=owner_id,
            title=title,
            description="",
            start_date=start_date,
            end_date=end_date,
            discount_type=discount_type,
            discount_value=float(discount_value),
            is_active=True,
        )
        session.add(promo)
        await session.flush()
        for svc_id in service_ids:
            session.add(PromotionService(promotion_id=promo.id, service_id=svc_id))
        await session.commit()
        await session.refresh(promo)
    return promo


async def delete_promotion(
    sm: async_sessionmaker[AsyncSession],
    promo_id: int,
    owner_id: int,
) -> bool:
    """Delete a promotion and its service associations. Returns True if deleted."""
    async with sm() as session:
        result = await session.execute(
            select(Promotion).where(Promotion.id == promo_id, Promotion.owner_id == owner_id)
        )
        promo = result.scalar_one_or_none()
        if not promo:
            return False
        await session.execute(
            PromotionService.__table__.delete().where(PromotionService.promotion_id == promo.id)
        )
        await session.delete(promo)
        await session.commit()
    return True


async def list_promotions(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
) -> list[Promotion]:
    """List all promotions for an owner."""
    async with sm() as session:
        result = await session.execute(
            select(Promotion).where(Promotion.owner_id == owner_id).order_by(Promotion.start_date)
        )
        return list(result.scalars().all())