# tests/unit/test_botops_guidance.py
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.botops.guidance import (
    ActionType,
    GuidanceAction,
    GuidanceEngine,
    GuidanceResponse,
)
from src.father.botops.model_router import ModelEndpoint, ModelRouter, ModelTier
from src.models.child import KnowledgeBase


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
def guidance_config():
    return {
        "max_steps": 3,
        "require_kb_match_score": 0.7,
        "include_actions": True,
    }


@pytest.fixture
def guidance_engine(model_router, guidance_config):
    return GuidanceEngine(model_router, guidance_config)


@pytest.fixture
def kb_match():
    kb = MagicMock(spec=KnowledgeBase)
    kb.question = "Kako da dodam uslugu?"
    kb.answer = "Koristite komandu /dodaj_uslugu"
    kb.usage_count = 5
    return kb


class TestGuidanceEngine:
    """Tests for GuidanceEngine."""

    @pytest.mark.asyncio
    async def test_guidance_engine_returns_structured_response(self, guidance_engine):
        """Test that GuidanceEngine returns a structured GuidanceResponse."""
        with patch.object(guidance_engine.router, 'chat_completion', new_callable=AsyncMock) as mock_chat:
            mock_chat.return_value = (
                '{"type": "answer", "text": "Koristite /dodaj_uslugu komandu", "actions": [{"type": "command", "label": "Dodaj uslugu", "action": "add_service", "payload": {}}]}',
                {"tokens_in": 100, "tokens_out": 50}
            )

            response = await guidance_engine.generate_guidance(
                bot_id="test-bot",
                question="Kako da dodam uslugu?",
                context="Test context",
                role="owner",
                kb_match=None,
            )

            assert isinstance(response, GuidanceResponse)
            assert response.answer_type in ("answer", "unknown", "partial", "out_of_domain")
            assert isinstance(response.actions, list)
            assert response.answer == "Koristite /dodaj_uslugu komandu"

    @pytest.mark.asyncio
    async def test_guidance_engine_includes_auto_fix_action(self, guidance_engine):
        """Test that GuidanceEngine includes AUTO_FIX action for actionable requests."""
        with patch.object(guidance_engine.router, 'chat_completion', new_callable=AsyncMock) as mock_chat:
            mock_chat.return_value = (
                '{"type": "answer", "text": "Cena ažurirana", "actions": [{"type": "auto_fix", "label": "Ažuriraj cenu", "action": "update_service_price", "payload": {"service": "Šišanje", "price": 1500}}]}',
                {"tokens_in": 80, "tokens_out": 40}
            )

            response = await guidance_engine.generate_guidance(
                bot_id="test-bot",
                question="Promeni cenu usluge 'Šišanje' na 1500",
                context="Test context",
                role="owner",
                kb_match=None,
            )

            assert any(a.type == ActionType.AUTO_FIX for a in response.actions)
            auto_fix_action = next(a for a in response.actions if a.type == ActionType.AUTO_FIX)
            assert auto_fix_action.auto_execute is True
            assert auto_fix_action.payload["service"] == "Šišanje"
            assert auto_fix_action.payload["price"] == 1500

    @pytest.mark.asyncio
    async def test_guidance_engine_with_kb_match(self, guidance_engine, kb_match):
        """Test that GuidanceEngine uses KB match when available."""
        response = await guidance_engine.generate_guidance(
            bot_id="test-bot",
            question="Kako da dodam uslugu?",
            context="Test context",
            role="owner",
            kb_match=kb_match,
        )

        # Should use KB answer directly without calling LLM
        assert response.answer == "Koristite komandu /dodaj_uslugu"
        assert response.answer_type == "answer"
        assert response.confidence == 1.0

    @pytest.mark.asyncio
    async def test_guidance_engine_unknown_question(self, guidance_engine):
        """Test that unknown questions return unknown type."""
        with patch.object(guidance_engine.router, 'chat_completion', new_callable=AsyncMock) as mock_chat:
            mock_chat.return_value = (
                '{"type": "unknown", "text": "Nemam te informacije", "actions": []}',
                {"tokens_in": 50, "tokens_out": 20}
            )

            response = await guidance_engine.generate_guidance(
                bot_id="test-bot",
                question="Koje je vreme na Marsu?",
                context="Test context",
                role="client",
                kb_match=None,
            )

            assert response.answer_type == "unknown"
            assert "Nemam" in response.answer

    @pytest.mark.asyncio
    async def test_guidance_engine_out_of_domain(self, guidance_engine):
        """Test that out-of-domain questions are detected."""
        with patch.object(guidance_engine.router, 'chat_completion', new_callable=AsyncMock) as mock_chat:
            mock_chat.return_value = (
                '{"type": "out_of_domain", "text": "To pitanje je van mog domena", "actions": []}',
                {"tokens_in": 50, "tokens_out": 20}
            )

            response = await guidance_engine.generate_guidance(
                bot_id="test-bot",
                question="Kako da sklopim raketa?",
                context="Test context",
                role="client",
                kb_match=None,
            )

            assert response.answer_type == "out_of_domain"
            assert response.escalate is True


class TestGuidanceAction:
    """Tests for GuidanceAction dataclass."""

    def test_guidance_action_creation(self):
        action = GuidanceAction(
            type=ActionType.BUTTON,
            label="Test dugme",
            payload={"action": "test"},
            auto_execute=False
        )
        assert action.type == ActionType.BUTTON
        assert action.label == "Test dugme"
        assert action.payload == {"action": "test"}
        assert action.auto_execute is False

    def test_guidance_action_auto_fix(self):
        action = GuidanceAction(
            type=ActionType.AUTO_FIX,
            label="Auto fix",
            payload={"service": "test", "price": 1000},
            auto_execute=True
        )
        assert action.type == ActionType.AUTO_FIX
        assert action.auto_execute is True


class TestGuidanceResponse:
    """Tests for GuidanceResponse dataclass."""

    def test_guidance_response_defaults(self):
        response = GuidanceResponse(
            answer="Test odgovor",
            answer_type="answer",
        )
        assert response.answer == "Test odgovor"
        assert response.answer_type == "answer"
        assert response.actions == []
        assert response.kb_update is None
        assert response.escalate is False
        assert response.confidence == 1.0
        assert response.context_used == ""

    def test_guidance_response_with_actions(self):
        actions = [
            GuidanceAction(type=ActionType.BUTTON, label="Dugme", payload={}, auto_execute=False),
            GuidanceAction(type=ActionType.AUTO_FIX, label="Auto", payload={}, auto_execute=True),
        ]
        response = GuidanceResponse(
            answer="Odgovor sa akcijama",
            answer_type="answer",
            actions=actions,
        )
        assert len(response.actions) == 2
        assert response.actions[0].type == ActionType.BUTTON
        assert response.actions[1].type == ActionType.AUTO_FIX
        assert response.actions[1].auto_execute is True
