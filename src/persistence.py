from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete as sa_delete
from sqlalchemy import select
from telegram.ext import BasePersistence, PersistenceInput

from src.database import get_engine
from src.models.persistence import PersistenceEntry
from src.services.serialization import json_dumps, json_loads

logger = logging.getLogger(__name__)

_BOT_DATA_SKIP_PREFIXES = ("_",)

_NONE_MARKER = "_"

_SESSIONMAKER_REGISTRY: dict[str, object] = {}


class SessionMakerProxy:
    """Deepcopy/pickle-safe stand-in for ``async_sessionmaker`` in ``bot_data``.

    PTB's persistence updater deepcopies ``bot_data`` before handing it over to
    persistence; a raw ``async_sessionmaker`` references an ``AsyncEngine`` and
    cannot be deepcopied/pickled, which crashes the updater silently. This proxy
    holds only a registry key, so it survives both ``copy.deepcopy`` and
    ``pickle`` while still delegating ``__call__`` to the real sessionmaker.
    """

    __slots__ = ("_key",)

    def __init__(self, key: str) -> None:
        self._key = key

    def __call__(self, *args, **kwargs):
        return _SESSIONMAKER_REGISTRY[self._key](*args, **kwargs)

    def __deepcopy__(self, memo):
        return self

    def __reduce_ex__(self, protocol):
        raise TypeError("SessionMakerProxy cannot be pickled. Use JSON serialization instead.")


def register_sessionmaker(key: str, sm) -> SessionMakerProxy:
    """Store the real sessionmaker in a module registry, return its proxy."""
    _SESSIONMAKER_REGISTRY[key] = sm
    return SessionMakerProxy(key)


def encode_key(kind: str, *parts) -> str:
    if not parts:
        return kind
    str_parts = [str(p) if p is not None else _NONE_MARKER for p in parts]
    return f"{kind}:{':'.join(str_parts)}"


def decode_key(key: str) -> tuple[str, list[str]]:
    kind, *parts = key.split(":")
    return kind, parts


def conversation_key(name: str, key: tuple) -> str:
    return encode_key("conv", name, *key)


def parse_conversation_key(encoded: str) -> tuple[str, tuple]:
    kind, name, chat_id, user_id = encoded.split(":")
    assert kind == "conv"
    return name, (
        None if chat_id == _NONE_MARKER else int(chat_id),
        None if user_id == _NONE_MARKER else int(user_id),
    )


class DBPersistence(BasePersistence):
    store_data = PersistenceInput(
        user_data=True,
        chat_data=True,
        bot_data=True,
        callback_data=False,
    )
    update_interval = 60

    def __init__(self, db_cfg=None) -> None:
        super().__init__(
            store_data=self.store_data,
            update_interval=self.update_interval,
        )
        self._db_cfg = db_cfg

    async def _ensure_table(self) -> None:
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: PersistenceEntry.__table__.create(sync_conn, checkfirst=True)
            )

    async def _write(self, key: str, data: bytes) -> None:
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            await conn.execute(sa_delete(PersistenceEntry).where(PersistenceEntry.key == key))
            await conn.execute(PersistenceEntry.__table__.insert().values(key=key, data=data))

    async def _read(self, key: str) -> bytes | None:
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            row = await conn.execute(
                select(PersistenceEntry.data).where(PersistenceEntry.key == key)
            )
            return row.scalar_one_or_none()

    async def _delete(self, key: str) -> None:
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            await conn.execute(sa_delete(PersistenceEntry).where(PersistenceEntry.key == key))

    async def _read_all(self, kind: str) -> dict[str, bytes]:
        prefix = f"{kind}:"
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            rows = await conn.execute(
                select(PersistenceEntry.key, PersistenceEntry.data).where(
                    PersistenceEntry.key.like(f"{prefix}%")
                )
            )
            return {key: data for key, data in rows.all()}

    async def _sanitize_bot_data(self, data: dict) -> dict:
        return {
            k: v for k, v in data.items()
            if not k.startswith(_BOT_DATA_SKIP_PREFIXES)
            and not isinstance(v, SessionMakerProxy)
        }

    async def _maybe_cleanup(self) -> None:
        if random.random() < 0.01:
            await self._cleanup_expired()

    async def _cleanup_expired(self) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=180)
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            try:
                await conn.execute(
                    sa_delete(PersistenceEntry).where(PersistenceEntry.updated_at < cutoff)
                )
            except TypeError:
                await conn.execute(
                    sa_delete(PersistenceEntry).where(
                        PersistenceEntry.updated_at < cutoff.replace(tzinfo=None)
                    )
                )

    async def get_user_data(self):
        await self._ensure_table()
        try:
            raw = await self._read_all("user")
            return {int(k.split(":", 1)[1]): json_loads(v) for k, v in raw.items()}
        except Exception as exc:
            logger.error("get_user_data failed: %s", exc)
            return {}

    async def get_chat_data(self):
        await self._ensure_table()
        try:
            raw = await self._read_all("chat")
            return {int(k.split(":", 1)[1]): json_loads(v) for k, v in raw.items()}
        except Exception as exc:
            logger.error("get_chat_data failed: %s", exc)
            return {}

    async def get_bot_data(self):
        await self._ensure_table()
        try:
            raw = await self._read("bot")
            return json_loads(raw) if raw else {}
        except Exception as exc:
            logger.error("get_bot_data failed: %s", exc)
            return {}

    async def get_callback_data(self):
        return None

    async def get_conversations(self, name):
        await self._ensure_table()
        try:
            raw = await self._read_all("conv")
            result = {}
            for k, v in raw.items():
                conv_name, key = parse_conversation_key(k)
                if conv_name == name:
                    result[key] = json_loads(v)
            return result
        except Exception as exc:
            logger.error("get_conversations failed: %s", exc)
            return {}

    async def update_user_data(self, user_id, data) -> None:
        try:
            await self._ensure_table()
            await self._maybe_cleanup()
            await self._write(encode_key("user", user_id), json_dumps(data))
        except Exception as exc:
            logger.error("update_user_data failed: %s", exc)

    async def update_chat_data(self, chat_id, data) -> None:
        try:
            await self._ensure_table()
            await self._maybe_cleanup()
            await self._write(encode_key("chat", chat_id), json_dumps(data))
        except Exception as exc:
            logger.error("update_chat_data failed: %s", exc)

    async def update_bot_data(self, data) -> None:
        try:
            await self._ensure_table()
            await self._maybe_cleanup()
            clean = await self._sanitize_bot_data(data)
            await self._write("bot", json_dumps(clean))
        except Exception as exc:
            logger.error("update_bot_data failed: %s", exc)

    async def update_callback_data(self, data) -> None:
        pass

    async def update_conversation(self, name, key, new_state) -> None:
        try:
            await self._ensure_table()
            await self._maybe_cleanup()
            await self._write(conversation_key(name, key), json_dumps(new_state))
        except Exception as exc:
            logger.error("update_conversation failed: %s", exc)

    async def drop_user_data(self, user_id) -> None:
        await self._delete(encode_key("user", user_id))

    async def drop_chat_data(self, chat_id) -> None:
        await self._delete(encode_key("chat", chat_id))

    async def refresh_user_data(self, user_id, user_data):
        return await self.get_user_data()

    async def refresh_chat_data(self, chat_id, chat_data):
        return await self.get_chat_data()

    async def refresh_bot_data(self, bot_data) -> None:
        return None

    async def flush(self) -> None:
        return None


async def migrate_pickle(persistence, filepath="data/child_bot.pkl") -> bool:
    path = Path(filepath)
    if not path.exists():
        return False
    try:
        with path.open("rb") as f:
            import pickle
            content = pickle.load(f)
        user_data = content.get("user_data", {})
        chat_data = content.get("chat_data", {})
        bot_data = content.get("bot_data", {})
        conversations = content.get("conversations", {})
        for user_id, data in user_data.items():
            await persistence.update_user_data(user_id, data)
        for chat_id, data in chat_data.items():
            await persistence.update_chat_data(chat_id, data)
        await persistence.update_bot_data(bot_data)
        for (name, key), state in conversations.items():
            await persistence.update_conversation(name, key, state)
        path.unlink()
        return True
    except Exception as exc:
        logger.error("migrate_pickle failed: %s", exc)
        return False
