from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.services.telegram_sender import recent_insight_sent, send_telegram


def _make_cs_session(status=200, body="", exc=None):
    resp_mock = AsyncMock()
    resp_mock.status = status
    resp_mock.text = AsyncMock(return_value=body)

    post_cm = AsyncMock()
    post_cm.__aenter__.return_value = resp_mock

    session_mock = MagicMock()
    session_mock.post.return_value = post_cm
    session_mock.__aenter__.return_value = session_mock
    session_mock.__aexit__ = AsyncMock(return_value=None)
    return session_mock


@patch("src.services.telegram_sender.ClientSession")
async def test_send_telegram_posts_decrypted_token(mock_cs):
    mock_cs.return_value = _make_cs_session(status=200)

    ok = await send_telegram("REAL_TOKEN", 123, "poruka")

    assert ok is True
    post = mock_cs.return_value.__aenter__.return_value.post
    post.assert_called_once()
    assert post.call_args[0][0] == "https://api.telegram.org/botREAL_TOKEN/sendMessage"
    sent = post.call_args[1]["json"]
    assert sent == {"chat_id": 123, "text": "poruka", "parse_mode": "Markdown"}


@patch("src.services.telegram_sender.ClientSession")
async def test_send_telegram_fails_on_non_200(mock_cs):
    mock_cs.return_value = _make_cs_session(status=403, body="Forbidden")

    ok = await send_telegram("REAL_TOKEN", 123, "poruka")

    assert ok is False


@patch("src.services.telegram_sender.ClientSession")
async def test_send_telegram_handles_exception(mock_cs):
    session_mock = MagicMock()
    session_mock.post.side_effect = RuntimeError("connection error")
    session_mock.__aenter__.return_value = session_mock
    session_mock.__aexit__ = AsyncMock(return_value=None)
    mock_cs.return_value = session_mock

    ok = await send_telegram("REAL_TOKEN", 123, "poruka")

    assert ok is False


@pytest.mark.asyncio
async def test_recent_insight_sent_true_when_row_exists():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalar_one_or_none.return_value = object()
    session.execute.return_value = result
    sm = MagicMock(return_value=session)

    with patch("src.services.telegram_sender.get_sessionmaker", return_value=sm):
        ok = await recent_insight_sent(db_cfg, "frizer-e276ed25", "alert", 6)

    assert ok is True


@pytest.mark.asyncio
async def test_recent_insight_sent_false_when_no_row():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result
    sm = MagicMock(return_value=session)

    with patch("src.services.telegram_sender.get_sessionmaker", return_value=sm):
        ok = await recent_insight_sent(db_cfg, "frizer-e276ed25", "alert", 6)

    assert ok is False


@pytest.mark.asyncio
async def test_recent_insight_sent_filters_by_bot_type_and_cutoff():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result
    sm = MagicMock(return_value=session)

    with patch("src.services.telegram_sender.get_sessionmaker", return_value=sm):
        await recent_insight_sent(db_cfg, "frizer-e276ed25", "alert", 6)

    select_stmt = session.execute.call_args[0][0]
    sql = str(select_stmt)
    assert "f_ai_insights" in sql
    assert "bot_id" in sql
    assert "insight_type" in sql
    assert "created_at" in sql
    assert ">=" in sql
    values = select_stmt.compile().params.values()
    assert "frizer-e276ed25" in values
    assert "alert" in values
