# Analiza i preporuke — 2026-08-18

## OPŠTI PREGLED PROJEKTA

| Metrika | Vrednost |
|---------|----------|
| Ukupno Python fajlova | 152 (src) + 157 (tests) = 309 |
| Ukupno testova | 2,084 (100% green) |
| Test coverage | 93.58% (min 90%) |
| Python verzija | ≥ 3.11 |
| Arhitektura | 3-tier (Child → Father → Godfather) |
| DB | PostgreSQL 16 (multi-schema), SQLite za testove |
| AI | Groq LLM + CrewAI (multi-agent) |

---

## FAZA 1: SECURITY (KRITIČNO)

### 1.1 pickle.loads → JSON

**Fajl:** `src/persistence.py`

Pickle deserializacija predstavlja RCE rizik ako napadač pristupi bazi podataka. Svi `pickle.dumps`/`pickle.loads` pozivi se zamenjuju sa JSON serializacijom.

| Linija | Trenutno | Popravka |
|--------|----------|----------|
| 4 | `import pickle` | `import json` |
| 156 | `pickle.loads(v)` | `json.loads(v.decode("utf-8"))` |
| 165 | `pickle.loads(v)` | `json.loads(v.decode("utf-8"))` |
| 174 | `pickle.loads(raw)` | `json.loads(raw.decode("utf-8"))` |
| 190 | `pickle.loads(v)` | `json.loads(v.decode("utf-8"))` |
| 200 | `pickle.dumps(data)` | `json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")` |
| 208 | `pickle.dumps(data)` | `json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")` |
| 217 | `pickle.dumps(clean)` | `json.dumps(clean, ensure_ascii=False, default=str).encode("utf-8")` |
| 228 | `pickle.dumps(new_state)` | `json.dumps(new_state, ensure_ascii=False, default=str).encode("utf-8")` |
| 257 | `pickle.load(f)` | **OSTAJE** — jednokratna migracija iz .pkl fajla |

**SessionMakerProxy** (linije 25-43): `__getstate__`/`__setstate__` više ne trebaju za JSON. Dovoljno je dodati `SessionMakerProxy` u skip listu u `_sanitize_bot_data`:

```python
# Linija 131, prosiriti:
async def _sanitize_bot_data(self, data: dict) -> dict:
    return {
        k: v for k, v in data.items()
        if not k.startswith(_BOT_DATA_SKIP_PREFIXES)
        and not isinstance(v, SessionMakerProxy)
    }
```

**Migracija postojećih podataka:** Pokrenuti jednokratni script koji čita sve pickle redove iz `PersistenceEntry` i re-zapisuje ih kao JSON. Bez ovoga, `json.loads()` će baciti `JSONDecodeError` na starim podacima.

---

### 1.2 Odvojiti BOT_MASTER_KEY za enkripciju vs auth

**Problem:** Isti ključ se koristi za:
- AES-GCM enkripciju tokena (`src/security.py:8`)
- HMAC potpisivanje session cookie-a (`src/godfather/auth.py:19`)
- API autentifikaciju (`src/godfather/auth.py:64`)

**Rešenje:** Uvesti novi env var `FATHER_API_KEY` za API auth.

| Fajl | Linija | Promena |
|------|--------|---------|
| `.env.example` | novi red | `FATHER_API_KEY=` (random 64-char hex) |
| `src/config.py` | 100-101 | `godfather_raw["api_key"] = os.environ.get("FATHER_API_KEY", godfather_raw.get("api_key", ""))` |
| `src/godfather/auth.py` | 14-15 | `_get_api_key() -> str: return os.environ.get("FATHER_API_KEY", "")` |
| `src/godfather/auth.py` | 64 | `api_key = _get_api_key()` umesto `_get_master_key()` |
| `src/services/registry_client.py` | 54, 69, 101, 148, 182 | `os.environ.get("FATHER_API_KEY", "")` umesto `BOT_MASTER_KEY` |
| `src/services/godfather_forwarder.py` | 76 | `os.environ.get("FATHER_API_KEY", "")` |

`BOT_MASTER_KEY` ostaje samo za `security.py` (AES-GCM enkripcija).

---

### 1.3 Secure flag na session cookie

**Fajl:** `src/godfather/auth.py`, linija 26-33

```python
# TRENUTNO:
response.set_cookie(
    "godfather_sid",
    cookie_val,
    max_age=2592000,
    httponly=True,
    samesite="Lax",
    path="/",
)

# POPRAVKA — dodati secure=True (radi samo iza HTTPS proxy-a):
response.set_cookie(
    "godfather_sid",
    cookie_val,
    max_age=2592000,
    httponly=True,
    samesite="Lax",
    secure=True,    # <-- DODATI
    path="/",
)
```

**Napomena:** Ako server radi bez HTTPS (samo dev), `secure=True` će blokirati cookie na HTTP. Za dev okruženje dodati uslov:

```python
import os
secure = os.getenv("ENVIRONMENT", "dev") != "dev"
response.set_cookie(..., secure=secure, ...)
```

---

### 1.4 Maskirati password u DatabaseConfig.url

**Fajl:** `src/config.py`, linija 61-63

```python
# TRENUTNO:
@property
def url(self) -> str:
    return f"postgresql+asyncpg://{self.user}:{self.password}@{self.host}:{self.port}/{self.database}"

# POPRAVKA — dodati __repr__ bez passworda:
def __repr__(self) -> str:
    return f"DatabaseConfig(host={self.host!r}, port={self.port}, database={self.database!r}, db_schema={self.db_schema!r})"
```

Isto dodati `__str__` koji maskira password:

```python
def __str__(self) -> str:
    return f"postgresql+asyncpg://{self.user}:***@{self.host}:{self.port}/{self.database}"
```

---

### 1.5 Preimenovati ImportError senku

**Fajlovi:**
- `src/services/importer/validate.py:20`
- `src/services/importer/execute.py:26`

```python
# TRENUTNO (oba fajla):
ImportError = dict[str, Any]

# POPRAVKA:
ImportRow = dict[str, Any]
```

Zatim ažurirati sve referense u tim fajlovima (grep za `ImportError` → `ImportRow`).

---

## FAZA 2: DATA INTEGRITY

### 2.1 Float → Numeric za novčane kolone (7 kolona)

**Alembic migracija (nova):**

```python
# models/child.py — promeniti tipove:
# Linija 84:  Service.price:            Float → Numeric(10,2)
# Linija 107: Promotion.discount_value:  Float → Numeric(10,2)
# Linija 230: ClientHistory.total_spent: Float → Numeric(12,2)

# models/father.py — promeniti tipove:
# Linija 93:  DailyReport.revenue:              Float → Numeric(12,2)
# Linija 107: AnalyticsAggregate.total_revenue:  Float → Numeric(12,2)
# Linija 127: MonthlyReport.total_revenue:       Float → Numeric(12,2)
# Linija 213: AiCostLog.cost:                    Float → Numeric(10,4)
```

**Alembic migracija (DDL):**

```python
# Za svaku kolonu (postgres):
op.alter_column("services", "price", type_=Numeric(10,2), schema=SCHEMA)
# Za SQLite — batch_alter_table
```

---

### 2.2 ondelete CASCADE na ForeignKey-ovima (25 FK-ova u child.py)

**Svi FK-ovi u `models/child.py` nemaju `ondelete`.** DDL-level cascade nedostaje — ORM-level `cascade="all, delete-orphan"` postoji na nekim relationship-ima ali NE radi bez `Session.delete()` poziva.

**Rešenje — dodati `ondelete="CASCADE"` na sve ForeignKey-ove:**

| Linija | Tabela | Kolona | FK Target | ondelete |
|--------|--------|--------|-----------|----------|
| 23 | import_logs | owner_id | owners.id | CASCADE |
| 46 | import_appointment_logs | owner_id | owners.id | CASCADE |
| 80 | services | owner_id | owners.id | CASCADE |
| 101 | promotions | owner_id | owners.id | CASCADE |
| 120 | promotion_services | promotion_id | promotions.id | CASCADE |
| 123 | promotion_services | service_id | services.id | CASCADE |
| 129 | schedules | owner_id | owners.id | CASCADE |
| 139 | schedule_overrides | owner_id | owners.id | CASCADE |
| 150 | employees | owner_id | owners.id | CASCADE |
| 170 | employee_schedules | employee_id | employees.id | CASCADE |
| 181 | employee_services | employee_id | employees.id | CASCADE |
| 182 | employee_services | service_id | services.id | CASCADE |
| 191 | appointments | owner_id | owners.id | CASCADE |
| 192 | appointments | service_id | services.id | SET NULL |
| 193 | appointments | employee_id | employees.id | SET NULL |
| 206 | appointments | recurring_rule_id | recurring_rules.id | SET NULL |
| 225 | client_history | owner_id | owners.id | CASCADE |
| 241 | unmet_demands | owner_id | owners.id | CASCADE |
| 251 | feature_requests | owner_id | owners.id | CASCADE |
| 260 | locations | owner_id | owners.id | CASCADE |
| 269 | blacklist | owner_id | owners.id | CASCADE |
| 279 | child_bot_questions | owner_id | owners.id | CASCADE |
| 301 | child_bot_answers | question_id | child_bot_questions.id | CASCADE |
| 310 | knowledge_base | owner_id | owners.id | CASCADE |
| 333 | owner_notifications | owner_id | owners.id | CASCADE |

**Napomena:** Za `service_id` i `employee_id` u appointments koristiti `SET NULL` umesto `CASCADE` — ne želimo brisanje appointment-a ako se usluga/zaposleni obriše.

---

### 2.3 Preimenovati duplicate model imena

**Fajl:** `src/models/father.py`

| Trenutno | Novo ime | Razlog |
|----------|----------|--------|
| `AIInsight` (linija 23, tab=`ai_insights`) | `LegacyAIInsight` | Staro, ne koristi se aktivno |
| `AiInsight` (linija 166, tab=`f_ai_insights`) | `AIInsight` | Aktivno korišćen model |
| `AIDecision` (linija 34, tab=`ai_decisions`) | `LegacyAIDecision` | Staro |
| `AiDecision` (linija 179, tab=`f_ai_decisions`) | `AIDecision` | Aktivno |

Ili obrnuti smer — zavisi koji se koristi u aktivnom kodu. Prvo proveriti grep-om.

---

## FAZA 3: TEST INFRASTRUKTURA

### 3.1 Centralizovati fixture-ove

**Novi fajl:** `tests/conftest.py` (root nivo)

```python
import pytest
from unittest.mock import MagicMock, AsyncMock


@pytest.fixture
def mock_update():
    u = MagicMock()
    u.message = AsyncMock()
    u.message.from_user.id = 123
    u.message.text = ""
    u.message.args = []
    u.callback_query = MagicMock()
    u.callback_query.data = ""
    return u


@pytest.fixture
def mock_context():
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 456
    cfg.bot.timezone = "Europe/Belgrade"
    return cfg
```

Zatim ukloniti duplikate iz ~28 test fajlova. Svakom fajlu koji ima sopstvenu definiciju — ukloniti je, pytest će koristiti root conftest.

**Procena obima:** ~28 fajlova × 3 fixture-a = ~84 uklanjanja.

---

### 3.2 Flaky testovi (3)

| Test | Fajl | Problem | Rešenje |
|------|------|---------|---------|
| `test_employee_without_telegram_still_notifies_owner` | `test_booking.py:1144` | Shared state | Izolovati — dodati sopstveni mock session |
| Neimenovani | `test_child.py:269` | Shared state | Identifikovati shared mutable state |
| `test_employees_add_with_invite` | `test_employee_handlers.py:249` | Shared state | Dodati cleanup/teardown |

Sva 3 imaju komentar "passes individually, fails in suite" — znači da neki prethodni test menja globalni state koji utiče na njih.

---

### 3.3 Nedostajući testovi

| Modul | Trenutno | Prioritet |
|-------|----------|-----------|
| `src/services/timezone.py` | Nema test | LOW (8 linija) |
| `src/handlers/employee_services.py` | Nema test | MEDIUM (257 linija) |
| `src/handlers/schedule_period.py` | Nema test | MEDIUM |
| `src/bot/child/startup.py` | Nema test | HIGH (289 linija, kritičan startup) |

---

## FAZA 4: CODE QUALITY

### 4.1 Izvući `_get_owner_db_id` u shared utility

**Trenutno:** 5 identičnih definicija

| Linija | Fajl |
|--------|------|
| 22 | `src/handlers/services.py` |
| 22 | `src/handlers/client_commands.py` |
| 23 | `src/handlers/bulk_import/core.py` |
| 85 | `src/handlers/promotion.py` |
| 37 | `src/services/schedule_override_core.py` |

**Rešenje:** Novi fajl `src/handlers/_utils.py`:

```python
from sqlalchemy import select
from src.models.child import Owner

async def get_owner_db_id(sm, owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(
            select(Owner).where(Owner.telegram_id == owner_tg_id)
        )
        owner = result.scalar_one_or_none()
        return owner.id if owner else None
```

Zameniti sve 5 importa + definicije sa `from src.handlers._utils import get_owner_db_id`.

---

### 4.2 Izvući `_parse_time` u shared utility

**Trenutno:** 5 definicija, 3 različite implementacije

| Linija | Fajl | Safe? |
|--------|------|-------|
| 111 | `services/import_parser.py` | ✅ regex + validacija |
| 27 | `services/schedule_override_core.py` | ✅ try/except |
| 28 | `handlers/employee_schedule.py` | ✅ try/except |
| 24 | `handlers/edit/change.py` | ❌ NEMA error handling |
| 137 | `handlers/booking/queries.py` | ❌ NEMA error handling |

**Rešenje:** `src/services/_utils.py`:

```python
import re

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

def parse_time(time_str: str) -> tuple[int, int] | None:
    if not _TIME_RE.match(time_str):
        return None
    h, m = map(int, time_str.split(":"))
    return h, m
```

Zameniti sve 5 implementacija.

---

### 4.3 Shared aiohttp session

**Fajl:** `src/services/registry_client.py` — 4 mesta gde se kreira novi `ClientSession` (linije 83, 119, 163, 187).

**Rešenje:** Shared session na nivou modula:

```python
_session: aiohttp.ClientSession | None = None

async def _get_session() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=10)
        )
    return _session
```

Zameniti `async with aiohttp.ClientSession() as session:` sa `session = await _get_session()`.

---

### 4.4 Backup rotation

**Fajl:** `src/services/backup.py`

Dodati funkciju za brisanje starijih backup-ova:

```python
import os
from datetime import timedelta

BACKUP_RETENTION_DAYS = 30

def _rotate_backups() -> None:
    from src.services.timezone import now_aware
    cutoff = now_aware() - timedelta(days=BACKUP_RETENTION_DAYS)
    for f in BACKUP_DIR.glob("backup_*.sql"):
        if datetime.fromtimestamp(f.stat().st_mtime, tz=cutoff.tzinfo) < cutoff:
            f.unlink()
```

Pozvati na kraju `create_backup()` i `backup_schema()`.

---

### 4.5 Deprecated Markdown v1

**Fajl:** `src/services/telegram_sender.py:23`

```python
# TRENUTNO:
"parse_mode": "Markdown"

# POPRAVKA:
"parse_mode": "HTML"
```

---

### 4.6 Hardkodiran `"father1"`

**Fajl:** `src/services/godfather_forwarder.py`, linije 53, 161

```python
# TRENUTNO:
"father_id": "father1"

# POPRAVKA — učitati iz config-a:
father_id = app.get("_bot_id", "father1")
```

---

## FAZA 5: GREŠKE U LOGICI

### 5.1 Dead code u godfather_forwarder.py

**Fajl:** `src/services/godfather_forwarder.py:173`

```python
# TRENUTNO:
results.append({"id": fr.id, "success": True, "method": "api" if sent else "db"})

# Problem: u ovom bloku `sent` je UVEK True (ulazimo u if sent: blok)
# "db" grana NIKAD neće biti izvršena

# POPRAVKA — pratiti koji method je uspeo:
method = "api" if api_ok else "db"
results.append({"id": fr.id, "success": True, "method": method})
```

---

### 5.2 `process_guidance_input()` ne radi ništa

**Fajl:** `src/services/guidance.py:50-54`

```python
# TRENUTNO:
async def process_guidance_input(update, context) -> bool:
    session = context.user_data.get("guidance")
    if not session or not session.active:
        return False
    # ... nedostaje logika obrađivanja inputa

# Akcija: ili implementirati logiku ili ukloniti ako se ne koristi
```

---

### 5.3 Reminders učitavaju SVE appointment-е

**Fajl:** `src/services/reminders.py:50-58`

```python
# TRENUTNO — učitava SVE confirmed appointment-е bez vremenskog filtera:
result = await session.execute(
    select(Appointment)
    .options(joinedload(Appointment.service))
    .where(
        Appointment.status == "confirmed",
        Appointment.client_telegram_id.isnot(None),
    )
)

# POPRAVKA — filtrirati po datumu:
from datetime import date, timedelta
today = date.today()
window_end = today + timedelta(days=2)  # 24h unapred
result = await session.execute(
    select(Appointment)
    .options(joinedload(Appointment.service))
    .where(
        Appointment.status == "confirmed",
        Appointment.client_telegram_id.isnot(None),
        Appointment.appointment_date.between(today, window_end),
    )
)
```

---

## POŽELJAN REDOSLED RADA

| # | Faza | Procena vremena | Rizik |
|---|------|----------------|-------|
| 1 | 1.5 ImportError senka | 10 min | Nizak |
| 2 | 1.3 Secure cookie | 10 min | Nizak |
| 3 | 1.4 Mask password | 15 min | Nizak |
| 4 | 1.2 Odvojiti API key | 30 min | Srednji |
| 5 | 1.1 pickle → JSON | 1-2h | Visok (migracija podataka) |
| 6 | 2.1 Float → Numeric | 1h | Srednji (alembic) |
| 7 | 2.2 ondelete CASCADE | 1h | Srednji (alembic) |
| 8 | 4.1 shared _get_owner_db_id | 30 min | Nizak |
| 9 | 4.2 shared _parse_time | 30 min | Nizak |
| 10 | 3.1 shared fixtures | 1-2h | Nizak |
| 11 | 5.1-5.3 logic bugs | 1h | Srednji |
| 12 | 4.3 shared aiohttp session | 30 min | Nizak |
| 13 | 4.4 backup rotation | 15 min | Nizak |
| 14 | 4.5 Markdown v1 | 5 min | Nizak |
| 15 | 2.3 rename models | 30 min | Srednji |

**Ukupno:** ~8-10h rada

---

## DETALJNA INVENTURA PROBLEMA

### Security

| Problem | Lokacija | Opis |
|---------|----------|------|
| pickle.loads() na DB podacima | `persistence.py:163,172,181,197,264` | RCE rizik ako napadač pristupi DB |
| BOT_MASTER_KEY za 2 svrhe | `security.py` + `godfather/auth.py` | Isti ključ za enkripciju I API auth |
| Session cookie bez Secure flaga | `godfather/auth.py:22-33` | Session hijacking preko HTTP |
| DB password u plaintext URL-u | `config.py:62-63` | Ako se loguje = leak |
| ImportError senka | `importer/validate.py:20`, `importer/execute.py:26` | Sencira built-in exception |

### Data Integrity

| Problem | Lokacija | Opis |
|---------|----------|------|
| Float za novac | `child.py:84,107,230`, `father.py:93,107,127,213` | Floating-point preciznost |
| Nema ondelete cascade | `child.py` (25 FK-ova) | Orphan redovi nakon brisanja |
| JSON kao Text bez validacije | `child.py`, `father.py` (14 kolona) | Nema DB-level validacije |
| Duplicate model imena | `father.py` | `AIInsight`/`AiInsight`, `AIDecision`/`AiDecision` |

### Code Duplication

| Šta je duplirano | Gde | Koliko puta |
|-------------------|-----|-------------|
| `_get_owner_db_id()` | 4 handlera + 1 servis | 5x |
| `_parse_time()` | 3 servisa + 2 handlera | 5x (3 različite impl.) |
| `mock_update` / `mock_context` / `mock_cfg` | ~28 test fajlova | ~84x copy-paste |
| `aiohttp.ClientSession()` per-request | `registry_client.py` | 4x |

### Testovi

| Problem | Obim |
|---------|------|
| Extreme fixture duplikacija | ~28 fajlova |
| Nedostaju testovi za | `timezone.py`, `employee_services.py`, `schedule_period.py`, `startup.py` |
| 3 flaky testa | `test_booking.py`, `test_child.py`, `test_employee_handlers.py` |
| Veliki monolitski fajlovi | `test_edit.py` (1904), `test_booking.py` (1882), `test_bulk_import.py` (1797) |
| Integration/E2E ratio | 0.2% (samo 4 testa) |

### Ostalo

| Problem | Lokacija | Opis |
|---------|----------|------|
| 120+ `except Exception:` | Razni fajlovi | Tiho gutanje grešaka |
| Deprecated Markdown v1 | `telegram_sender.py:23` | Treba HTML ili MarkdownV2 |
| Hardkodiran `"father1"` | `godfather_forwarder.py:53,161` | Magic string |
| `process_guidance_input()` prazna | `guidance.py:50-54` | Nelogična funkcija |
| Reminders bez vremenskog filtera | `reminders.py:50-58` | Učitava SVE appointment-е |
| Backup bez rotacije | `backup.py` | Fajli se akumuliraju |
| Dead code | `godfather_forwarder.py:173` | `"db"` grana nikad neće biti izvršena |
| Timezone stripping | `client_history.py:121`, `importer_appointments.py:349` | `.replace(tzinfo=None)` |

---

## HEALTH SCORECARD

| Kategorija | Score | Max |
|------------|-------|-----|
| Security | 3/10 | 10 |
| Data Integrity | 6/10 | 10 |
| Test Coverage (unit) | 9/10 | 10 |
| Test Coverage (integration) | 2/10 | 10 |
| Error Handling | 4/10 | 10 |
| Code Duplication | 5/10 | 10 |
| Documentation | 3/10 | 10 |
| Type Safety | 9/10 | 10 |
| Dependency Mgmt | 9/10 | 10 |
| Async Patterns | 8/10 | 10 |
| **CELOKUPNO** | **58/100** | **100** |
