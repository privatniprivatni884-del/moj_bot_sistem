"""Daily analytics aggregation for cross-bot system (SI-4-v2 §3.5)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func, select, Integer

from src.database import get_sessionmaker
from src.father.selfimprove.missing_service_detector import (
    MissingServiceCandidate as MissingServiceCandidateModel,
)
from src.models.father import (
    AiCostLog,
    BotRegistry,
    CrossBotAnalyticsDaily,
    CrossBotConflict,
    CrossBotQualityGate,
    CrossBotReviewQueue,
)

__all__ = ["compute_daily_analytics"]


async def compute_daily_analytics(db_cfg, target_date: date) -> None:
    """Compute and upsert daily analytics per template."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get active templates
        templates = (await session.execute(
            select(BotRegistry.template).where(
                BotRegistry.is_active.is_(True),
            ).distinct()
        )).scalars().all()

        for template in templates:
            # Compute metrics for this template & date
            start = datetime.combine(target_date, datetime.min.time(), tzinfo=timezone.utc)
            end = datetime.combine(target_date, datetime.max.time(), tzinfo=timezone.utc)

            # Quality gate counts - use 'status' field (not 'gate_status')
            qg = (await session.execute(
                select(
                    func.count().label("total"),
                    func.sum(func.cast(CrossBotQualityGate.status == "auto_propagate", Integer)).label("auto"),
                    func.sum(func.cast(CrossBotQualityGate.status == "review", Integer)).label("review"),
                    func.sum(func.cast(CrossBotQualityGate.status == "failed", Integer)).label("failed"),
                ).where(
                    CrossBotQualityGate.template == template,
                    CrossBotQualityGate.evaluated_at >= start,
                    CrossBotQualityGate.evaluated_at <= end,
                )
            )).first()

            # Review queue counts
            rq = (await session.execute(
                select(
                    func.count().label("total"),
                    func.sum(func.cast(CrossBotReviewQueue.status == "approved", Integer)).label("approved"),
                    func.sum(func.cast(CrossBotReviewQueue.status == "rejected", Integer)).label("rejected"),
                ).where(
                    CrossBotReviewQueue.template == template,
                    CrossBotReviewQueue.created_at >= start,
                    CrossBotReviewQueue.created_at <= end,
                )
            )).first()

            # Conflict counts
            cf = (await session.execute(
                select(
                    func.count().label("total"),
                    func.sum(func.cast(CrossBotConflict.resolution == "auto", Integer)).label("auto"),
                    func.sum(func.cast(CrossBotConflict.resolution == "manual", Integer)).label("manual"),
                ).where(
                    CrossBotConflict.template == template,
                    CrossBotConflict.created_at >= start,
                    CrossBotConflict.created_at <= end,
                )
            )).first()

            # Missing service counts - use 'created_at' (not 'detected_at')
            ms = (await session.execute(
                select(func.count()).where(
                    MissingServiceCandidateModel.template == template,
                    MissingServiceCandidateModel.created_at >= start,
                    MissingServiceCandidateModel.created_at <= end,
                )
            )).scalar()

            ms_prop = (await session.execute(
                select(func.count()).where(
                    MissingServiceCandidateModel.template == template,
                    MissingServiceCandidateModel.status == "propagated",
                    MissingServiceCandidateModel.created_at >= start,
                    MissingServiceCandidateModel.created_at <= end,
                )
            )).scalar()

            # Avg confidence (use score from quality gate)
            avg_conf = (await session.execute(
                select(func.avg(CrossBotQualityGate.score)).where(
                    CrossBotQualityGate.template == template,
                    CrossBotQualityGate.evaluated_at >= start,
                    CrossBotQualityGate.evaluated_at <= end,
                )
            )).scalar()

            # Cost aggregation: cross-bot system calls
            cost_total = (await session.execute(
                select(
                    func.sum(AiCostLog.input_tokens + AiCostLog.output_tokens),
                    func.sum(AiCostLog.cost),
                ).where(
                    AiCostLog.bot_id.like("crossbot:%"),
                    AiCostLog.created_at >= start,
                    AiCostLog.created_at <= end,
                )
            )).first()

            cost_auto = (await session.execute(
                select(
                    func.sum(AiCostLog.input_tokens + AiCostLog.output_tokens),
                    func.sum(AiCostLog.cost),
                ).where(
                    AiCostLog.bot_id.like("crossbot:%"),
                    AiCostLog.agent_role.in_(["crossbot_quality_gate", "crossbot_ml_conflict"]),
                    AiCostLog.created_at >= start,
                    AiCostLog.created_at <= end,
                )
            )).first()

            # Upsert analytics row - use correct model field names
            existing = (await session.execute(
                select(CrossBotAnalyticsDaily).where(
                    CrossBotAnalyticsDaily.template == template,
                    CrossBotAnalyticsDaily.date == target_date,
                )
            )).scalar_one_or_none()

            if existing:
                row = existing
            else:
                row = CrossBotAnalyticsDaily(template=template, date=target_date)
                session.add(row)

            # Map to actual model fields: total_kb_entries, propagated_entries, conflicts_resolved
            row.total_kb_entries = qg.total if qg else 0
            row.propagated_entries = qg.auto if qg else 0
            row.conflicts_detected = cf.total if cf else 0
            row.conflicts_resolved = cf.auto if cf else 0
            row.avg_confidence = avg_conf
            row.cross_template_bridges = 0

            await session.commit()
