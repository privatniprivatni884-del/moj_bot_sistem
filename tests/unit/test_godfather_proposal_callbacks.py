from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from telegram.ext import ConversationHandler, MessageHandler

from src.crews.godfather.db import update_decision_status
from src.godfather.telegram.proposal_callbacks import (
    gap_approve_handler,
    gap_edit_handler,
    gap_edit_text_handler,
    gap_reject_handler,
)
from src.models.father import AiDecision


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig
    from src.models.father import FATHER_SCHEMA
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture
async def sm(tmp_db_path):
    from src.models.base import Base

    engine = create_async_engine(tmp_db_path, echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


def _mk_update(callback_data: str | None = None, text: str | None = None, user_id: int = 123):
    update = MagicMock()
    update.effective_user = MagicMock()
    update.effective_user.id = user_id
    update.callback_query = MagicMock()
    update.callback_query.data = callback_data
    update.callback_query.answer = AsyncMock()
    update.callback_query.message = MagicMock()
    update.callback_query.message.reply_text = AsyncMock()
    update.message = MagicMock()
    update.message.text = text
    update.message.reply_text = AsyncMock()
    return update


def _mk_context():
    app = MagicMock()
    app.bot_data = {"owner_id": 123, "db_cfg": MagicMock()}
    context = MagicMock()
    context.application = app
    context.user_data = {}
    return context


def _decision() -> dict:
    return {
        "id": 5,
        "details": (
            '{"source_bot_id": "frizer-1", "gap_type": "service", '
            '"name": "bojenje", "price": 1800, "duration_minutes": 60}'
        ),
        "solution": "{}",
        "status": "pending",
        "source_bot_id": "frizer-1",
    }


@pytest.mark.asyncio
async def test_approve_applies_and_updates_status():
    update = _mk_update(callback_data="gap_approve:5")
    context = _mk_context()

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._load_decision",
            AsyncMock(return_value=_decision()),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks.apply_proposal",
            AsyncMock(return_value=(True, "podatak dodat")),
        ) as mock_apply,
        patch(
            "src.godfather.telegram.proposal_callbacks.update_decision_status",
            AsyncMock(),
        ) as mock_status,
        patch(
            "src.godfather.telegram.proposal_callbacks.log_decision_event",
            AsyncMock(),
        ) as mock_log,
    ):
        await gap_approve_handler(update, context)

    mock_apply.assert_awaited_once()
    assert mock_apply.await_args.args[0] == "frizer-1"
    assert mock_apply.await_args.args[1]["id"] == 5
    mock_status.assert_awaited_once()
    assert mock_status.await_args.args[1] == 5
    assert mock_status.await_args.args[2] == "applied"
    assert mock_status.await_args.args[3] == "owner"
    mock_log.assert_awaited_once()
    assert mock_log.await_args.args[2] == "applied"
    update.callback_query.message.reply_text.assert_awaited()
    update.callback_query.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_approve_conflict_marks_rejected_and_logs_conflict():
    update = _mk_update(callback_data="gap_approve:5")
    context = _mk_context()

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._load_decision",
            AsyncMock(return_value=_decision()),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks.apply_proposal",
            AsyncMock(return_value=(False, "usluga ve\u0107 postoji")),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks.update_decision_status",
            AsyncMock(),
        ) as mock_status,
        patch(
            "src.godfather.telegram.proposal_callbacks.log_decision_event",
            AsyncMock(),
        ) as mock_log,
    ):
        await gap_approve_handler(update, context)

    assert mock_status.await_args.args[2] == "rejected"
    assert mock_log.await_args.args[2] == "conflict"


@pytest.mark.asyncio
async def test_approve_failed_apply_keeps_pending_for_edit_retry():
    update = _mk_update(callback_data="gap_approve:5")
    context = _mk_context()

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._load_decision",
            AsyncMock(return_value=_decision()),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks.apply_proposal",
            AsyncMock(return_value=(False, "nedostaje cena")),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks.update_decision_status",
            AsyncMock(),
        ) as mock_status,
        patch(
            "src.godfather.telegram.proposal_callbacks.log_decision_event",
            AsyncMock(),
        ) as mock_log,
    ):
        await gap_approve_handler(update, context)

    mock_status.assert_not_awaited()
    mock_log.assert_not_awaited()
    text = update.callback_query.message.reply_text.await_args.args[0]
    assert "nedostaje cena" in text
    assert "izmenite" in text.lower()


@pytest.mark.asyncio
async def test_approve_decision_not_found():
    update = _mk_update(callback_data="gap_approve:99")
    context = _mk_context()

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._load_decision",
            AsyncMock(return_value=None),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks.apply_proposal",
            AsyncMock(),
        ) as mock_apply,
    ):
        await gap_approve_handler(update, context)

    mock_apply.assert_not_awaited()
    text = update.callback_query.message.reply_text.await_args.args[0]
    assert "ne postoji" in text.lower()


@pytest.mark.asyncio
async def test_reject_logs_rejected():
    update = _mk_update(callback_data="gap_reject:5")
    context = _mk_context()

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks.update_decision_status",
            AsyncMock(),
        ) as mock_status,
        patch(
            "src.godfather.telegram.proposal_callbacks.log_decision_event",
            AsyncMock(),
        ) as mock_log,
    ):
        await gap_reject_handler(update, context)

    mock_status.assert_awaited_once()
    assert mock_status.await_args.args[1] == 5
    assert mock_status.await_args.args[2] == "rejected"
    mock_log.assert_awaited_once()
    assert mock_log.await_args.args[2] == "rejected"
    text = update.callback_query.message.reply_text.await_args.args[0]
    assert "odbijeno" in text.lower()


@pytest.mark.asyncio
async def test_approve_non_owner_handled_gracefully():
    update = _mk_update(callback_data="gap_approve:5", user_id=999)
    context = _mk_context()

    with (
        patch(
            "src.godfather.telegram.proposal_callbacks.require_owner",
            side_effect=Exception("Nisi owner."),
        ),
        patch("src.godfather.telegram.proposal_callbacks._load_decision", AsyncMock()),
        patch("src.godfather.telegram.proposal_callbacks.apply_proposal", AsyncMock()) as mock_apply,
        patch(
            "src.godfather.telegram.proposal_callbacks.update_decision_status",
            AsyncMock(),
        ) as mock_status,
    ):
        await gap_approve_handler(update, context)

    mock_apply.assert_not_awaited()
    mock_status.assert_not_awaited()
    update.callback_query.message.reply_text.assert_awaited()
    update.callback_query.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_edit_sets_user_data_and_asks():
    update = _mk_update(callback_data="gap_edit:5")
    context = _mk_context()

    with patch("src.godfather.telegram.proposal_callbacks.require_owner"):
        await gap_edit_handler(update, context)

    assert context.user_data["gap_edit_id"] == 5
    text = update.callback_query.message.reply_text.await_args.args[0]
    assert "izmenu" in text.lower()


@pytest.mark.asyncio
async def test_edit_text_revalidates_and_updates():
    update = _mk_update(text="bojenje 1500 45")
    context = _mk_context()
    context.user_data["gap_edit_id"] = 5

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._load_decision",
            AsyncMock(return_value=_decision()),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks._update_decision_details",
            AsyncMock(),
        ) as mock_update,
    ):
        await gap_edit_text_handler(update, context)

    mock_update.assert_awaited_once()
    details = mock_update.await_args.args[2]
    assert details["name"] == "bojenje"
    assert details["price"] == 1500
    assert details["duration_minutes"] == 45
    text = update.message.reply_text.await_args.args[0]
    assert "bojenje" in text
    assert "1500" in text
    assert "gap_edit_id" not in context.user_data


@pytest.mark.asyncio
async def test_edit_text_rejects_invalid_price():
    update = _mk_update(text="bojenje abc 45")
    context = _mk_context()
    context.user_data["gap_edit_id"] = 5

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._update_decision_details",
            AsyncMock(),
        ) as mock_update,
    ):
        await gap_edit_text_handler(update, context)

    mock_update.assert_not_awaited()
    text = update.message.reply_text.await_args.args[0]
    assert "cena" in text.lower()


@pytest.mark.asyncio
async def test_edit_text_rejects_non_positive_values():
    update = _mk_update(text="bojenje 0 45")
    context = _mk_context()
    context.user_data["gap_edit_id"] = 5

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._update_decision_details",
            AsyncMock(),
        ) as mock_update,
    ):
        await gap_edit_text_handler(update, context)

    mock_update.assert_not_awaited()
    update.message.reply_text.assert_awaited()


@pytest.mark.asyncio
async def test_edit_text_without_active_edit():
    update = _mk_update(text="bojenje 1500 45")
    context = _mk_context()

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._update_decision_details",
            AsyncMock(),
        ) as mock_update,
    ):
        await gap_edit_text_handler(update, context)

    mock_update.assert_not_awaited()
    text = update.message.reply_text.await_args.args[0]
    assert "izmene" in text.lower()


def test_gap_handlers_registered():
    from src.godfather.telegram import register_handlers

    app = MagicMock()
    app.add_handler = MagicMock()
    register_handlers(app)

    added = [call.args[0] for call in app.add_handler.call_args_list]
    cb_set = {h.callback for h in added if hasattr(h, "callback")}
    assert gap_approve_handler in cb_set
    assert gap_reject_handler in cb_set
    assert gap_edit_handler in cb_set
    assert gap_edit_text_handler in cb_set


def test_gap_text_handler_registered_after_conversation_handlers():
    """PTB runs only ONE handler per group (break in process_update).

    The global gap-edit text handler must come AFTER every ConversationHandler
    (kreiraj_bot, publikuj_profil, toggle_father, propagiraj) so it can't
    shadow the wizard state handlers while they are active.
    """
    from src.godfather.telegram import register_handlers

    app = MagicMock()
    app.add_handler = MagicMock()
    register_handlers(app)

    added = [call.args[0] for call in app.add_handler.call_args_list]
    conv_indexes = [i for i, h in enumerate(added) if isinstance(h, ConversationHandler)]
    assert conv_indexes, "nema ConversationHandler-a"
    msg_indexes = [
        i
        for i, h in enumerate(added)
        if isinstance(h, MessageHandler) and h.callback is gap_edit_text_handler
    ]
    assert msg_indexes, "gap_edit_text_handler nije registrovan"
    assert msg_indexes[0] > max(conv_indexes), (
        "gap_edit_text_handler mora biti registrovan POSLE svih ConversationHandler-a"
    )


@pytest.mark.asyncio
async def test_approve_already_processed_not_reapplied():
    update = _mk_update(callback_data="gap_approve:5")
    context = _mk_context()
    decision = _decision()
    decision["status"] = "applied"

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._load_decision",
            AsyncMock(return_value=decision),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks.apply_proposal",
            AsyncMock(),
        ) as mock_apply,
        patch(
            "src.godfather.telegram.proposal_callbacks.update_decision_status",
            AsyncMock(),
        ) as mock_status,
        patch(
            "src.godfather.telegram.proposal_callbacks.log_decision_event",
            AsyncMock(),
        ) as mock_log,
    ):
        await gap_approve_handler(update, context)

    mock_apply.assert_not_awaited()
    mock_status.assert_not_awaited()
    mock_log.assert_not_awaited()
    text = update.callback_query.message.reply_text.await_args.args[0]
    assert "ve\u0107 obra\u0111en" in text


@pytest.mark.asyncio
async def test_approve_notified_pending_still_applies():
    update = _mk_update(callback_data="gap_approve:5")
    context = _mk_context()
    decision = _decision()
    decision["status"] = "pending"

    with (
        patch("src.godfather.telegram.proposal_callbacks.require_owner"),
        patch(
            "src.godfather.telegram.proposal_callbacks._load_decision",
            AsyncMock(return_value=decision),
        ),
        patch(
            "src.godfather.telegram.proposal_callbacks.apply_proposal",
            AsyncMock(return_value=(True, "podatak dodat")),
        ) as mock_apply,
        patch(
            "src.godfather.telegram.proposal_callbacks.update_decision_status",
            AsyncMock(),
        ) as mock_status,
        patch(
            "src.godfather.telegram.proposal_callbacks.log_decision_event",
            AsyncMock(),
        ),
    ):
        await gap_approve_handler(update, context)

    mock_apply.assert_awaited_once()
    assert mock_status.await_args.args[2] == "applied"


@pytest.mark.asyncio
async def test_update_decision_details_recomputes_gap_key(sm, monkeypatch):
    from src.godfather.telegram.proposal_callbacks import _update_decision_details

    async with sm() as session:
        dec = AiDecision(
            decision_type="content_gap",
            status="pending",
            summary="predlog",
            details=json.dumps(
                {"gap_type": "service", "name": "bojenje", "source_bot_id": "frizer-1"}
            ),
            gap_key="frizer-1:service:bojenje",
        )
        session.add(dec)
        await session.commit()
        decision_id = dec.id

    app = MagicMock()
    app.bot_data = {"db_cfg": MagicMock()}
    context = MagicMock()
    context.application = app
    monkeypatch.setattr(
        "src.godfather.telegram.proposal_callbacks.get_sessionmaker", lambda _cfg: sm
    )

    new_details = {
        "gap_type": "service",
        "name": "farbanje",
        "price": 2000,
        "duration_minutes": 60,
        "source_bot_id": "frizer-1",
    }
    await _update_decision_details(context, decision_id, new_details)

    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == decision_id))
        ).scalar_one()
        assert json.loads(dec.details)["name"] == "farbanje"
        assert dec.gap_key == "frizer-1:service:farbanje"


@pytest.mark.asyncio
async def test_update_decision_status_sets_executed_at_on_applied(sm, monkeypatch):
    """update_decision_status should set executed_at when status becomes 'applied'."""
    from src.models.father import AiDecision

    # Patch get_sessionmaker to use the test sessionmaker
    monkeypatch.setattr("src.crews.godfather.db.get_sessionmaker", lambda _cfg: sm)

    async with sm() as session:
        dec = AiDecision(
            decision_type="content_gap",
            status="pending",
            summary="test",
            details="{}",
            solution="{}",
            escalated_to="godfather",
        )
        session.add(dec)
        await session.commit()
        decision_id = dec.id

    await update_decision_status(None, decision_id, "applied", "owner")

    async with sm() as session:
        row = await session.get(AiDecision, decision_id)
        assert row.status == "applied"
        assert row.executed_at is not None
        # SQLite doesn't preserve tzinfo; in production (PostgreSQL) it would be timezone-aware
        # assert row.executed_at.tzinfo is not None


@pytest.mark.asyncio
async def test_update_decision_status_no_executed_at_on_rejected(sm, monkeypatch):
    """update_decision_status should NOT set executed_at when status is NOT 'applied'."""
    from src.models.father import AiDecision

    monkeypatch.setattr("src.crews.godfather.db.get_sessionmaker", lambda _cfg: sm)

    async with sm() as session:
        dec = AiDecision(
            decision_type="content_gap",
            status="pending",
            summary="test",
            details="{}",
            solution="{}",
            escalated_to="godfather",
        )
        session.add(dec)
        await session.commit()
        decision_id = dec.id

    await update_decision_status(None, decision_id, "rejected", "owner")

    async with sm() as session:
        row = await session.get(AiDecision, decision_id)
        assert row.status == "rejected"
        assert row.executed_at is None  # NOT set on rejection
