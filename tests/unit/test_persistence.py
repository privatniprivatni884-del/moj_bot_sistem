from __future__ import annotations

import copy
import pickle
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from src.config import ServiceItem
from src.models.base import Base
from src.models.persistence import PersistenceEntry
from src.persistence import (
    SessionMakerProxy,
    conversation_key,
    decode_key,
    encode_key,
    parse_conversation_key,
    register_sessionmaker,
)
from src.services.guidance import GuidanceSession


def test_model_has_required_columns():
    names = {c.name for c in PersistenceEntry.__table__.columns}
    assert {"key", "data", "created_at", "updated_at"} <= names
    assert PersistenceEntry.__table__.primary_key.columns.keys() == ["key"]


def test_model_registered_in_base_metadata():
    assert "persistence_entry" in Base.metadata.tables


def test_encode_user_key():
    assert encode_key("user", 5718409587) == "user:5718409587"


def test_encode_chat_key():
    assert encode_key("chat", 8652030710) == "chat:8652030710"


def test_encode_bot_key():
    assert encode_key("bot") == "bot"


def test_encode_conv_key_with_none():
    assert encode_key("conv", "booking", 5718409587, None) == ("conv:booking:5718409587:_")


def test_decode_roundtrip():
    key = encode_key("user", 123)
    kind, parts = decode_key(key)
    assert kind == "user"
    assert parts == ["123"]


def test_conversation_key_roundtrip():
    encoded = conversation_key("booking", (5718409587, None))
    assert encoded == "conv:booking:5718409587:_"
    name, (chat_id, user_id) = parse_conversation_key(encoded)
    assert name == "booking"
    assert chat_id == 5718409587
    assert user_id is None


@pytest.fixture
async def db_persistence():
    from src.persistence import DBPersistence

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[PersistenceEntry.__table__])
    with patch("src.persistence.get_engine", return_value=engine):
        yield DBPersistence()
    await engine.dispose()


async def test_write_and_read(db_persistence):
    await db_persistence._write("user:123", b"data")
    assert await db_persistence._read("user:123") == b"data"


async def test_write_upsert(db_persistence):
    await db_persistence._write("user:123", b"one")
    await db_persistence._write("user:123", b"two")
    assert await db_persistence._read("user:123") == b"two"


async def test_read_missing_returns_none(db_persistence):
    assert await db_persistence._read("user:missing") is None


async def test_delete(db_persistence):
    await db_persistence._write("user:123", b"data")
    await db_persistence._delete("user:123")
    assert await db_persistence._read("user:123") is None


async def test_read_all_filters_by_prefix(db_persistence):
    await db_persistence._write("user:1", b"a")
    await db_persistence._write("chat:1", b"b")
    result = await db_persistence._read_all("user")
    assert result == {"user:1": b"a"}


async def test_pickle_roundtrip_dataclass():
    session = GuidanceSession(role="owner", flow="wizard", step="add_service")
    data = pickle.loads(pickle.dumps(session))
    assert data.step == "add_service"


async def test_pickle_roundtrip_pydantic():
    svc = ServiceItem(name="Šišanje", duration_minutes=30, price=15.0)
    data = pickle.loads(pickle.dumps(svc))
    assert data.name == "Šišanje"


async def test_get_user_data_empty_on_error(db_persistence):
    with patch.object(
        db_persistence,
        "_read_all",
        side_effect=Exception("db down"),
    ):
        result = await db_persistence.get_user_data()
    assert result == {}


async def test_get_bot_data_sanitizes_underscore(db_persistence):
    result = await db_persistence.get_bot_data()
    assert isinstance(result, dict)


async def test_update_bot_data_drops_underscore_keys(db_persistence):
    await db_persistence.update_bot_data({"_sessionmaker": object(), "owner_id": 123})
    assert await db_persistence.get_bot_data() == {"owner_id": 123}


async def test_migrate_no_file(tmp_path, db_persistence):
    from src.persistence import migrate_pickle

    result = await migrate_pickle(db_persistence, filepath=str(tmp_path / "missing.pkl"))
    assert result is False


async def test_migrate_with_file(tmp_path, db_persistence):
    from src.persistence import migrate_pickle

    pkl_path = tmp_path / "child_bot.pkl"
    content = {
        "user_data": {123: {"guidance": "wizard"}},
        "chat_data": {},
        "bot_data": {},
        "conversations": {},
    }
    pkl_path.write_bytes(pickle.dumps(content))
    result = await migrate_pickle(db_persistence, filepath=str(pkl_path))
    assert result is True
    assert not pkl_path.exists()
    data = await db_persistence.get_user_data()
    assert data == {123: {"guidance": "wizard"}}


async def test_migrate_corrupted(tmp_path, db_persistence):
    from src.persistence import migrate_pickle

    pkl_path = tmp_path / "child_bot.pkl"
    pkl_path.write_bytes(b"not-a-pickle")
    result = await migrate_pickle(db_persistence, filepath=str(pkl_path))
    assert result is False


def test_migrate_pickle_deletes_file_after_success(tmp_path):
    import asyncio
    from unittest.mock import AsyncMock

    from src.persistence import migrate_pickle

    pkl = tmp_path / "child_bot.pkl"
    pkl.write_bytes(
        pickle.dumps(
            {
                "user_data": {},
                "chat_data": {},
                "bot_data": {},
                "conversations": {},
            }
        )
    )
    mock_p = AsyncMock()
    result = asyncio.run(migrate_pickle(mock_p, filepath=str(pkl)))
    assert result is True
    assert not pkl.exists()


@pytest.fixture(autouse=True)
def _clean_sessionmaker_registry():
    import src.persistence as persistence_mod

    persistence_mod._SESSIONMAKER_REGISTRY.clear()
    yield
    persistence_mod._SESSIONMAKER_REGISTRY.clear()


def test_sessionmaker_proxy_deepcopy_safe():
    real_sm = MagicMock()
    register_sessionmaker("child", real_sm)
    bot_data = {
        "_sessionmaker": SessionMakerProxy("child"),
        "owner_id": 123,
    }
    cloned = copy.deepcopy(bot_data)
    assert cloned["owner_id"] == 123
    assert cloned["_sessionmaker"] is bot_data["_sessionmaker"]


def test_sessionmaker_proxy_pickle_roundtrip():
    real_sm = MagicMock()
    register_sessionmaker("child", real_sm)
    proxy = SessionMakerProxy("child")
    loaded = pickle.loads(pickle.dumps(proxy))
    assert loaded._key == "child"
    assert loaded() is real_sm.return_value


async def test_sessionmaker_proxy_async_context():
    real_sm = MagicMock()
    mock_session = AsyncMock()
    real_sm.return_value.__aenter__.return_value = mock_session
    register_sessionmaker("child", real_sm)

    async with SessionMakerProxy("child")() as session:
        assert session is mock_session


async def test_sessionmaker_proxy_forwards_kwargs():
    real_sm = MagicMock()
    mock_session = AsyncMock()
    real_sm.return_value.__aenter__.return_value = mock_session
    register_sessionmaker("child", real_sm)

    async with SessionMakerProxy("child")(expire_on_commit=False) as session:
        assert session is mock_session
    real_sm.assert_called_once_with(expire_on_commit=False)
