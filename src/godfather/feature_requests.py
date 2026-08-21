from __future__ import annotations

from sqlalchemy import func, select

from src.database import DatabaseConfig, get_sessionmaker
from src.models.godfather import FeatureRequestLog


async def get_pending_feature_requests(
    db_cfg: DatabaseConfig,
    implemented: bool | None = None,
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        query = select(FeatureRequestLog).order_by(FeatureRequestLog.created_at.desc())
        if implemented is not None:
            query = query.where(FeatureRequestLog.is_implemented == implemented)
        result = await session.execute(query)
        items = result.scalars().all()

    return [
        {
            "id": item.id,
            "father_id": item.father_bot_id,
            "child_id": item.child_bot_id,
            "request_type": item.request_type,
            "description": item.description,
            "is_implemented": item.is_implemented,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }
        for item in items
    ]


async def mark_feature_implemented(
    db_cfg: DatabaseConfig,
    feature_id: int,
    implemented: bool = True,
) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FeatureRequestLog).where(FeatureRequestLog.id == feature_id)
        )
        feature = result.scalar_one_or_none()
        if not feature:
            return {"success": False, "error": f"Feature request #{feature_id} not found"}

        feature.is_implemented = implemented
        await session.commit()

    return {
        "success": True,
        "feature_id": feature_id,
        "is_implemented": implemented,
    }


async def get_all_features(
    db_cfg: DatabaseConfig,
    implemented_filter: bool | None = None,
) -> list[dict]:
    return await get_pending_feature_requests(db_cfg, implemented=implemented_filter)


async def get_cross_category_analytics(db_cfg: DatabaseConfig) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        numerator = await session.execute(
            select(
                FeatureRequestLog.template,
                FeatureRequestLog.request_type,
                func.count(func.distinct(FeatureRequestLog.child_bot_id)),
                func.max(FeatureRequestLog.description),
            )
            .where(FeatureRequestLog.is_implemented.is_(False))
            .where(FeatureRequestLog.template != "")
            .group_by(FeatureRequestLog.template, FeatureRequestLog.request_type)
        )
        denominator = await session.execute(
            select(
                FeatureRequestLog.template,
                func.count(func.distinct(FeatureRequestLog.child_bot_id)),
            )
            .where(FeatureRequestLog.template != "")
            .group_by(FeatureRequestLog.template)
        )

    totals: dict[str, int] = {
        row[0]: int(row[1] or 0) for row in denominator.all()
    }

    categories: dict[str, list] = {}
    suggestions: list = []
    for template, request_type, bots, sample_description in numerator.all():
        if not template:
            continue
        bots_int = int(bots or 0)
        total = totals.get(template, 0)
        pct = round(bots_int / total * 100) if total else 0
        categories.setdefault(template, []).append(
            {
                "request_type": request_type,
                "bots": bots_int,
                "total": total,
                "pct": pct,
                "sample_description": sample_description or "",
            }
        )
        if total and bots_int / total >= 0.5:
            suggestions.append(
                {
                    "template": template,
                    "request_type": request_type,
                    "bots": bots_int,
                    "total": total,
                }
            )

    category_list = [
        {
            "template": template,
            "total_bots": totals.get(template, 0),
            "requests": sorted(
                requests, key=lambda r: (-r["bots"], r["request_type"])
            ),
        }
        for template, requests in sorted(categories.items())
    ]
    suggestions.sort(key=lambda s: (-s["bots"], s["template"], s["request_type"]))

    return {"categories": category_list, "suggestions": suggestions}


async def mark_all_features_implemented(db_cfg: DatabaseConfig) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FeatureRequestLog).where(FeatureRequestLog.is_implemented.is_(False))
        )
        features = result.scalars().all()
        for f in features:
            f.is_implemented = True
        await session.commit()
    return {"success": True, "count": len(features)}
