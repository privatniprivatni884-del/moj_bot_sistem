# tests/unit/test_botops_client_assist.py
from unittest.mock import AsyncMock, patch

import pytest

from src.father.botops.client_assist import (
    ClientAssist,
    ClientAssistResponse,
    ClientStep,
)
from src.father.botops.model_router import ModelEndpoint, ModelRouter, ModelTier


@pytest.fixture
def model_chain():
    return [
        ModelEndpoint(
            name="test-groq",
            tier=ModelTier.FREE_FAST,
            provider="groq",
            model_id="llama-3.1-8b-instant",
            api_base="https://api.groq.com/openai/v1",
            api_key_env="GROQ_API_KEY",
            daily_limit=14400,
            rpm_limit=30,
            free=True,
            priority=1
        ),
    ]


@pytest.fixture
def model_router(model_chain):
    return ModelRouter(model_chain=model_chain, db_cfg=None)


@pytest.fixture
def client_assist_config():
    return {
        "max_steps_per_question": 5,
        "auto_fix_actions": ["update_schedule", "add_service", "modify_employee", "update_location"],
    }


@pytest.fixture
def client_assist(model_router, client_assist_config):
    return ClientAssist(model_router, client_assist_config)


class TestClientAssist:
    """Tests for ClientAssist."""

    @pytest.mark.asyncio
    async def test_client_assist_returns_steps(self, client_assist):
        """Test that ClientAssist returns structured steps for a question."""
        with patch.object(client_assist.router, 'chat_completion', new_callable=AsyncMock) as mock_chat:
            mock_chat.return_value = (
                '{"steps": [{"order": 1, "text": "Idite na podešavanja", "action_button": {"label": "Otvorite raspored", "action": "open_schedule", "payload": {}}, "auto_fix": false}, {"order": 2, "text": "Izaberite dan", "action_button": {"label": "Izaberite petak", "action": "select_day", "payload": {"day": "petak"}}, "auto_fix": true}], "escalation_path": "Ako ne uspete, kontaktirajte podršku"}',
                {"tokens_in": 100, "tokens_out": 50}
            )

            response = await client_assist.process_question(
                client_id="client1",
                bot_id="bot1",
                question="Kako da promenim radno vreme?",
            )

            assert isinstance(response, ClientAssistResponse)
            assert len(response.steps) > 0
            assert response.steps[0].action_button is not None
            assert response.escalation_path is not None
            assert response.session_id is not None

    @pytest.mark.asyncio
    async def test_client_assist_auto_fix_action(self, client_assist):
        """Test that auto_fix actions are included for actionable requests."""
        with patch.object(client_assist.router, 'chat_completion', new_callable=AsyncMock) as mock_chat:
            mock_chat.return_value = (
                '{"steps": [{"order": 1, "text": "Cena ažurirana", "action_button": {"label": "Ažuriraj cenu", "action": "update_service_price", "payload": {"service": "Šišanje", "price": 1500}}, "auto_fix": true}], "escalation_path": "Podrška"}',
                {"tokens_in": 80, "tokens_out": 40}
            )

            response = await client_assist.process_question(
                client_id="client1",
                bot_id="bot1",
                question="Promeni cenu usluge 'Šišanje' na 1500",
            )

            assert len(response.steps) > 0
            auto_fix_step = next((s for s in response.steps if s.auto_fix), None)
            assert auto_fix_step is not None
            assert auto_fix_step.action_button["action"] == "update_service_price"
            assert auto_fix_step.action_button["payload"]["service"] == "Šišanje"
            assert auto_fix_step.action_button["payload"]["price"] == 1500

    @pytest.mark.asyncio
    async def test_client_assist_generates_session_id(self, client_assist):
        """Test that each response has a unique session_id."""
        with patch.object(client_assist.router, 'chat_completion', new_callable=AsyncMock) as mock_chat:
            mock_chat.return_value = (
                '{"steps": [{"order": 1, "text": "Test", "action_button": null, "auto_fix": false}], "escalation_path": "Test"}',
                {"tokens_in": 50, "tokens_out": 25}
            )

            response1 = await client_assist.process_question(
                client_id="client1", bot_id="bot1", question="Test 1"
            )
            response2 = await client_assist.process_question(
                client_id="client1", bot_id="bot1", question="Test 2"
            )

            assert response1.session_id != response2.session_id

    @pytest.mark.asyncio
    async def test_client_step_dataclass(self):
        """Test ClientStep dataclass creation."""
        step = ClientStep(
            order=1,
            text="Test korak",
            action_button={"label": "Dugme", "action": "akcija", "payload": {}},
            auto_fix=True
        )
        assert step.order == 1
        assert step.text == "Test korak"
        assert step.action_button == {"label": "Dugme", "action": "akcija", "payload": {}}
        assert step.auto_fix is True

    @pytest.mark.asyncio
    async def test_client_assist_response_dataclass(self):
        """Test ClientAssistResponse dataclass creation."""
        steps = [
            ClientStep(order=1, text="Korak 1", action_button=None, auto_fix=False),
            ClientStep(order=2, text="Korak 2", action_button={"label": "Dugme", "action": "akcija", "payload": {}}, auto_fix=True),
        ]
        response = ClientAssistResponse(
            steps=steps,
            escalation_path="Podrška",
            session_id="test-session-123"
        )
        assert len(response.steps) == 2
        assert response.escalation_path == "Podrška"
        assert response.session_id == "test-session-123"
