# Python Coding Style (adapted from ECC)

Ekstenzija `ecc/CODING-STYLE.md` za Python.

## Standardi
- **PEP 8** — uvek
- **Type annotations** — na svim funkcijama i metodama
- **Async/await** — korektno kroz ceo stack (asyncpg, python-telegram-bot)

## Imutabilnost
```python
from dataclasses import dataclass

@dataclass(frozen=True)
class Appointment:
    id: int
    client_name: str
    service: str
```

## Formatiranje
- **black** za formatiranje
- **isort** za import-e
- **ruff** za linting

## Python specifično za projekat
- `async def` za sve bot handler-e (python-telegram-bot v21+)
- SQLAlchemy 2.0 `async session` with `asyncpg`
- Alembic za migracije
