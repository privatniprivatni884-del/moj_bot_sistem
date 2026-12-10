"""Cross-template experiment lifecycle hooks (SI-5 v2-4 §3.3, §5, §11.2, §11.3)."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import func, select

from src.father.selfimprove.cross_template import activate_bridge_canary
from src.models.father import (
    CrossBotExperimentEntry,
    CrossBotKBEntry,
    CrossTemplateBridge,
    CrossTemplateBridgeLog,
)

logger = logging.getLogger(__name__)


def _get_sessionmaker(db_cfg):
    """Lazy import to allow monkeypatching in tests."""
    from src.database import get_sessionmaker
    return get_sessionmaker(db_cfg)

# Backward compatibility for tests
get_sessionmaker = _get_sessionmaker


async def _has_capacity(bridge) -> bool:
    return bridge.current_experiments < bridge.max_concurrent_experiments


async def start_experiment_with_bridges(db_cfg, exp_id: int) -> None:
    """Activate bridge canary when experiment starts (spec §5.1)."""
    from src.models.father import Experiment
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
                CrossTemplateBridge.status.in_(["paused", "canary"]),
            )
        )
        for bridge in bridges.scalars().all():
            if not await _has_capacity(bridge):
                logger.warning(f"Bridge {bridge.id} at capacity; skipping canary for exp {exp_id}")
                continue
            bridge.canary_percentage = exp.traffic_allocation.get("canary", bridge.canary_percentage)
            await activate_bridge_canary(db_cfg, bridge.id)
            bridge.ab_experiments_running += 1
            bridge.current_experiments += 1
            session.add(bridge)
        await session.commit()


async def pause_experiment_with_bridges(db_cfg, exp_id: int) -> None:
    """Pause bridge canary with in-flight drain (spec §11.2)."""
    from src.models.father import Experiment
    sm = _get_sessionmaker(db_cfg)
    bridge_ids = []
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
                CrossTemplateBridge.status.in_(["canary", "active"]),
            )
        )
        for bridge in bridges.scalars().all():
            bridge.status = "draining"
            bridge.ab_experiments_running = max(0, bridge.ab_experiments_running - 1)
            bridge.current_experiments = max(0, bridge.current_experiments - 1)
            bridge_ids.append(bridge.id)
            session.add(bridge)
        await session.commit()

    for bridge_id in bridge_ids:
        await _drain_bridge_in_flight(bridge_id, db_cfg)

    async with sm() as session:
        for bridge_id in bridge_ids:
            bridge = await session.get(CrossTemplateBridge, bridge_id)
            if bridge and bridge.status == "draining":
                # Only pause bridge if no more experiments running
                if bridge.current_experiments == 0:
                    bridge.status = "paused"
                else:
                    bridge.status = "canary"
                session.add(bridge)
        await session.commit()


async def _drain_bridge_in_flight(bridge_id: int, db_cfg, timeout_seconds: int = 30) -> None:
    """Wait for in-flight canary requests to complete (spec §11.2)."""
    sm = _get_sessionmaker(db_cfg)
    start = asyncio.get_event_loop().time()
    while True:
        async with sm() as session:
            in_flight = await session.scalar(
                select(func.count(CrossBotExperimentEntry.id)).where(
                    CrossBotExperimentEntry.bridge_id == bridge_id,
                    CrossBotExperimentEntry.outcome_status.is_(None),
                )
            )
            if in_flight == 0:
                return
        await asyncio.sleep(0.5)
        if asyncio.get_event_loop().time() - start > timeout_seconds:
            logger.warning(f"Bridge {bridge_id} drain timeout after {timeout_seconds}s")
            return


async def resume_experiment_with_bridges(db_cfg, exp_id: int) -> None:
    """Resume bridge canary from paused/drained state (spec §11.2)."""
    from src.models.father import Experiment
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
                CrossTemplateBridge.status.in_(["paused", "canary"]),
            )
        )
        for bridge in bridges.scalars().all():
            bridge.status = "canary"
            bridge.ab_experiments_running += 1
            bridge.current_experiments += 1
            session.add(bridge)
        await session.commit()


async def propagate_winning_variant(db_cfg, exp_id: int, winner_variant_id: int) -> None:
    """Propagate winning variant to target templates via bridges (spec §3.3)."""
    from src.models.father import Experiment, ExperimentVariant
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return

        winner = await session.get(ExperimentVariant, winner_variant_id)
        if not winner:
            return

        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.status.in_(["active", "canary"]),
                CrossTemplateBridge.target_template.in_(exp.target_templates or []),
            )
        )
        for bridge in bridges.scalars().all():
            await _propagate_variant_to_target(
                db_cfg=db_cfg,
                bridge=bridge,
                variant_name=winner.name,
                variant_config=winner.config,
                source_template=exp.template,
                exp_id=exp_id,
                winner_variant_id=winner.id,
            )
            bridge.last_propagated_at = datetime.now(timezone.utc)
            bridge.ab_experiments_running = max(0, bridge.ab_experiments_running - 1)
            bridge.current_experiments = max(0, bridge.current_experiments - 1)
            # After propagation, pause bridge only if no more experiments
            if bridge.current_experiments == 0:
                bridge.status = "paused"
            session.add(bridge)
        await session.commit()


async def conclude_experiment_with_bridges(db_cfg, exp_id: int, winner_variant_id: int) -> None:
    """Propagate winner and conclude bridges (spec §5.2)."""
    await propagate_winning_variant(db_cfg, exp_id, winner_variant_id)


async def _propagate_variant_to_target(
    db_cfg, bridge, variant_name: str, variant_config: dict, source_template: str, exp_id: int, winner_variant_id: int
) -> None:
    """Create/update a CrossBotKBEntry in target template with winning variant (spec §3.3)."""
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        now = datetime.now(timezone.utc)
        existing = await session.scalar(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.template == bridge.target_template,
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
            ).limit(1)
        )
        if existing:
            existing.answer_text = variant_config.get("answer", existing.answer_text)
            existing.propagation_active = True
            existing.updated_at = now
            entry = existing
        else:
            entry = CrossBotKBEntry(
                template=bridge.target_template,
                question_hash=f"ct-exp-{exp_id}-{variant_name}",
                question_text=f"Cross-template variant {variant_name} (exp {exp_id})",
                answer_text=variant_config.get("answer", variant_name),
                intent="cross_template_bridge",
                language="sr",
                source_bot_id=bridge.source_template,
                template_version=bridge.target_template_version,
                cross_template_source=True,
                propagation_active=True,
                experiment_id=exp_id,
                source_template_version=bridge.source_template_version,
                target_template_version=bridge.target_template_version,
                confidence=bridge.similarity_score,
            )
            session.add(entry)
        await session.flush()
        session.add(CrossBotExperimentEntry(
            experiment_id=exp_id,
            crossbot_kb_entry_id=entry.id,
            variant_id=winner_variant_id,
            bridge_id=bridge.id,
            template=bridge.target_template,
            assignment_type="propagated",
            bucket=f"v{exp_id}:{variant_name}",
            propagated_at=now,
        ))
        await session.commit()


async def conclude_experiment_with_bridges(db_cfg, exp_id: int, winner_variant_id: int) -> None:
    """Propagate winner and conclude bridges (spec §5.2)."""
    await propagate_winning_variant(db_cfg, exp_id, winner_variant_id)


async def _propagate_variant_to_target(
    db_cfg, bridge, variant_name: str, variant_config: dict, source_template: str, exp_id: int, winner_variant_id: int
) -> None:
    """Create/update a CrossBotKBEntry in target template with winning variant (spec §3.3)."""
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        now = datetime.now(timezone.utc)
        existing = await session.scalar(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.template == bridge.target_template,
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
            ).limit(1)
        )
        if existing:
            existing.answer_text = variant_config.get("answer", existing.answer_text)
            existing.propagation_active = True
            existing.updated_at = now
            entry = existing
        else:
            entry = CrossBotKBEntry(
                template=bridge.target_template,
                question_hash=f"ct-exp-{exp_id}-{variant_name}",
                question_text=f"Cross-template variant {variant_name} (exp {exp_id})",
                answer_text=variant_config.get("answer", variant_name),
                intent="cross_template_bridge",
                language="sr",
                source_bot_id=bridge.source_template,
                template_version=bridge.target_template_version,
                cross_template_source=True,
                propagation_active=True,
                experiment_id=exp_id,
                source_template_version=bridge.source_template_version,
                target_template_version=bridge.target_template_version,
                confidence=bridge.similarity_score,
            )
            session.add(entry)
        await session.flush()
        session.add(CrossBotExperimentEntry(
            experiment_id=exp_id,
            crossbot_kb_entry_id=entry.id,
            variant_id=winner_variant_id,
            bridge_id=bridge.id,
            template=bridge.target_template,
            assignment_type="propagated",
            bucket=f"v{exp_id}:{variant_name}",
            propagated_at=now,
        ))
        await session.commit()


async def conclude_experiment_with_bridges(db_cfg, exp_id: int, winner_variant_id: int) -> None:
    """Propagate winner and conclude bridges (spec §5.2)."""
    await propagate_winning_variant(db_cfg, exp_id, winner_variant_id)


async def _propagate_variant_to_target(
    db_cfg, bridge, variant_name: str, variant_config: dict, source_template: str, exp_id: int, winner_variant_id: int
) -> None:
    """Create/update a CrossBotKBEntry in target template with winning variant (spec §3.3)."""
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        now = datetime.now(timezone.utc)
        existing = await session.scalar(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.template == bridge.target_template,
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
            ).limit(1)
        )
        if existing:
            existing.answer_text = variant_config.get("answer", existing.answer_text)
            existing.propagation_active = True
            existing.updated_at = now
            entry = existing
        else:
            entry = CrossBotKBEntry(
                template=bridge.target_template,
                question_hash=f"ct-exp-{exp_id}-{variant_name}",
                question_text=f"Cross-template variant {variant_name} (exp {exp_id})",
                answer_text=variant_config.get("answer", variant_name),
                intent="cross_template_bridge",
                language="sr",
                source_bot_id=bridge.source_template,
                template_version=bridge.target_template_version,
                cross_template_source=True,
                propagation_active=True,
                experiment_id=exp_id,
                source_template_version=bridge.source_template_version,
                target_template_version=bridge.target_template_version,
                confidence=bridge.similarity_score,
            )
            session.add(entry)
        await session.flush()
        session.add(CrossBotExperimentEntry(
            experiment_id=exp_id,
            crossbot_kb_entry_id=entry.id,
            variant_id=winner_variant_id,
            bridge_id=bridge.id,
            template=bridge.target_template,
            assignment_type="propagated",
            bucket=f"v{exp_id}:{variant_name}",
            propagated_at=now,
        ))
        await session.commit()


async def retract_propagated_variant(
    db_cfg, exp_id: int, bridge_id: int, reason: str = "manual_retract"
) -> dict:
    """Retract propagated variant from target template (spec §11.3)."""
    from src.models.father import Experiment
    sm = _get_sessionmaker(db_cfg)
    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        if not bridge:
            raise ValueError(f"Bridge {bridge_id} not found")
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            raise ValueError("Experiment not cross-template enabled")

        propagated = await session.execute(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.template == bridge.target_template,
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
                CrossBotKBEntry.propagation_active.is_(True),
            )
        )

        retracted_count = 0
        for entry in propagated.scalars().all():
            entry.propagation_active = False
            entry.confidence_breakdown = {
                **(entry.confidence_breakdown or {}),
                "retracted_at": datetime.now(timezone.utc).isoformat(),
                "retraction_reason": reason,
                "retracted_by": "system",
            }
            retracted_count += 1

        session.add(CrossTemplateBridgeLog(
            bridge_id=bridge_id,
            action="variant_retracted",
            source_template=bridge.source_template,
            target_template=bridge.target_template,
            log_metadata={"reason": reason, "retracted_count": retracted_count},
            changed_by="system",
        ))
        await session.commit()

        return {
            "status": "retracted",
            "bridge_id": bridge_id,
            "target_template": bridge.target_template,
            "retracted_count": retracted_count,
        }
