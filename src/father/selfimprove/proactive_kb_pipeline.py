"""Proactive KB queue: enqueue and cron processing pipeline."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.kb_retry import (
    _get_max_retry_count,
    classify_error,
    log_dead_letter,
    next_retry_delta,
    should_retry,
)
from src.father.selfimprove.normalize import normalize_for_counter
from src.father.selfimprove.proactive_kb_generation import (
    _get_business_context,
    generate_answer_result,
    strategy_for_item,
)
from src.father.selfimprove.proactive_kb_support import (
    _env_bool,
    _get_auto_threshold,
    _get_eligible_intents,
    _get_kb_validity_days,
    _get_owner_by_bot_id,
    _get_queue_ttl_days,
    _get_review_threshold,
    _get_threshold,
    _quality_gates_enabled,
    find_similar_kb,
    merge_fields,
)
from src.father.selfimprove.quality_gates import QualityGateResult, run_quality_gates
from src.father.selfimprove.review_ops import _get_bot_config
from src.models.child import KnowledgeBase
from src.models.father import FATHER_SCHEMA, KBQualityGateLog, ProactiveKBQueue

logger = logging.getLogger(__name__)


async def enqueue_proactive_kb(
    bot_id: str, question: str, intent: str, language: str, count: int, db_cfg: DatabaseConfig,
    skip_duplicate_check: bool = False, template: str | None = None,
) -> None:
    """Enqueue item for proactive KB processing."""
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return
    if count < _get_threshold():
        return
    if intent not in _get_eligible_intents():
        return

    normalized = normalize_for_counter(question, intent, language)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        if not skip_duplicate_check:
            owner = await _get_owner_by_bot_id(bot_id, session)
            if owner:
                existing = (await session.execute(
                    select(KnowledgeBase).where(
                        KnowledgeBase.owner_id == owner.id,
                        func.lower(KnowledgeBase.question) == question.lower(),
                        KnowledgeBase.answered,
                    )
                )).scalar_one_or_none()
                if existing:
                    logger.info("Skipping proactive KB: already exists for %s", bot_id)
                    return

        engine = session.bind
        dialect_name = "sqlite"
        if hasattr(engine, 'sync_engine'):
            dialect_name = engine.sync_engine.dialect.name
        elif hasattr(engine, 'dialect'):
            dialect_name = engine.dialect.name
        elif hasattr(engine, 'url'):
            dialect_name = engine.url.get_dialect().name if hasattr(engine.url, 'get_dialect') else "sqlite"

        if dialect_name == "sqlite":
            stmt = sqlite_insert(ProactiveKBQueue).values(
                bot_id=bot_id,
                question_text=question,
                normalized_question=normalized,
                intent=intent,
                language=language,
                occurrence_count=count,
                status="pending",
                template=template,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["bot_id", "normalized_question", "intent", "language"],
                set_={"occurrence_count": count, "status": "pending"},
            )
            await session.execute(stmt)
        else:
            pg_stmt = pg_insert(ProactiveKBQueue).values(
                bot_id=bot_id,
                question_text=question,
                normalized_question=normalized,
                intent=intent,
                language=language,
                occurrence_count=count,
                status="pending",
                template=template,
            )
            pg_stmt = pg_stmt.on_conflict_do_update(
                index_elements=["bot_id", "normalized_question", "intent", "language"],
                set_={"occurrence_count": count, "status": "pending"},
            )
            await session.execute(pg_stmt)

        await session.commit()
        logger.info("Enqueued proactive KB for %s: %s (count=%d)", bot_id, question, count)


async def process_proactive_kb_queue(batch_limit: int = 100, db_cfg: DatabaseConfig | None = None) -> dict:
    """Process pending proactive KB queue items with quality gates."""
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return {"processed": 0, "created": 0, "skipped_duplicate": 0, "failed": 0, "skipped_existing_kb": 0, "to_review": 0, "reused": 0}

    if db_cfg is None:
        from src.config import load_config
        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host, port=default_cfg.database.port,
            user=default_cfg.database.user, password=default_cfg.database.password,
            database=default_cfg.database.database, db_schema=FATHER_SCHEMA,
        )

    stats = {"processed": 0, "created": 0, "skipped_duplicate": 0, "failed": 0, "skipped_existing_kb": 0, "to_review": 0, "reused": 0}
    gates_on = _quality_gates_enabled()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        now_utc = datetime.now(timezone.utc)
        items = (await session.execute(
            select(ProactiveKBQueue)
            .where(ProactiveKBQueue.status.in_(["pending", "failed"]))
            .where(or_(ProactiveKBQueue.next_retry_at.is_(None), ProactiveKBQueue.next_retry_at <= now_utc))
            .order_by(ProactiveKBQueue.created_at)
            .limit(batch_limit)
        )).scalars().all()

        for item in items:
            item.status = "processing"
            await session.commit()

            bot_cfg = await _get_bot_config(item.bot_id, session)
            bot_cfg = dict(bot_cfg or {})
            if not bot_cfg:
                item.status = "pending"
                await session.commit()
                continue

            try:
                # Duplicate exact match short-circuit
                owner = await _get_owner_by_bot_id(item.bot_id, session)
                if owner:
                    existing = (await session.execute(
                        select(KnowledgeBase).where(
                            KnowledgeBase.owner_id == owner.id,
                            func.lower(KnowledgeBase.question) == item.question_text.lower(),
                            KnowledgeBase.answered,
                        )
                    )).scalar_one_or_none()
                    if existing:
                        item.status = "done"
                        stats["skipped_existing_kb"] += 1
                        await session.commit()
                        stats["processed"] += 1
                        continue

                # KB cache reuse (gates on)
                if gates_on:
                    reused = await find_similar_kb(item.bot_id, item.question_text, item.intent, session)
                    if reused and reused.answered:
                        reused.last_verified_at = datetime.now(timezone.utc)
                        reused.valid_until = datetime.now(timezone.utc) + timedelta(days=_get_kb_validity_days())
                        await session.commit()
                        item.status = "auto_written"
                        item.confidence = reused.confidence or 0.95
                        stats["reused"] += 1
                        await session.commit()
                        stats["processed"] += 1
                        continue

                # Generate answer
                context = await _get_business_context(item.bot_id)
                strategy = strategy_for_item(item)
                answer_result = await generate_answer_result(item.question_text, item.intent, context, strategy)

                if not gates_on:
                    # legacy behavior
                    answer = answer_result.answer if answer_result else None
                    answered = bool(answer)
                    owner = await _get_owner_by_bot_id(item.bot_id, session)
                    if owner and answered:
                        session.add(KnowledgeBase(
                            owner_id=owner.id, question=item.question_text,
                            answer=answer or "", answered=True, proactive_source=True,
                        ))
                        await session.commit()
                    item.status = "done"
                    item.processed_at = datetime.now(timezone.utc)
                    await session.commit()
                    stats["created"] += 1 if answered else 0
                    stats["processed"] += 1
                    continue

                # Quality gate path
                confidence = answer_result.confidence if answer_result else 0.0
                answer_text = (answer_result.answer if answer_result else None) or ""

                # Run quality gates
                kb_entries = None
                owner = await _get_owner_by_bot_id(item.bot_id, session)
                if owner:
                    kb_entries = list((await session.execute(
                        select(KnowledgeBase).where(
                            KnowledgeBase.owner_id == owner.id,
                            KnowledgeBase.answered.is_(True),
                        )
                    )).scalars().all())

                gate_results = run_quality_gates(answer_text, item.intent, kb_entries)
                overall_gate = gate_results["overall"]
                gate_score = 1.0 if overall_gate == QualityGateResult.PASS else (0.5 if overall_gate == QualityGateResult.PARTIAL else 0.0)

                # Store quality gate results on queue item
                import json
                item.quality_gate_result = json.dumps(gate_results)
                item.quality_gate_score = gate_score

                # Log individual gate results
                for gate_name, gate_result in gate_results.items():
                    if gate_name == "overall":
                        continue
                    session.add(KBQualityGateLog(
                        queue_entry_id=item.id,
                        gate_name=gate_name,
                        gate_version="1.0",
                        input_data={"answer_text": answer_text, "intent": item.intent},
                        result=gate_result.value if hasattr(gate_result, 'value') else gate_result,
                        score=None,
                        threshold=None,
                        details={},
                    ))

                auto = _get_auto_threshold()
                review_threshold = _get_review_threshold()

                # Apply gate logic combined with confidence
                if overall_gate == QualityGateResult.PASS and confidence >= auto:
                    # auto-write (with merge if partial)
                    if answer_result.metadata.get("partial_fields"):
                        existing = await find_similar_kb(item.bot_id, item.question_text, item.intent, session)
                        if existing:
                            complete = await merge_fields(session, existing, answer_result)
                            if not complete:
                                item.status = "review"
                                item.confidence = confidence
                                item.generated_answer = answer_result.answer
                                await session.commit()
                                stats["to_review"] += 1
                                stats["processed"] += 1
                                continue
                            item.status = "auto_written"
                            item.confidence = confidence
                            await session.commit()
                            stats["reused"] += 1
                        else:
                            owner = await _get_owner_by_bot_id(item.bot_id, session)
                            if owner:
                                session.add(KnowledgeBase(
                                    owner_id=owner.id, question=item.question_text,
                                    answer=answer_result.answer or "", answered=False,
                                    proactive_source=True, confidence=confidence,
                                    template=item.template,
                                ))
                            item.status = "review"
                            item.confidence = confidence
                            item.generated_answer = answer_result.answer
                            await session.commit()
                            stats["to_review"] += 1
                    else:
                        owner = await _get_owner_by_bot_id(item.bot_id, session)
                        if owner:
                            session.add(KnowledgeBase(
                                owner_id=owner.id, question=item.question_text,
                                answer=answer_result.answer or "", answered=True,
                                proactive_source=True, confidence=confidence,
                                template=item.template, source_question_id=item.id,
                                last_verified_at=datetime.now(timezone.utc),
                                valid_until=datetime.now(timezone.utc) + timedelta(days=_get_kb_validity_days()),
                            ))
                        item.status = "auto_written"
                        item.confidence = confidence
                        await session.commit()
                        stats["created"] += 1
                elif overall_gate == QualityGateResult.PARTIAL and confidence >= review_threshold:
                    item.status = "review"
                    item.confidence = confidence
                    item.generated_answer = answer_result.answer if answer_result else None
                    await session.commit()
                    stats["to_review"] += 1
                elif overall_gate == QualityGateResult.FAIL:
                    item.status = "review"
                    item.confidence = confidence
                    item.generated_answer = answer_result.answer if answer_result else None
                    item.error_message = f"Quality gate FAIL: {gate_results}"
                    await session.commit()
                    stats["to_review"] += 1
                else:
                    item.status = "failed"
                    item.error_message = f"Low confidence: {confidence:.2f} or gate {overall_gate}"
                    item.retry_count += 1
                    item.next_retry_at = datetime.now(timezone.utc) + next_retry_delta(item.retry_count)
                    if not should_retry("transient", item.retry_count, _get_max_retry_count()):
                        item.status = "dead_letter"
                        log_dead_letter(item.id, "low_confidence", "max_retries")
                    await session.commit()
                    stats["failed"] += 1

            except Exception as e:
                logger.exception("Failed to process proactive KB item %d", item.id)
                item.status = "failed"
                item.error_message = str(e)
                classification = classify_error(e)
                if classification == "permanent":
                    item.status = "dead_letter"
                    log_dead_letter(item.id, type(e).__name__, "permanent")
                else:
                    item.retry_count += 1
                    item.next_retry_at = datetime.now(timezone.utc) + next_retry_delta(item.retry_count)
                    if not should_retry(classification, item.retry_count, _get_max_retry_count()):
                        item.status = "dead_letter"
                        log_dead_letter(item.id, type(e).__name__, "max_retries")
                await session.commit()
                stats["failed"] += 1

            stats["processed"] += 1

        # Cleanup old done items
        cutoff = datetime.now(timezone.utc) - timedelta(days=_get_queue_ttl_days())
        from sqlalchemy import delete
        await session.execute(
            delete(ProactiveKBQueue).where(
                ProactiveKBQueue.status.in_(["done", "auto_written", "dead_letter"]),
                ProactiveKBQueue.processed_at < cutoff,
            )
        )
        await session.commit()

    return stats
