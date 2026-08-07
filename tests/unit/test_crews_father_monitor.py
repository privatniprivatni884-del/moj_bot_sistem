from __future__ import annotations

import asyncio
from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.crews.father.config import father_ai_enabled
from src.crews.father.monitor import _notify_owner, ai_monitor_loop
from src.crews.models import ClientInsight, MentorInsight
from src.models.father import AiInsight


def test_father_ai_enabled_default_false():
    assert father_ai_enabled() is False


def test_father_ai_enabled_true_when_env_set(monkeypatch):
    monkeypatch.setenv("FATHER_AI_ENABLED", "true")
    assert father_ai_enabled() is True


async def _run_monitor(app, patch_kwargs):
    count = 0

    async def controlled_sleep(delay):
        nonlocal count
        count += 1
        if count >= 2:
            raise asyncio.CancelledError()

    with ExitStack() as stack:
        for target, kwargs in patch_kwargs.items():
            stack.enter_context(patch(target, **kwargs))
        stack.enter_context(
            patch("src.crews.father.monitor.asyncio.sleep", new=controlled_sleep)
        )
        task = asyncio.create_task(ai_monitor_loop(app))
        await asyncio.wait([task])
    return count


def _session_cm(bot):
    result = MagicMock()
    result.scalar_one_or_none.return_value = bot
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    cm.__aexit__.return_value = False
    factory = MagicMock()
    factory.return_value = cm
    return factory


@pytest.mark.asyncio
async def test_monitor_loop_runs_analysis():
    app = {"db_cfg": MagicMock()}
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {"return_value": []},
    }
    count = await _run_monitor(app, patches)
    assert count >= 1


@pytest.mark.asyncio
async def test_ai_monitor_loop_uses_llm_when_flag_true():
    app = {"db_cfg": MagicMock()}
    insight = MentorInsight(action="nothing", message="OK")
    manager_mock = MagicMock()
    analyze_owner = AsyncMock(return_value=insight)
    check_owner_rules = MagicMock(
        return_value=[{"action": "alert", "severity": "warning", "message": "X"}]
    )
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": True},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}
        },
        "src.crews.father.monitor.analyze_owner": {"new": analyze_owner},
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.analyze_clients": {
            "return_value": MentorInsight(action="nothing", message="OK")
        },
        "src.crews.father.monitor.save_insight": {"new": AsyncMock()},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": manager_mock},
        "src.crews.father.monitor.rules.check_owner_rules": {"new": check_owner_rules},
    }
    await _run_monitor(app, patches)
    analyze_owner.assert_called_once()
    check_owner_rules.assert_not_called()


@pytest.mark.asyncio
async def test_ai_monitor_loop_llm_saves_non_nothing_insights():
    app = {"db_cfg": MagicMock()}
    manager_mock = MagicMock()
    manager_mock.should_escalate.return_value = False
    save_mock = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": True},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}
        },
        "src.crews.father.monitor.analyze_owner": {
            "return_value": MentorInsight(action="ask_owner", message="Pitaj", severity="info")
        },
        "src.crews.father.monitor.get_client_candidates": {
            "return_value": [{"bot_id": "frizer-e276ed25", "client_name": "Marko", "cancellations": 3, "no_shows": 0}]
        },
        "src.crews.father.monitor.analyze_clients": {
            "return_value": ClientInsight(action="alert_client", message="Pazi", client_name="Marko", severity="warning")
        },
        "src.crews.father.monitor.save_insight": {"new": save_mock},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": manager_mock},
    }
    await _run_monitor(app, patches)
    assert save_mock.await_count == 2


@pytest.mark.asyncio
async def test_monitor_loop_skips_without_db_cfg():
    app = {"db_cfg": None}
    get_bots = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {"new": get_bots},
    }
    count = await _run_monitor(app, patches)
    assert count >= 1
    get_bots.assert_not_called()


@pytest.mark.asyncio
async def test_ai_monitor_loop_uses_heuristic_when_flag_false():
    app = {"db_cfg": MagicMock()}
    analyze_owner = AsyncMock()
    check_owner_rules = MagicMock(
        return_value=[{"action": "alert", "severity": "warning", "message": "X"}]
    )
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}
        },
        "src.crews.father.monitor.analyze_owner": {"new": analyze_owner},
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {
            "return_value": {"today": 1, "tomorrow": 1}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {"new": check_owner_rules},
        "src.crews.father.monitor.rules.check_client_rules": {"return_value": []},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.monitor.save_insight_dedupe": {"new": AsyncMock()},
        "src.crews.father.monitor._notify_owner": {"new": AsyncMock()},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    check_owner_rules.assert_called_once()
    analyze_owner.assert_not_called()


@pytest.mark.asyncio
async def test_ai_monitor_loop_escalates_owner():
    app = {"db_cfg": MagicMock()}
    manager_mock = MagicMock()
    manager_mock.push = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}
        },
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {
            "return_value": {"today": 1, "tomorrow": 1}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {
            "return_value": [{"action": "escalate", "severity": "critical", "message": "Rizik"}]
        },
        "src.crews.father.monitor.rules.check_client_rules": {"return_value": []},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.monitor.save_insight_dedupe": {"new": AsyncMock()},
        "src.crews.father.monitor._notify_owner": {"new": AsyncMock()},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": manager_mock},
    }
    await _run_monitor(app, patches)
    manager_mock.push.assert_called_once()


@pytest.mark.asyncio
async def test_ai_monitor_loop_saves_owner_insight():
    app = {"db_cfg": MagicMock()}
    save_mock = AsyncMock()
    notify_mock = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}
        },
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {
            "return_value": {"today": 1, "tomorrow": 1}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {
            "return_value": [{"action": "alert", "severity": "warning", "message": "Nemas usluga"}]
        },
        "src.crews.father.monitor.rules.check_client_rules": {"return_value": []},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.monitor.save_insight_dedupe": {"new": save_mock},
        "src.crews.father.monitor._notify_owner": {"new": notify_mock},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    save_mock.assert_called_once()
    notify_mock.assert_called_once()


@pytest.mark.asyncio
async def test_ai_monitor_loop_analyzes_clients():
    app = {"db_cfg": MagicMock()}
    save_mock = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {"return_value": []},
        "src.crews.father.monitor.get_client_candidates": {
            "return_value": [{"bot_id": "frizer-e276ed25", "client_name": "Marko", "cancellations": 3, "no_shows": 0}]
        },
        "src.crews.father.monitor.rules.check_client_rules": {
            "return_value": [{"action": "alert_client", "severity": "warning", "message": "Cesto otkazuje", "client_name": "Marko"}]
        },
        "src.crews.father.monitor.get_upcoming_appointments": {
            "return_value": {"today": 1, "tomorrow": 1}
        },
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.monitor.save_insight_dedupe": {"new": save_mock},
        "src.crews.father.monitor._notify_owner": {"new": AsyncMock()},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    save_mock.assert_called_once()
    _, _, insight = save_mock.await_args.args
    assert isinstance(insight, ClientInsight)
    assert insight.client_name == "Marko"


@pytest.mark.asyncio
async def test_ai_monitor_loop_booking_level():
    app = {"db_cfg": MagicMock()}
    save_mock = AsyncMock()
    notify_mock = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {"return_value": []},
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {
            "return_value": {"today": 0, "tomorrow": 3}
        },
        "src.crews.father.monitor.rules.check_booking_level": {
            "return_value": [{"action": "alert", "severity": "warning", "message": "Danas nemas termin"}]
        },
        "src.crews.father.monitor.save_insight_dedupe": {"new": save_mock},
        "src.crews.father.monitor._notify_owner": {"new": notify_mock},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    save_mock.assert_called_once()
    notify_mock.assert_called_once()


@pytest.mark.asyncio
async def test_monitor_loop_skips_throttled_bot():
    app = {"db_cfg": MagicMock()}
    save_mock = AsyncMock()
    mark_mock = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": False},
        "src.crews.father.monitor.save_insight_dedupe": {"new": save_mock},
        "src.crews.father.monitor.mark_events_processed": {"new": mark_mock},
    }
    await _run_monitor(app, patches)
    save_mock.assert_not_called()
    mark_mock.assert_not_called()


@pytest.mark.asyncio
async def test_notify_owner_sends_telegram():
    bot = MagicMock()
    bot.token_encrypted = "cipher"
    send = AsyncMock(return_value=True)
    with (
        patch("src.crews.father.monitor.get_sessionmaker", MagicMock(return_value=_session_cm(bot))),
        patch("src.crews.father.monitor.decrypt_token", return_value="decoded-token"),
        patch("src.crews.father.monitor.send_telegram", send),
    ):
        result = await _notify_owner(
            MagicMock(),
            "frizer-e276ed25",
            {"action": "alert", "severity": "warning", "message": "Upozorenje"},
            {"telegram_id": 12345},
        )
    assert result is True
    send.assert_awaited_once_with("decoded-token", 12345, "Upozorenje")


@pytest.mark.asyncio
async def test_notify_owner_returns_false_when_send_fails():
    bot = MagicMock()
    bot.token_encrypted = "cipher"
    send = AsyncMock(return_value=False)
    with (
        patch("src.crews.father.monitor.get_sessionmaker", MagicMock(return_value=_session_cm(bot))),
        patch("src.crews.father.monitor.decrypt_token", return_value="decoded-token"),
        patch("src.crews.father.monitor.send_telegram", send),
    ):
        result = await _notify_owner(
            MagicMock(),
            "frizer-e276ed25",
            {"action": "alert", "severity": "warning", "message": "Upozorenje"},
            {"telegram_id": 12345},
        )
    assert result is False
    send.assert_awaited_once_with("decoded-token", 12345, "Upozorenje")


@pytest.mark.asyncio
async def test_notify_owner_skips_without_owner():
    send = AsyncMock()
    with patch("src.crews.father.monitor.send_telegram", send):
        result = await _notify_owner(
            MagicMock(), "frizer-e276ed25", {"action": "alert", "severity": "info", "message": "M"}, None
        )
    assert result is False
    send.assert_not_called()


@pytest.mark.asyncio
async def test_notify_owner_skips_without_telegram_id():
    send = AsyncMock()
    with patch("src.crews.father.monitor.send_telegram", send):
        result = await _notify_owner(
            MagicMock(), "frizer-e276ed25", {"action": "alert", "severity": "info", "message": "M"}, {"telegram_id": None}
        )
    assert result is False
    send.assert_not_called()


@pytest.mark.asyncio
async def test_notify_owner_skips_without_bot():
    send = AsyncMock()
    with (
        patch("src.crews.father.monitor.get_sessionmaker", MagicMock(return_value=_session_cm(None))),
        patch("src.crews.father.monitor.send_telegram", send),
    ):
        result = await _notify_owner(
            MagicMock(), "frizer-e276ed25", {"action": "alert", "severity": "info", "message": "M"}, {"telegram_id": 12345}
        )
    assert result is False
    send.assert_not_called()


@pytest.mark.asyncio
async def test_notify_owner_handles_decrypt_failure():
    bot = MagicMock()
    bot.token_encrypted = "cipher"
    send = AsyncMock()
    with (
        patch("src.crews.father.monitor.get_sessionmaker", MagicMock(return_value=_session_cm(bot))),
        patch("src.crews.father.monitor.decrypt_token", side_effect=RuntimeError("boom")),
        patch("src.crews.father.monitor.send_telegram", send),
    ):
        result = await _notify_owner(
            MagicMock(), "frizer-e276ed25", {"action": "alert", "severity": "info", "message": "M"}, {"telegram_id": 12345}
        )
    assert result is False
    send.assert_not_called()


@pytest.mark.asyncio
async def test_heuristic_notifies_on_new_insight(
    sm: async_sessionmaker[AsyncSession],
):
    app = {"db_cfg": MagicMock()}
    bot = MagicMock()
    bot.token_encrypted = "cipher"
    send = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "telegram_id": 12345}
        },
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {"return_value": {}},
        "src.crews.father.monitor.rules.check_owner_rules": {
            "return_value": [{"action": "alert", "severity": "warning", "message": "Upozorenje"}]
        },
        "src.crews.father.monitor.rules.check_client_rules": {"return_value": []},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.db.get_sessionmaker": {"return_value": sm},
        "src.crews.father.monitor.get_sessionmaker": {"return_value": _session_cm(bot)},
        "src.crews.father.monitor.decrypt_token": {"return_value": "tok"},
        "src.crews.father.monitor.send_telegram": {"new": send},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    send.assert_awaited_once_with("tok", 12345, "Upozorenje")
    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 1


@pytest.mark.asyncio
async def test_heuristic_skips_notify_on_existing_open_insight(
    sm: async_sessionmaker[AsyncSession],
):
    app = {"db_cfg": MagicMock()}
    bot = MagicMock()
    bot.token_encrypted = "cipher"
    send = AsyncMock()
    async with sm() as s:
        s.add(
            AiInsight(
                bot_id="frizer-e276ed25",
                insight_type="alert",
                severity="warning",
                title="alert",
                message="Upozorenje",
            )
        )
        await s.commit()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "telegram_id": 12345}
        },
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {"return_value": {}},
        "src.crews.father.monitor.rules.check_owner_rules": {
            "return_value": [{"action": "alert", "severity": "warning", "message": "Upozorenje"}]
        },
        "src.crews.father.monitor.rules.check_client_rules": {"return_value": []},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.db.get_sessionmaker": {"return_value": sm},
        "src.crews.father.monitor.get_sessionmaker": {"return_value": _session_cm(bot)},
        "src.crews.father.monitor.decrypt_token": {"return_value": "tok"},
        "src.crews.father.monitor.send_telegram": {"new": send},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    send.assert_not_called()


@pytest.mark.asyncio
async def test_heuristic_notifies_both_distinct_alert_messages(
    sm: async_sessionmaker[AsyncSession],
):
    app = {"db_cfg": MagicMock()}
    bot = MagicMock()
    bot.token_encrypted = "cipher"
    send = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "telegram_id": 12345}
        },
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {"return_value": {}},
        "src.crews.father.monitor.rules.check_owner_rules": {
            "return_value": [
                {"action": "alert", "severity": "warning", "message": "Nemas usluga"},
                {"action": "alert", "severity": "warning", "message": "Nemas zaposlenih"},
            ]
        },
        "src.crews.father.monitor.rules.check_client_rules": {"return_value": []},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.db.get_sessionmaker": {"return_value": sm},
        "src.crews.father.monitor.get_sessionmaker": {"return_value": _session_cm(bot)},
        "src.crews.father.monitor.decrypt_token": {"return_value": "tok"},
        "src.crews.father.monitor.send_telegram": {"new": send},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    assert send.await_count == 2
    sent_messages = [call.args[2] for call in send.await_args_list]
    assert set(sent_messages) == {"Nemas usluga", "Nemas zaposlenih"}
    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 2


@pytest.mark.asyncio
async def test_ai_monitor_loop_escalates_client():
    app = {"db_cfg": MagicMock()}
    manager_mock = MagicMock()
    manager_mock.push = AsyncMock()
    save_mock = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test", "timezone": "Europe/Belgrade"}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {"return_value": []},
        "src.crews.father.monitor.get_client_candidates": {
            "return_value": [{"bot_id": "frizer-e276ed25", "client_name": "Marko", "cancellations": 5, "no_shows": 0}]
        },
        "src.crews.father.monitor.rules.check_client_rules": {
            "return_value": [{"action": "escalate", "severity": "critical", "message": "Rizik", "client_name": "Marko"}]
        },
        "src.crews.father.monitor.get_upcoming_appointments": {
            "return_value": {"today": 1, "tomorrow": 1}
        },
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.monitor.save_insight_dedupe": {"new": save_mock},
        "src.crews.father.monitor._notify_owner": {"new": AsyncMock()},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": manager_mock},
    }
    await _run_monitor(app, patches)
    manager_mock.push.assert_awaited_once()
    req = manager_mock.push.await_args.args[1]
    assert req.source_bot_id == "frizer-e276ed25"
    assert req.reason == "Rizik"
    assert req.severity == "critical"
    save_mock.assert_not_called()


@pytest.mark.asyncio
async def test_ai_monitor_loop_client_alert_saved_not_escalated():
    app = {"db_cfg": MagicMock()}
    manager_mock = MagicMock()
    manager_mock.push = AsyncMock()
    save_mock = AsyncMock()
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test", "timezone": "Europe/Belgrade"}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {"return_value": []},
        "src.crews.father.monitor.get_client_candidates": {
            "return_value": [{"bot_id": "frizer-e276ed25", "client_name": "Marko", "cancellations": 3, "no_shows": 0}]
        },
        "src.crews.father.monitor.rules.check_client_rules": {
            "return_value": [{"action": "alert_client", "severity": "warning", "message": "Cesto otkazuje", "client_name": "Marko"}]
        },
        "src.crews.father.monitor.get_upcoming_appointments": {
            "return_value": {"today": 1, "tomorrow": 1}
        },
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.monitor.save_insight_dedupe": {"new": save_mock},
        "src.crews.father.monitor._notify_owner": {"new": AsyncMock()},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": manager_mock},
    }
    await _run_monitor(app, patches)
    save_mock.assert_awaited_once()
    manager_mock.push.assert_not_called()
    _, _, insight = save_mock.await_args.args
    assert isinstance(insight, ClientInsight)
    assert insight.action == "alert_client"


@pytest.mark.asyncio
async def test_ai_monitor_loop_passes_owner_timezone():
    app = {"db_cfg": MagicMock()}
    appointments = AsyncMock(return_value={"today": 1, "tomorrow": 1})
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test", "timezone": "Europe/Amsterdam"}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {"return_value": []},
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {"new": appointments},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.monitor.save_insight_dedupe": {"new": AsyncMock()},
        "src.crews.father.monitor._notify_owner": {"new": AsyncMock()},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    appointments.assert_awaited_once()
    assert appointments.await_args.args[1] == "frizer-e276ed25"
    assert appointments.await_args.kwargs == {"tz": "Europe/Amsterdam"}


@pytest.mark.asyncio
async def test_ai_monitor_loop_defaults_owner_timezone():
    app = {"db_cfg": MagicMock()}
    appointments = AsyncMock(return_value={"today": 1, "tomorrow": 1})
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}
        },
        "src.crews.father.monitor.rules.check_owner_rules": {"return_value": []},
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {"new": appointments},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.monitor.save_insight_dedupe": {"new": AsyncMock()},
        "src.crews.father.monitor._notify_owner": {"new": AsyncMock()},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    appointments.assert_awaited_once()
    assert appointments.await_args.kwargs == {"tz": "Europe/Belgrade"}


@pytest.mark.asyncio
async def test_heuristic_deletes_insight_when_telegram_fails(
    sm: async_sessionmaker[AsyncSession],
):
    app = {"db_cfg": MagicMock()}
    bot = MagicMock()
    bot.token_encrypted = "cipher"
    send = AsyncMock(return_value=False)
    patches = {
        "src.crews.father.monitor.father_ai_enabled": {"return_value": False},
        "src.crews.father.monitor.get_bots_with_pending_events": {
            "return_value": ["frizer-e276ed25"]
        },
        "src.crews.father.monitor.should_analyze": {"return_value": True},
        "src.crews.father.monitor.get_owner_data": {
            "return_value": {"bot_id": "frizer-e276ed25", "telegram_id": 12345}
        },
        "src.crews.father.monitor.get_client_candidates": {"return_value": []},
        "src.crews.father.monitor.get_upcoming_appointments": {"return_value": {}},
        "src.crews.father.monitor.rules.check_owner_rules": {
            "return_value": [{"action": "alert", "severity": "warning", "message": "Upozorenje"}]
        },
        "src.crews.father.monitor.rules.check_client_rules": {"return_value": []},
        "src.crews.father.monitor.rules.check_booking_level": {"return_value": []},
        "src.crews.father.db.get_sessionmaker": {"return_value": sm},
        "src.crews.father.monitor.get_sessionmaker": {"return_value": _session_cm(bot)},
        "src.crews.father.monitor.decrypt_token": {"return_value": "tok"},
        "src.crews.father.monitor.send_telegram": {"new": send},
        "src.crews.father.monitor.mark_events_processed": {"new": AsyncMock()},
        "src.crews.father.monitor.update_analyzed_at": {"new": AsyncMock()},
        "src.crews.father.monitor.EscalationManager": {"return_value": MagicMock()},
    }
    await _run_monitor(app, patches)
    send.assert_awaited_once()
    async with sm() as s:
        rows = (await s.execute(select(AiInsight))).scalars().all()
        assert len(rows) == 0
