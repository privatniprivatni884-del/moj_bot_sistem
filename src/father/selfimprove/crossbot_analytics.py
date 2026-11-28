"""Daily analytics aggregation for cross-bot system (SI-4-v2 §3.5)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import case, func, select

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

            # Quality gate counts
            qg = (await session.execute(
                select(
                    func.count().label("total"),
                    func.sum(
                        case((CrossBotQualityGate.status == "auto_propagate", 1), else_=0)
                    ).label("auto"),
                    func.sum(
                        case((CrossBotQualityGate.status == "review", 1), else_=0)
                    ).label("review"),
                    func.sum(
                        case((CrossBotQualityGate.status == "failed", 1), else_=0)
                    ).label("failed"),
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
                    func.sum(
                        case((CrossBotReviewQueue.status == "approved", 1), else_=0)
                    ).label("approved"),
                    func.sum(
                        case((CrossBotReviewQueue.status == "rejected", 1), else_=0)
                    ).label("rejected"),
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
                    func.sum(
                        case((CrossBotConflict.resolution == "auto", 1), else_=0)
                    ).label("auto"),
                    func.sum(
                        case((CrossBotConflict.resolution == "manual", 1), else_=0)
                    ).label("manual"),
                ).where(
                    CrossBotConflict.template == template,
                    CrossBotConflict.created_at >= start,
                    CrossBotConflict.created_at <= end,
                )
            )).first()

            # Missing service counts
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

            # Avg confidence (from review queue)
            avg_conf = (await session.execute(
                select(func.avg(CrossBotReviewQueue.confidence)).where(
                    CrossBotReviewQueue.template == template,
                    CrossBotReviewQueue.created_at >= start,
                    CrossBotReviewQueue.created_at <= end,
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

            # Upsert analytics row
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

            # NOTE: Many of these fields don't exist on CrossBotAnalyticsDaily model yet.
            # They need to be added via migration. Using setattr with type ignores for now.
            setattr(row, "patterns_mined", 0)  # type: ignore[attr-defined]
            setattr(row, "kb_propagated", qg.total if qg else 0)  # type: ignore[attr-defined]
            setattr(row, "kb_auto_propagated", qg.auto if qg else 0)  # type: ignore[attr-defined]
            setattr(row, "kb_reviewed", rq.total if rq else 0)  # type: ignore[attr-defined]
            setattr(row, "kb_approved", rq.approved if rq else 0)  # type: ignore[attr-defined]
            setattr(row, "kb_rejected", rq.rejected if rq else 0)  # type: ignore[attr-defined]
            row.conflicts_detected = cf.total if cf else 0
            setattr(row, "conflicts_auto_resolved", cf.auto if cf else 0)  # type: ignore[attr-defined]
            setattr(row, "conflicts_manual", cf.manual if cf else 0)  # type: ignore[attr-defined]
            setattr(row, "missing_services_detected", ms or 0)  # type: ignore[attr-defined]
            setattr(row, "missing_services_propagated", ms_prop or 0)  # type: ignore[attr-defined]
            setattr(row, "avg_propagation_latency_hours", None)  # type: ignore[attr-defined]
            row.avg_confidence = avg_conf
            row.cross_template_bridges = 0
            setattr(row, "cost_llm_tokens", cost_total[0] if cost_total and cost_total[0] else 0)  # type: ignore[attr-defined]
            setattr(row, "cost_llm_usd", cost_total[1] if cost_total and cost_total[1] else 0.0)  # type: ignore[attr-defined]
            setattr(row, "cost_auto_llm_tokens", cost_auto[0] if cost_auto and cost_auto[0] else 0)  # type: ignore[attr-defined]
            setattr(row, "cost_auto_llm_usd", cost_auto[1] if cost_auto and cost_auto[1] else 0.0)  # type: ignore[attr-defined]
            setattr(row, "ab_experiments_running", 0)  # type: ignore[attr-defined]

            await session.commit()
