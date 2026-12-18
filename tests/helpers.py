"""Zajednički test helperi.

`SqliteDbCfg` je `DatabaseConfig` sa eksplicitnim `url_override`, da testovi
mogu da rade na privremenoj SQLite bazi bez PostgreSQL-a. Definisan je ovde
(umesto u svakom test modulu) da bi ga i unit i integration testovi delili.
"""

from __future__ import annotations

from src.config import DatabaseConfig
from src.models.base import Base


class SqliteDbCfg(DatabaseConfig):
    """`DatabaseConfig` čiji `url` može da se preusmeri na SQLite."""

    url_override: str = ""

    @property
    def url(self) -> str:
        return self.url_override or super().url


def _child_tables():
    """Vraća listu child tabela (tabele bez šeme) iz Base.metadata."""
    return [t for t in Base.metadata.sorted_tables if t.schema is None]
