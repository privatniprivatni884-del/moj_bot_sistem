"""Postgres regresija za DGR-43: bot_publisher upisuje prave booleane.

Rationala: jedini postojeci testni backend je SQLite, koji za INTEGER 1/0 u
boolean kolonu tiho prodje. Postgres odbija (`psycopg` ne konvertuje int u
bool), pa je DGR-43 ostalo nevidljivo do zive produkcije. Ovaj test poziva
`create_bot` protiv pravog Postgresa i pada ako se booleani vrate na 1/0.

Fixture je u `tests/postgres/conftest.py` (vidi DGR-50 za zasto ne ide u
`tests/integration/`).
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from src.models.father.bot_models import BotRegistry

pytestmark = pytest.mark.postgres

BOT_ID = "test-dgr43"
FATHER_ID = "father-test"


async def test_create_bot_upisuje_prave_booleane(father_session, tmp_path, bot_master_key):
    """DGR-43: 1/0 umesto True/False pada na Postgresu (500 pre INSERT-a)."""
    from src.services.bot_publisher import create_bot

    father = (FATHER_ID, "http://127.0.0.1:8099", "father")

    with patch(
        "src.godfather.orchestrator.pick_father", new=AsyncMock(return_value=father)
    ):
        result = await create_bot(
            bot_id=BOT_ID,
            token=f"{uuid.uuid4().hex}:TESTTOKEN",
            owner_id=555000111,
            template="frizer",
            hosting="client",
            db_cfg=_db_cfg(),
            config_dir=tmp_path,
        )

    assert result["success"] is True, f"create_bot pao: {result}"

    async with father_session() as session:
        row = (
            await session.execute(select(BotRegistry).where(BotRegistry.bot_id == BOT_ID))
        ).scalar_one()

    for name in (
        "is_active",
        "cross_learning_enabled",
        "privacy_kb_propagation",
        "privacy_schedule_mining",
        "privacy_missing_service",
    ):
        assert getattr(row, name) is True, f"{name} nije True (dobio {getattr(row, name)!r})"
    assert row.cross_template_enabled is False, "cross_template_enabled nije False"
    assert row.father_id == FATHER_ID
    assert row.status == "active"
    assert row.token_encrypted, "token_encrypted prazan"


def _db_cfg():
    from tests.postgres.conftest import db_cfg_from_url

    return db_cfg_from_url()
