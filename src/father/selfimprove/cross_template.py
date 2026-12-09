"""Cross-template learning + canary rollout + version conflict check (SI-4-v2 §3.3, §3.9)."""
from __future__ import annotations

import os
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import select

from src.models.father import (
    BotRegistry,
    CrossBotKBEntry,
    CrossTemplateBridge,
    CrossTemplateBridgeLog,
)

__all__ = ["build_template_bridges", "activate_bridge_canary", "promote_canary", "check_template_version_conflict"]

SIMILARITY_THRESHOLD = 0.85


def _get_sessionmaker(db_cfg):
    """Lazy import to allow monkeypatching in tests."""
    from src.database import get_sessionmaker
    return get_sessionmaker


def _similarity_threshold() -> float:
    return float(os.environ.get("CROSS_BOT_TEMPLATE_SIMILARITY", "0.85"))


def _canary_percentage() -> float:
    return float(os.environ.get("CROSS_BOT_CANARY_PROMOTE_AUTOMATIC", "0.1"))


def _rejection_max() -> float:
    return float(os.environ.get("CROSS_BOT_CANARY_REJECTION_MAX", "0.2"))


async def _get_template_bots(template: str, session) -> list[BotRegistry]:
    return (await session.execute(
        select(BotRegistry).where(
            BotRegistry.template == template,
            BotRegistry.is_active.is_(True),
            BotRegistry.cross_template_enabled.is_(True),
        )
    )).scalars().all()


async def _compute_similarity(template_a: str, template_b: str, session) -> float:
    """Compute similarity between two templates using KB question overlap."""
    # Get sample questions from both templates
    questions_a = (await session.execute(
        select(CrossBotKBEntry.question_text).where(
            CrossBotKBEntry.template == template_a,
        ).limit(100)
    )).scalars().all()
    questions_b = (await session.execute(
        select(CrossBotKBEntry.question_text).where(
            CrossBotKBEntry.template == template_b,
        ).limit(100)
    )).scalars().all()

    if not questions_a or not questions_b:
        return 0.0

    # Simple Jaccard similarity on word tokens
    def tokenize(q: str) -> set[str]:
        return set(q.lower().split())

    tokens_a = set().union(*[tokenize(q) for q in questions_a])
    tokens_b = set().union(*[tokenize(q) for q in questions_b])

    if not tokens_a or not tokens_b:
        return 0.0

    intersection = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return intersection / union if union > 0 else 0.0


def _get_sessionmaker(db_cfg):
    """Lazy import to allow monkeypatching in tests."""
    from src.database import get_sessionmaker
    return get_sessionmaker


async def build_template_bridges(db_cfg) -> list[int]:
    """Group templates by industry_category; compute similarity; create bridges."""
    sm = _get_sessionmaker(db_cfg)
    created = []
    async with sm() as session:
        # Get all active templates with industry_category
        templates = (await session.execute(
            select(BotRegistry.template, BotRegistry.industry_category).where(
                BotRegistry.is_active.is_(True),
                BotRegistry.cross_template_enabled.is_(True),
                BotRegistry.industry_category.isnot(None),
            ).distinct()
        )).all()

        # Group by industry_category
        by_category = defaultdict(list)
        for template, category in templates:
            by_category[category].append(template)

        threshold = _similarity_threshold()
        for category, templates_in_cat in by_category.items():
            if len(templates_in_cat) < 2:
                continue
            # Compare each pair
            for i, src in enumerate(templates_in_cat):
                for tgt in templates_in_cat[i+1:]:
                    sim = await _compute_similarity(src, tgt, session)
                    if sim >= threshold:
                        # Create bridge
                        bridge = CrossTemplateBridge(
                            source_template=src,
                            target_template=tgt,
                            industry_category=category,
                            similarity_score=sim,
                            status="paused",
                            canary_percentage=_canary_percentage(),
                        )
                        session.add(bridge)
                        created.append(1)
        await session.commit()
    return created


async def activate_bridge_canary(db_cfg, bridge_id) -> dict:
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        bridge = (await session.execute(
            select(CrossTemplateBridge).where(CrossTemplateBridge.id == bridge_id)
        )).scalar_one_or_none()
        if not bridge:
            raise ValueError(f"Bridge {bridge_id} not found")
        bridge.status = "canary"
        bridge.canary_active_at = datetime.now(timezone.utc)
        session.add(CrossTemplateBridgeLog(
            bridge_id=bridge_id, action="canary_started",
            source_template=bridge.source_template, target_template=bridge.target_template,
            source_template_version=bridge.source_template_version,
            target_template_version=bridge.target_template_version,
            log_metadata={"canary_percentage": bridge.canary_percentage},
            changed_by="system",
        ))
        await session.commit()
    return {"status": "canary", "bridge_id": bridge_id}


async def promote_canary(db_cfg, bridge_id) -> dict:
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        bridge = (await session.execute(
            select(CrossTemplateBridge).where(CrossTemplateBridge.id == bridge_id)
        )).scalar_one_or_none()
        if not bridge:
            raise ValueError(f"Bridge {bridge_id} not found")
        if bridge.status != "canary":
            return {"status": bridge.status, "error": "Not in canary"}

        # Check rejection rate from CrossBotReviewQueue
        from src.models.father import CrossBotReviewQueue
        reviews = (await session.execute(
            select(CrossBotReviewQueue).where(
                CrossBotReviewQueue.template == bridge.target_template,
                CrossBotReviewQueue.status.in_(["approved", "rejected"]),
            )
        )).scalars().all()
        if reviews:
            rejected = sum(1 for r in reviews if r.status == "rejected")
            rejection_rate = rejected / len(reviews)
            if rejection_rate > _rejection_max():
                return {"status": "canary", "error": f"Rejection rate {rejection_rate:.2f} exceeds max {_rejection_max()}"}

        bridge.status = "active"
        session.add(CrossTemplateBridgeLog(
            bridge_id=bridge_id, action="canary_full",
            source_template=bridge.source_template, target_template=bridge.target_template,
            source_template_version=bridge.source_template_version,
            target_template_version=bridge.target_template_version,
            changed_by="system",
        ))
        await session.commit()
    return {"status": "active", "bridge_id": bridge_id}


async def check_template_version_conflict(db_cfg, bridge_id) -> list[str]:
    sm = _get_sessionmaker(db_cfg)

    async with sm() as session:
        bridge = (await session.execute(
            select(CrossTemplateBridge).where(CrossTemplateBridge.id == bridge_id)
        )).scalar_one_or_none()
        if not bridge:
            return []

        # Get current template versions (from KB entries)
        src_version = (await session.execute(
            select(CrossBotKBEntry.source_template_version).where(
                CrossBotKBEntry.template == bridge.source_template,
            ).order_by(CrossBotKBEntry.id.desc()).limit(1)
        )).scalar()
        tgt_version = (await session.execute(
            select(CrossBotKBEntry.target_template_version).where(
                CrossBotKBEntry.template == bridge.target_template,
            ).order_by(CrossBotKBEntry.id.desc()).limit(1)
        )).scalar()

        conflicts_found = []
        if src_version and bridge.source_template_version != src_version:
            conflicts_found.append(f"source_version_mismatch: {bridge.source_template_version} != {src_version}")
        if tgt_version and bridge.target_template_version != tgt_version:
            conflicts_found.append(f"target_version_mismatch: {bridge.target_template_version} != {tgt_version}")

        if conflicts_found:
            for c in conflicts_found:
                session.add(CrossTemplateBridgeLog(
                    bridge_id=bridge.id, action="version_conflict",
                    source_template=bridge.source_template, target_template=bridge.target_template,
                    source_template_version=bridge.source_template_version,
                    target_template_version=bridge.target_template_version,
                    log_metadata={"conflict": c}, changed_by="system",
                ))
            await session.commit()
            return conflicts_found
    return []