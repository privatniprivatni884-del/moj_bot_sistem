
from src.models.base import Base

FATHER_SCHEMA = "father"

_bound_schema = FATHER_SCHEMA
_father_tables: list = []


def rebind_father_schema(schema: str) -> str:
    """Mutira Table.schema svih father tabela na datu šemu.

    Pozvati JEDNOM pri startu father procesa pre ijednog upita — SQL se
    kompajlira lazy pa svi kasniji upiti idu u novu šemu. Idempotentan;
    baca ValueError za neispravno ime ili nekonzistentno stanje metapodataka.
    """
    global _bound_schema, _father_tables
    if (
        not schema
        or not schema.isascii()
        or not all(c.isalnum() or c == "_" for c in schema)
        or schema[0].isdigit()
    ):
        raise ValueError(f"neispravno ime šeme: {schema!r}")

    if schema == _bound_schema:
        return schema
    if not _father_tables:
        _father_tables = [
            t for t in Base.metadata.tables.values() if t.schema == _bound_schema
        ]
        if not _father_tables:
            raise ValueError(f"nijedna father tabela nije na šemi {_bound_schema!r}")
    inconsistent = sorted(t.name for t in _father_tables if t.schema != _bound_schema)
    if inconsistent:
        raise ValueError(f"nekonzistentno stanje tabela: {inconsistent}")
    for table in _father_tables:
        table.schema = schema
    _bound_schema = schema
    return schema


def ensure_father_tables():
    global _father_tables, _bound_schema
    if not _father_tables:
        _father_tables = [
            t for t in Base.metadata.tables.values() if t.schema == _bound_schema
        ]
    return _father_tables
