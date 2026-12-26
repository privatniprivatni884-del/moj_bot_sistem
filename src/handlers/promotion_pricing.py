"""Promotion pricing: aktivne akcije + obračun promo cene.

(debt-sweep Task 7b: izdvojeno iz promotion.py — kućno size pravilo ≤400.
promotion.py RE-EXPORT-uje sva tri imena (potrošači: test_promotion.py i
booking_core._resolve_promo_price uvoze ih iz src.handlers.promotion).
Potpisi/tijela NEPROMIJENJENI — behavior-preserving.)
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.models.child import Promotion, PromotionService

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


async def _get_active_promotions(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    on_date: date | None = None,
) -> list[Promotion]:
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


def _compute_promo_price(price: float, discount_type: str, discount_value: float) -> float:
    if discount_type == "percent":
        return round(price * (1 - discount_value / 100.0), 2)
    if discount_type == "amount":
        return max(0.0, round(price - discount_value, 2))
    if discount_type == "fixed_price":
        return round(discount_value, 2)
    return price


async def _get_promo_price_for_service(
    sm,
    owner_id: int,
    service_id: int,
    service_price: float,
    on_date: date | None = None,
) -> float | None:
    if not sm:
        return None
    promos = await _get_active_promotions(sm, owner_id, on_date=on_date)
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
    return _compute_promo_price(service_price, promo.discount_type, promo.discount_value)
