"""Token resolver — DB-first izvor šifrovanih tokena (F1.1).

Review focus #4: resolver traži PRAVU šemu (father); 0 redova -> None, ne izuzetak.
"""

import pytest

from src.models.father.bot_models import BotRegistry
from src.security import encrypt_token

pytestmark = pytest.mark.postgres


def _db_cfg():
    from tests.postgres.conftest import db_cfg_from_url

    return db_cfg_from_url()


async def test_fetch_returns_ciphertext(father_session, bot_master_key):
    """Seed red u father.bot_registry -> fetch vraća TAJ šifrat."""
    from src.services.token_resolver import fetch_token_encrypted_from_db

    cipher = encrypt_token("123:ABC")
    async with father_session() as session:
        session.add(
            BotRegistry(
                bot_id="tst-frizer",
                token_encrypted=cipher,
                owner_telegram_id=1,
                template="frizer",
            )
        )
        await session.commit()

    result = await fetch_token_encrypted_from_db("tst-frizer", _db_cfg())
    assert result == cipher


async def test_fetch_unknown_bot_returns_none(father_session, bot_master_key):
    """Nepostojeci bot -> None, BEZ izuzetka (review focus #4)."""
    from src.services.token_resolver import fetch_token_encrypted_from_db

    result = await fetch_token_encrypted_from_db("nepostojeci-bot", _db_cfg())
    assert result is None
