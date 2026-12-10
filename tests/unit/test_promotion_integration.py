"""Integration tests for promotion handlers.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from src.models.base import Base


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


# STRIP ALL SCHEMAS AT MODULE LOAD TIME - before any model imports
for table in Base.metadata.tables.values():
    if table.schema:
        table.schema = None

# Import models AFTER schema stripping
from src.models.child import (  # noqa: E402
    Owner,
    Promotion,
    PromotionService,
    Service,
)

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, Service, Promotion, PromotionService]:
    if hasattr(model, '__table__'):
        model.__table__.schema = None


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig

    class MockBotConfig:
        services = []
        schedule = []
        locations = {}
        base_currency = "RSD"
        display_currency = "RSD"
        currency_rate = 1.0
        booking_type = "fixed"
        location = ""
        buffer_minutes = 0
        booking_horizon_days = 14
        owner_id = 12345  # This is telegram_id, used by require_owner decorator
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        base_currency = "RSD"
        display_currency = "RSD"
        currency_rate = 1.0
        booking_type = "fixed"
        location = ""
        buffer_minutes = 0
        owner_id = 12345
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        booking_horizon_days = 14
        base_currency = "RSD"
        display_currency = "RSD"
        currency_rate = 1.0

    class MockConfig:
        bot = MockBotConfig()
        database = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

    return MockConfig()


@pytest.fixture(autouse=True)
def _env_flag(monkeypatch):
    monkeypatch.setenv("ENABLE_PROMOTIONS", "true")


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all child tables for SQLite compatibility."""
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('child.'):
            Base.metadata.tables[key].schema = None
    for model in [Owner, Service, Promotion, PromotionService]:
        if hasattr(model, '__table__'):
            model.__table__.schema = None


@pytest.fixture(autouse=True)
def _bind_sessionmaker(sm, monkeypatch):
    """Bind sessionmaker to test database for modules that use get_sessionmaker."""
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)


# Helper functions
async def _create_owner(sm, owner_id: int = 12345):
    """Create test owner."""
    async with sm() as session:
        owner = Owner(
            id=owner_id,
            telegram_id=owner_id,
            name=f"Owner {owner_id}",
            phone="+38160000000",
            email="test@test.com",
            business_name=f"Biznis {owner_id}",
            timezone="Europe/Belgrade",
            language="sr",
            is_active=True,
            accepts_online_payment=False,
            is_worker=False,
            onboarding_complete=True,
        )
        session.add(owner)
        await session.commit()
        return owner


async def _create_service(sm, owner_id: int, name: str = "Test Usluga", duration: int = 30, price: float = 10.0):
    """Create test service."""
    async with sm() as session:
        service = Service(
            owner_id=owner_id,
            name=name,
            description="Test usluga",
            duration_minutes=duration,
            price=price,
            currency="RSD",
            is_active=True,
        )
        session.add(service)
        await session.commit()
        await session.refresh(service)
        return service


async def _create_promotion(sm, owner_id: int, title: str = "Test Promo",
                           start_date: date = None, end_date: date = None,
                           discount_type: str = "percent", discount_value: float = 10.0,
                           is_active: bool = True):
    """Create test promotion."""
    if start_date is None:
        start_date = date.today()
    if end_date is None:
        end_date = date.today() + timedelta(days=7)

    async with sm() as session:
        promo = Promotion(
            owner_id=owner_id,
            title=title,
            description="Test promo",
            start_date=start_date,
            end_date=end_date,
            discount_type=discount_type,
            discount_value=discount_value,
            is_active=is_active,
        )
        session.add(promo)
        await session.commit()
        await session.refresh(promo)
        return promo


async def _add_service_to_promotion(sm, promotion_id: int, service_id: int):
    """Associate service with promotion."""
    async with sm() as session:
        ps = PromotionService(promotion_id=promotion_id, service_id=service_id)
        session.add(ps)
        await session.commit()


# ============================================================
# SLICE 1: _get_active_promotions
# ============================================================

@pytest.mark.asyncio
async def test_get_active_promotions_returns_active_only(sm, db_cfg):
    """_get_active_promotions returns only active promotions within date range."""
    from src.handlers.promotion import _get_active_promotions

    await _create_owner(sm, 12345)
    _ = await _create_promotion(sm, 1, "Aktivna", date.today(), date.today() + timedelta(days=7))
    _ = await _create_promotion(sm, 1, "Neaktivna", date.today(), date.today() + timedelta(days=7), is_active=False)
    _ = await _create_promotion(sm, 1, "Istekla", date.today() - timedelta(days=10), date.today() - timedelta(days=3))

    promos = await _get_active_promotions(sm, 1, on_date=date.today())
    titles = [p.title for p in promos]
    assert "Aktivna" in titles
    assert "Neaktivna" not in titles
    assert "Istekla" not in titles


@pytest.mark.asyncio
async def test_get_active_promotions_returns_empty_without_sessionmaker(sm, db_cfg):
    """_get_active_promotions returns empty list when sessionmaker is None."""
    from src.handlers.promotion import _get_active_promotions

    promos = await _get_active_promotions(None, 1, on_date=date.today())
    assert promos == []


# ============================================================
# SLICE 2: _compute_promo_price
# ============================================================

@pytest.mark.asyncio
async def test_compute_promo_price_percent(sm, db_cfg):
    """_compute_promo_price calculates percentage discount correctly."""
    from src.handlers.promotion import _compute_promo_price

    assert _compute_promo_price(20.0, "percent", 10.0) == 18.0
    assert _compute_promo_price(100.0, "percent", 20.0) == 80.0


@pytest.mark.asyncio
async def test_compute_promo_price_amount(sm, db_cfg):
    """_compute_promo_price calculates fixed amount discount correctly."""
    from src.handlers.promotion import _compute_promo_price

    assert _compute_promo_price(20.0, "amount", 5.0) == 15.0
    assert _compute_promo_price(100.0, "amount", 30.0) == 70.0


@pytest.mark.asyncio
async def test_compute_promo_price_fixed_price(sm, db_cfg):
    """_compute_promo_price returns fixed price correctly."""
    from src.handlers.promotion import _compute_promo_price

    assert _compute_promo_price(20.0, "fixed_price", 12.0) == 12.0


@pytest.mark.asyncio
async def test_compute_promo_price_never_negative(sm, db_cfg):
    """_compute_promo_price never returns negative price."""
    from src.handlers.promotion import _compute_promo_price

    assert _compute_promo_price(3.0, "amount", 10.0) == 0.0


@pytest.mark.asyncio
async def test_compute_promo_price_unknown_type(sm, db_cfg):
    """_compute_promo_price returns original price for unknown discount type."""
    from src.handlers.promotion import _compute_promo_price

    assert _compute_promo_price(20.0, "unknown", 5.0) == 20.0


# ============================================================
# SLICE 3: _get_promo_price_for_service
# ============================================================

@pytest.mark.asyncio
async def test_get_promo_price_for_service_returns_price_when_matched(sm, db_cfg):
    """_get_promo_price_for_service returns promo price when service has active promotion."""
    from src.handlers.promotion import _get_promo_price_for_service

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 12345, "Test", 30, 100.0)
    promo = await _create_promotion(sm, 1, "Test Promo", discount_type="percent", discount_value=20.0)
    await _add_service_to_promotion(sm, promo.id, service.id)

    price = await _get_promo_price_for_service(sm, 1, service.id, 100.0, on_date=date.today())
    assert price == 80.0  # 100 * 0.8


@pytest.mark.asyncio
async def test_get_promo_price_for_service_returns_none_when_not_matched(sm, db_cfg):
    """_get_promo_price_for_service returns None when service has no active promotion."""
    from src.handlers.promotion import _get_promo_price_for_service

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 12345, "Test", 30, 100.0)
    # No promotion for this service

    price = await _get_promo_price_for_service(sm, 1, service.id, 100.0, on_date=date.today())
    assert price is None


@pytest.mark.asyncio
async def test_get_promo_price_for_service_returns_none_when_promotion_expired(sm, db_cfg):
    """_get_promo_price_for_service returns None when promotion is expired."""
    from src.handlers.promotion import _get_promo_price_for_service

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 12345, "Test", 30, 100.0)
    promo = await _create_promotion(sm, 1, "Test Promo",
                                     start_date=date.today() - timedelta(days=10),
                                     end_date=date.today() - timedelta(days=3),
                                     discount_type="percent", discount_value=20.0)
    await _add_service_to_promotion(sm, promo.id, service.id)

    price = await _get_promo_price_for_service(sm, 1, service.id, 100.0, on_date=date.today())
    assert price is None


@pytest.mark.asyncio
async def test_get_promo_price_for_service_returns_none_without_sessionmaker(sm, db_cfg):
    """_get_promo_price_for_service returns None when sessionmaker is None."""
    from src.handlers.promotion import _get_promo_price_for_service

    price = await _get_promo_price_for_service(None, 1, 1, 100.0, on_date=date.today())
    assert price is None


# ============================================================
# SLICE 4: cmd_promotion (create promotion flow)
# ============================================================

@pytest.mark.asyncio
async def test_cmd_promotion_requires_owner(sm, db_cfg):
    """cmd_promotion rejects non-owner users."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.decorators.owner_check import require_owner
    from src.handlers.promotion import cmd_promotion

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 999  # Not owner

    mock_context = MagicMock()
    mock_context.args = ["Test Promo"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await require_owner(cmd_promotion)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        assert "Samo vlasnik" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_cmd_promotion_no_args_shows_usage(sm, db_cfg):
    """cmd_promotion shows usage when no args provided."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.decorators.owner_check import require_owner
    from src.handlers.promotion import cmd_promotion

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345  # Owner telegram_id

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await require_owner(cmd_promotion)(mock_update, mock_context)
        assert "Koristi" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_cmd_promotion_no_database(sm, db_cfg):
    """cmd_promotion shows error when database unavailable."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.decorators.owner_check import require_owner
    from src.handlers.promotion import cmd_promotion

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["Letnja"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await require_owner(cmd_promotion)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")


# ============================================================
# SLICE 5: _pick_promo_period (calendar integration)
# ============================================================

@pytest.mark.asyncio
async def test_pick_promo_period_cancel_clears_state(sm, db_cfg):
    """_pick_promo_period cancels and clears promo state."""
    from unittest.mock import AsyncMock, MagicMock

    from src.handlers.promotion import _pick_promo_period

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = "cal:tok:cancel"

    mock_context = MagicMock()
    mock_context.user_data = {
        "calendar_action": "promo_period",
        "calendar_result": None,
        "promo": {"title": "Letnja"},
    }

    await _pick_promo_period(mock_update, mock_context)
    mock_update.callback_query.edit_message_text.assert_awaited_once_with("Promocija otkazana.")
    assert "promo" not in mock_context.user_data
    assert "calendar_action" not in mock_context.user_data


@pytest.mark.asyncio
async def test_pick_promo_period_intermediate_callback(sm, db_cfg):
    """_pick_promo_period doesn't cancel on intermediate calendar callbacks."""
    from unittest.mock import AsyncMock, MagicMock

    from src.handlers.promotion import _pick_promo_period

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = "cal:tok:day:2026-08-01"

    mock_context = MagicMock()
    mock_context.user_data = {
        "calendar_action": "promo_period",
        "promo": {"title": "Letnja"},
    }

    await _pick_promo_period(mock_update, mock_context)
    mock_update.callback_query.edit_message_text.assert_not_awaited()
    assert "promo" in mock_context.user_data


# ============================================================
# SLICE 6: _handle_promo_value_message
# ============================================================

@pytest.mark.asyncio
async def test_handle_promo_value_message_no_state(sm, db_cfg):
    """_handle_promo_value_message returns False when no promo state."""
    from unittest.mock import AsyncMock, MagicMock

    from src.handlers.promotion import _handle_promo_value_message

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.message.text = "10"

    mock_context = MagicMock()
    mock_context.user_data = {}

    result = await _handle_promo_value_message(mock_update, mock_context)
    assert result is False


@pytest.mark.asyncio
async def test_handle_promo_value_message_invalid_number(sm, db_cfg):
    """_handle_promo_value_message rejects invalid number."""
    from unittest.mock import AsyncMock, MagicMock

    from src.handlers.promotion import _handle_promo_value_message

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.message.text = "abc"

    mock_context = MagicMock()
    mock_context.user_data = {"promo": {"title": "Letnja", "discount_type": "percent"}}

    result = await _handle_promo_value_message(mock_update, mock_context)
    assert result is True
    mock_update.message.reply_text.assert_awaited_once_with("Unesite broj.")


# ============================================================
# SLICE 7: cmd_remove_promotion
# ============================================================

@pytest.mark.asyncio
async def test_cmd_remove_promotion_requires_owner(sm, db_cfg):
    """cmd_remove_promotion rejects non-owner users."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.decorators.owner_check import require_owner
    from src.handlers.promotion import cmd_remove_promotion

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 999

    mock_context = MagicMock()
    mock_context.args = ["1"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await require_owner(cmd_remove_promotion)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        assert "Samo vlasnik" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_cmd_remove_promotion_no_database(sm, db_cfg):
    """cmd_remove_promotion shows error when database unavailable."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.decorators.owner_check import require_owner
    from src.handlers.promotion import cmd_remove_promotion

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["1"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await require_owner(cmd_remove_promotion)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")


@pytest.mark.asyncio
async def test_cmd_remove_promotion_lists_when_no_id(sm, db_cfg):
    """cmd_remove_promotion lists promotions when no ID provided."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.decorators.owner_check import require_owner
    from src.handlers.promotion import cmd_remove_promotion

    await _create_owner(sm, 12345)
    promo = await _create_promotion(sm, 1, "Letnja", date.today(), date.today() + timedelta(days=7))

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion._get_owner_db_id", return_value=1):
        await require_owner(cmd_remove_promotion)(mock_update, mock_context)
        text = mock_update.message.reply_text.call_args[0][0]
        assert "Letnja" in text
        assert f"#{promo.id}" in text


# ============================================================
# SLICE 8: _save_promotion (end-to-end)
# ============================================================

@pytest.mark.asyncio
async def test_save_promotion_creates_promotion_and_services(sm, db_cfg):
    """_save_promotion creates promotion with associated services."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.handlers.promotion import _save_promotion

    await _create_owner(sm, 12345)
    service1 = await _create_service(sm, 12345, "Usluga 1", 30, 10.0)
    service2 = await _create_service(sm, 12345, "Usluga 2", 45, 20.0)

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = "promo_final_confirm"

    mock_context = MagicMock()
    mock_context.user_data = {
        "promo": {
            "title": "Letnja akcija",
            "start_date": date.today(),
            "end_date": date.today() + timedelta(days=7),
            "discount_type": "percent",
            "discount_value": 10.0,
            "service_ids": [service1.id, service2.id],
        }
    }
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await _save_promotion(mock_update, mock_context)

    # Verify promotion was created
    async with sm() as session:
        result = await session.execute(select(Promotion).where(Promotion.title == "Letnja akcija"))
        promo = result.scalar_one_or_none()
        assert promo is not None
        assert promo.discount_type == "percent"
        assert promo.discount_value == 10.0

        # Verify service associations
        result = await session.execute(
            select(PromotionService.service_id).where(PromotionService.promotion_id == promo.id)
        )
        service_ids = {row[0] for row in result.all()}
        assert service_ids == {service1.id, service2.id}

    assert "promo" not in mock_context.user_data
    assert "Letnja akcija" in mock_update.callback_query.edit_message_text.call_args[0][0]


# ============================================================
# SLICE 9: handle_promo_callback (main callback handler)
# ============================================================

@pytest.mark.asyncio
async def test_handle_promo_callback_discount_percent(sm, db_cfg):
    """handle_promo_callback sets discount type to percent."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.handlers.promotion import handle_promo_callback

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = "promo_discount:percent"

    mock_context = MagicMock()
    mock_context.user_data = {"promo": {"title": "Letnja"}}
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await handle_promo_callback(mock_update, mock_context)

    assert mock_context.user_data["promo"]["discount_type"] == "percent"
    assert "Unesite vrednost" in mock_update.callback_query.edit_message_text.call_args[0][0]


@pytest.mark.asyncio
async def test_handle_promo_callback_cancel(sm, db_cfg):
    """handle_promo_callback cancels promotion creation."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.handlers.promotion import handle_promo_callback

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = "promo_discount:cancel"

    mock_context = MagicMock()
    mock_context.user_data = {"promo": {"title": "Letnja"}}
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await handle_promo_callback(mock_update, mock_context)

    mock_update.callback_query.edit_message_text.assert_awaited_once_with("Promocija otkazana.")
    assert "promo" not in mock_context.user_data


# ============================================================
# SLICE 10: Full flow - create promotion via commands
# ============================================================

@pytest.mark.asyncio
async def test_promotion_full_flow_create_and_remove(sm, db_cfg):
    """Full flow: create promotion via handlers directly (bypassing calendar mock)."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.decorators.owner_check import require_owner
    from src.handlers.promotion import (
        _save_promotion,
        cmd_remove_promotion,
    )

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 12345, "Šišanje", 30, 15.0)

    # Simulate the full flow by calling handlers directly
    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {
        "promo": {
            "title": "Letnja akcija",
            "start_date": date.today(),
            "end_date": date.today() + timedelta(days=7),
            "discount_type": "percent",
            "discount_value": 20.0,
            "service_ids": [service.id],
        }
    }

    # Step 1: Save promotion (final step of creation flow)
    mock_update.callback_query.data = "promo_final_confirm"
    with patch("src.handlers.promotion.load_config", return_value=db_cfg):
        await _save_promotion(mock_update, mock_context)

    # Verify promotion saved
    async with sm() as session:
        result = await session.execute(select(Promotion).where(Promotion.title == "Letnja akcija"))
        promo = result.scalar_one_or_none()
        assert promo is not None
        assert promo.discount_value == 20.0

        result = await session.execute(
            select(PromotionService.service_id).where(PromotionService.promotion_id == promo.id)
        )
        service_ids = {row[0] for row in result.all()}
        assert service.id in service_ids

    # Step 2: Remove promotion
    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = [str(promo.id)]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion.load_config", return_value=db_cfg), \
         patch("src.handlers.promotion._get_owner_db_id", return_value=12345):
        await require_owner(cmd_remove_promotion)(mock_update, mock_context)

    # Verify promotion removed
    async with sm() as session:
        result = await session.execute(select(Promotion).where(Promotion.id == promo.id))
        assert result.scalar_one_or_none() is None

        result = await session.execute(
            select(PromotionService).where(PromotionService.promotion_id == promo.id)
        )
        assert list(result.all()) == []

    mock_update.message.reply_text.assert_awaited_once()
    assert f"Promocija #{promo.id} obrisana" in mock_update.message.reply_text.call_args[0][0]

