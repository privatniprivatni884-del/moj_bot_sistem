from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch


class TestCheckSilentFathers:
    async def test_sends_alert_when_silent_fathers_exist(self):
        from src.godfather.telegram.alerts import check_silent_fathers

        bot = AsyncMock()
        app = MagicMock()
        app.get.side_effect = lambda k, d=None: {
            "db_cfg": MagicMock(),
            "_telegram_bot": bot,
            "_owner_id": 5718409587,
        }.get(k, d)

        session_mock = AsyncMock()
        result_mock = MagicMock()
        result_mock.scalars.return_value.all.return_value = [
            MagicMock(father_id="F1", last_report_at="2024-01-01")
        ]
        session_mock.execute = AsyncMock(return_value=result_mock)

        ctx_mock = MagicMock()
        ctx_mock.__aenter__ = AsyncMock(return_value=session_mock)
        ctx_mock.__aexit__ = AsyncMock(return_value=None)

        with (
            patch("src.godfather.telegram.alerts.get_sessionmaker") as sm_mock,
            patch("src.godfather.telegram.alerts.format_silent_alert", return_value="ALERT"),
        ):
            sm_mock.return_value = MagicMock(return_value=ctx_mock)
            await check_silent_fathers(app)

        bot.send_message.assert_awaited_once_with(
            chat_id=5718409587, text="ALERT", parse_mode="Markdown"
        )

    async def test_no_alert_when_all_fathers_active(self):
        from src.godfather.telegram.alerts import check_silent_fathers

        app = MagicMock()
        app.get.side_effect = lambda k, d=None: {"_telegram_bot": None}.get(k, d)

        await check_silent_fathers(app)


class TestNotifyFeatureRequest:
    async def test_sends_feature_request_alert(self):
        from src.godfather.telegram.alerts import notify_feature_request

        bot = AsyncMock()
        app = MagicMock()
        app.get.side_effect = lambda k, d=None: {
            "_telegram_bot": bot,
            "_owner_id": 5718409587,
        }.get(k, d)

        feature = {"id": 1, "father_id": "F1", "request_type": "feature", "description": "test"}

        with patch(
            "src.godfather.telegram.alerts.format_feature_request_alert", return_value="FEATURE"
        ):
            await notify_feature_request(app, feature)

        bot.send_message.assert_awaited_once_with(
            chat_id=5718409587, text="FEATURE", parse_mode="Markdown"
        )
