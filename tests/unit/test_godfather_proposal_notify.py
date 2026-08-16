from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.father.selfimprove.detect import GapProposal
from src.godfather.telegram.proposal_notify import notify_owner_proposal


@pytest.mark.asyncio
async def test_notify_sends_message_with_buttons():
    app = {
        "_telegram_bot": MagicMock(),
        "_owner_id": 5718409587,
    }
    app["_telegram_bot"].send_message = AsyncMock()
    proposal = GapProposal("service", "test", {"name": "bojenje", "price": 1800, "duration_minutes": 60})

    await notify_owner_proposal(app, 123, proposal, "recommended")

    app["_telegram_bot"].send_message.assert_awaited_once()
    call_kwargs = app["_telegram_bot"].send_message.call_args.kwargs
    assert call_kwargs["chat_id"] == 5718409587
    text = call_kwargs["text"]
    assert "[Analiza: recommended]" in text
    kb = call_kwargs["reply_markup"]
    buttons = [b.text for row in kb.inline_keyboard for b in row]
    assert any("Potvrdi" in b for b in buttons)
    assert any("Izmeni" in b for b in buttons)
    assert any("Odbaci" in b for b in buttons)


@pytest.mark.asyncio
async def test_notify_includes_reasons_when_present():
    app = {
        "_telegram_bot": MagicMock(),
        "_owner_id": 5718409587,
    }
    app["_telegram_bot"].send_message = AsyncMock()
    proposal = GapProposal("service", "test", {"name": "bojenje"})

    await notify_owner_proposal(app, 123, proposal, "risk", ["nedostaje cena", "nedostaje trajanje"])

    app["_telegram_bot"].send_message.assert_awaited_once()
    text = app["_telegram_bot"].send_message.call_args.kwargs["text"]
    assert "[Analiza: risk \u2014 nedostaje cena, nedostaje trajanje]" in text


@pytest.mark.asyncio
async def test_notify_returns_true_when_sent():
    app = {
        "_telegram_bot": MagicMock(),
        "_owner_id": 5718409587,
    }
    app["_telegram_bot"].send_message = AsyncMock()
    proposal = GapProposal("service", "test", {"name": "bojenje", "price": 1800, "duration_minutes": 60})

    result = await notify_owner_proposal(app, 123, proposal, "recommended")

    assert result is True


@pytest.mark.asyncio
async def test_notify_returns_false_when_bot_not_ready():
    app = {"_owner_id": 5718409587}
    proposal = GapProposal("service", "test", {"name": "bojenje"})

    result = await notify_owner_proposal(app, 123, proposal, "recommended")

    assert result is False
