from unittest.mock import AsyncMock, MagicMock

import pytest

from src.commands.registry import registry


@pytest.mark.asyncio
async def test_add_location_creates_row():
    from src.handlers.locations import cmd_add_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["Salon", "Bulevar 1"]
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}
    sm = MagicMock()
    context.bot_data["_sessionmaker"] = sm
    session = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute = AsyncMock(return_value=result)
    session.add = MagicMock()
    session.commit = AsyncMock()
    sm.return_value.__aenter__.return_value = session

    await cmd_add_location(update, context)

    session.add.assert_called_once()
    text = update.message.reply_text.call_args[0][0]
    assert "Salon" in text


@pytest.mark.asyncio
async def test_add_location_missing_args():
    from src.handlers.locations import cmd_add_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = []
    context.bot_data = {}
    await cmd_add_location(update, context)
    text = update.message.reply_text.call_args[0][0]
    assert "/dodaj_lokaciju" in text


@pytest.mark.asyncio
async def test_add_location_already_exists():
    from src.handlers.locations import cmd_add_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["Salon"]
    sm = MagicMock()
    context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}
    session = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = MagicMock()
    session.execute = AsyncMock(return_value=result)
    sm.return_value.__aenter__.return_value = session

    await cmd_add_location(update, context)

    session.add.assert_not_called()
    text = update.message.reply_text.call_args[0][0]
    assert "već postoji" in text


@pytest.mark.asyncio
async def test_add_location_no_db():
    from src.handlers.locations import cmd_add_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["Salon"]
    context.bot_data = {}
    await cmd_add_location(update, context)
    text = update.message.reply_text.call_args[0][0]
    assert "baza podataka" in text


@pytest.mark.asyncio
async def test_list_locations_empty():
    from src.handlers.locations import cmd_list_locations

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}
    sm = MagicMock()
    context.bot_data["_sessionmaker"] = sm
    session = MagicMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=result)
    sm.return_value.__aenter__.return_value = session

    await cmd_list_locations(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "Nema lokacija" in text


@pytest.mark.asyncio
async def test_list_locations_returns_active():
    from src.handlers.locations import cmd_list_locations

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}
    sm = MagicMock()
    context.bot_data["_sessionmaker"] = sm
    session = MagicMock()
    loc = MagicMock()
    loc.name = "Salon"
    loc.address = "Bulevar 1"
    result = MagicMock()
    result.scalars.return_value.all.return_value = [loc]
    session.execute = AsyncMock(return_value=result)
    sm.return_value.__aenter__.return_value = session

    await cmd_list_locations(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "Lokacije" in text
    assert "Salon" in text


@pytest.mark.asyncio
async def test_list_locations_no_db():
    from src.handlers.locations import cmd_list_locations

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {}
    await cmd_list_locations(update, context)
    text = update.message.reply_text.call_args[0][0]
    assert "baza podataka" in text


@pytest.mark.asyncio
async def test_remove_location_deactivates():
    from src.handlers.locations import cmd_remove_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["Salon"]
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}
    sm = MagicMock()
    context.bot_data["_sessionmaker"] = sm
    session = MagicMock()
    loc = MagicMock()
    loc.name = "Salon"
    result = MagicMock()
    result.scalar_one_or_none.return_value = loc
    session.execute = AsyncMock(return_value=result)
    session.commit = AsyncMock()
    sm.return_value.__aenter__.return_value = session

    await cmd_remove_location(update, context)

    assert loc.is_active is False
    session.commit.assert_awaited()


@pytest.mark.asyncio
async def test_remove_location_missing_args():
    from src.handlers.locations import cmd_remove_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = []
    context.bot_data = {}
    await cmd_remove_location(update, context)
    text = update.message.reply_text.call_args[0][0]
    assert "/obrisi_lokaciju" in text


@pytest.mark.asyncio
async def test_remove_location_not_found():
    from src.handlers.locations import cmd_remove_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["Salon"]
    sm = MagicMock()
    context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}
    session = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute = AsyncMock(return_value=result)
    sm.return_value.__aenter__.return_value = session

    await cmd_remove_location(update, context)

    text = update.message.reply_text.call_args[0][0]
    assert "ne postoji" in text


@pytest.mark.asyncio
async def test_remove_location_no_db():
    from src.handlers.locations import cmd_remove_location

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["Salon"]
    context.bot_data = {}
    await cmd_remove_location(update, context)
    text = update.message.reply_text.call_args[0][0]
    assert "baza podataka" in text


def test_location_commands_registered_owner_only():
    for cid in ("add_location", "list_locations", "remove_location"):
        spec = registry.get(cid)
        assert spec is not None, cid
        assert spec.owner_only is True, cid
        assert spec.bot == "child", cid
        assert spec.category == "lokacije", cid


def test_location_commands_lookup_sr_en():
    assert registry.lookup("dodaj_lokaciju").id == "add_location"
    assert registry.lookup("add_location").id == "add_location"
    assert registry.lookup("lista_lokacija").id == "list_locations"
    assert registry.lookup("list_locations").id == "list_locations"
    assert registry.lookup("obrisi_lokaciju").id == "remove_location"
    assert registry.lookup("remove_location").id == "remove_location"


def test_locations_in_zaposleni_section():
    from src.bot.child.owner_menus import _owner_categories

    assert "lokacije" in _owner_categories("zaposleni")
