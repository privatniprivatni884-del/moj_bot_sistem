"""update_bot_token DB-first (F1.4) — token živi u father.bot_registry.

Ruling (ledger Task 4): brief-ov jedini fajlijelje podeljen jer father_session
fixture postoji samo u tests/postgres/conftest.py (DGR-50 razlog).
"""

import pytest
from sqlalchemy import select

from src.models.father.bot_models import BotRegistry
from src.security import decrypt_token, encrypt_token

pytestmark = pytest.mark.postgres


def _db_cfg():
    from tests.postgres.conftest import db_cfg_from_url

    return db_cfg_from_url()


async def test_update_token_in_db_updates_row(father_session, bot_master_key):
    """Seed red -> update -> DB token se dešifruje u NOVIU vrednost."""
    from scripts.update_bot_token import update_token_in_db

    cipher_old = encrypt_token("111:STARI")
    async with father_session() as session:
        session.add(
            BotRegistry(
                bot_id="tst-upd",
                token_encrypted=cipher_old,
                owner_telegram_id=1,
                template="frizer",
            )
        )
        await session.commit()

    await update_token_in_db("tst-upd", "222:NOVI", _db_cfg())

    async with father_session() as session:
        row = (
            await session.execute(
                select(BotRegistry).where(BotRegistry.bot_id == "tst-upd")
            )
        ).scalar_one()
    assert decrypt_token(row.token_encrypted) == "222:NOVI"


async def test_update_token_in_db_unknown_bot_raises(father_session, bot_master_key):
    """Nepoznat bot -> ValueError sa hintom (kreiranje je preko create_bot/godfather)."""
    from scripts.update_bot_token import update_token_in_db

    with pytest.raises(ValueError, match="registry"):
        await update_token_in_db("nepostojeci-bot", "222:NOVI", _db_cfg())
