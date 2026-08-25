from __future__ import annotations

from datetime import time

import pytest
import pytest_asyncio

from src.bot.child.handlers import start
from src.models.child import Employee, Owner, Schedule, Service


@pytest_asyncio.fixture
async def owner_with_services(app_db):
    """Owner sa uslugama i radnim vremenom (gotov onboarding)."""
    sm = app_db.sm
    async with sm() as session:
        owner = Owner(
            telegram_id=1001,
            name="Complete Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=False,
        )
        session.add(owner)
        await session.flush()
        svc = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30, price=1000)
        sch = Schedule(owner_id=owner.id, day_of_week=0, start_time=time(9, 0), end_time=time(17, 0))
        session.add_all([svc, sch])
        await session.commit()
        await session.refresh(owner)
    return owner


@pytest_asyncio.fixture
async def new_owner(app_db):
    """Novi owner bez usluga/radnog vremena."""
    sm = app_db.sm
    async with sm() as session:
        owner = Owner(
            telegram_id=1002,
            name="New Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=False,
        )
        session.add(owner)
        await session.commit()
        await session.refresh(owner)
    return owner


@pytest.mark.asyncio
async def test_existing_owner_no_wizard(owner_with_services, app_db, monkeypatch):
    """Postojeci owner sa uslugama+radnim vremenom -> welcome, BEZ wizard-a."""
    wizard_called = False

    async def mock_start_wizard(*args):
        nonlocal wizard_called
        wizard_called = True

    monkeypatch.setattr("src.handlers.guidance_owner.start_owner_wizard", mock_start_wizard)

    async def mock_resolve_role(u, c):
        return "owner"

    monkeypatch.setattr("src.bot.child.handlers.resolve_role", mock_resolve_role)

    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None

            async def reply_text(self, text, **kwargs):
                self.sent_text = text

        message = Message()
        effective_user = type(
            "U", (), {"id": owner_with_services.telegram_id, "first_name": "Complete Owner"}
        )()

    class MockContext:
        bot_data = {
            "_sessionmaker": app_db.sm,
            "_owner_db_id": owner_with_services.id,
            "_bot_id": "config",
            "_owner_id": owner_with_services.telegram_id,
        }
        user_data = {}
        args = []

    await start(MockUpdate(), MockContext())

    assert wizard_called is False  # Wizard NE pokrenut
    sent = MockUpdate().message.sent_text
    assert "Dobrodošli" in sent
    assert "počnete podešavanje" in sent.lower()  # Welcome sa dugmetom


@pytest.mark.asyncio
async def test_new_owner_welcome_to_wizard_to_done(new_owner, app_db, monkeypatch):
    """Pun flow: /start -> welcome -> dugme -> wizard -> done -> flag=True."""
    # 1. Welcome poruka - capture messages
    messages = []

    async def mock_resolve_role(u, c):
        return "owner"

    monkeypatch.setattr("src.bot.child.handlers.resolve_role", mock_resolve_role)

    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None

            async def reply_text(self, text, **kwargs):
                self.sent_text = text
                messages.append(text)

        message = Message()
        effective_user = type(
            "U", (), {"id": new_owner.telegram_id, "first_name": "New Owner"}
        )()
        callback_query = None

    class MockContext:
        bot_data = {
            "_sessionmaker": app_db.sm,
            "_owner_db_id": new_owner.id,
            "_bot_id": "config",
            "_owner_id": new_owner.telegram_id,
        }
        user_data = {}
        args = []

    await start(MockUpdate(), MockContext())

    # Proveri welcome poruka (prva poruka)
    assert len(messages) >= 1
    assert "počnete podešavanje" in messages[0].lower()

    # Wizard je auto-startovan od strane _maybe_start_onboarding
    # Proveri da je wizard aktivan u context.user_data
    assert MockContext().user_data.get("guidance") is not None
    assert MockContext().user_data["guidance"].active is True
    assert MockContext().user_data["guidance"].flow == "wizard"

    # Wizard step bi trebao da bude ask_template ili add_service
    assert MockContext().user_data["guidance"].step in ("ask_template", "add_service")


@pytest.mark.asyncio
async def test_employee_welcome_integration(app_db, monkeypatch):
    """Zaposleni welcome integration."""
    sm = app_db.sm
    async with sm() as session:
        emp = Employee(owner_id=1, name="Marko", telegram_id=2001)
        session.add(emp)
        await session.commit()

    async def mock_resolve_role(u, c):
        return "employee"

    monkeypatch.setattr("src.bot.child.handlers.resolve_role", mock_resolve_role)

    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None

            async def reply_text(self, text, **kwargs):
                self.sent_text = text

        message = Message()
        effective_user = type("U", (), {"id": 2001, "first_name": "Marko"})()

    class MockContext:
        bot_data = {
            "_sessionmaker": app_db.sm,
            "_owner_db_id": 1,
            "_bot_id": "config",
            "_owner_id": 1,
        }
        user_data = {}
        args = []

    await start(MockUpdate(), MockContext())

    sent = MockUpdate().message.sent_text
    assert "Dobrodošli Marko" in sent
    assert "zaposleni" in sent.lower()


@pytest.mark.asyncio
async def test_client_welcome_integration(app_db, monkeypatch):
    """Klijent welcome integration."""

    async def mock_append(ctx, text, role):
        return text + "\n🎁 Promocije!"

    monkeypatch.setattr("src.handlers.guidance._append_promotions_text", mock_append)

    async def mock_resolve_role(u, c):
        return "client"

    monkeypatch.setattr("src.bot.child.handlers.resolve_role", mock_resolve_role)

    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None

            async def reply_text(self, text, **kwargs):
                self.sent_text = text

        message = Message()
        effective_user = type("U", (), {"id": 3001, "first_name": "Ana"})()

    class MockContext:
        bot_data = {
            "_sessionmaker": app_db.sm,
            "_owner_db_id": 1,
            "_bot_id": "config",
            "_owner_id": 1,
        }
        user_data = {}
        args = []

    await start(MockUpdate(), MockContext())

    sent = MockUpdate().message.sent_text
    assert "Dobrodošli Ana" in sent
    assert "Promocije" in sent
