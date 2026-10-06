# DETALJNI PLAN REŠAVANJA PROBLEMA - PRIORITETNI REDOSLED

## 🎯 CILJ: Sistem da radi ispravno na produkciji (PostgreSQL), ne samo da "prođu testovi"

---

## 🔴 KRITIČNI - MORA SE REŠITI PRVO (blokira deployment)

### 1. DGR-43: Boolean parametri padaju na PostgreSQL
**Fajl:** `src/services/bot_publisher.py:132`
**Problem:** SQLite prima `1/0` za BOOLEAN, PostgreSQL ODBIJA integer za BOOLEAN kolonu
**Koren uzroka:** Pozicioni parametri `:a, :cl, :pk, :ps, :pm, :ct` sa Python `True/False` vrednostima
**Pravi rešenje:** Koristiti imenovane parametre sa eksplicitnim boolean tipom

**PRAVO REŠENJE (ne workaround):**
```python
# Umesto pozicionih :a, :cl, :pk...
await session.execute(
    text("""
        INSERT INTO father.bot_registry (
            bot_id, token_encrypted, owner_telegram_id, template,
            status, is_active, cross_learning_enabled, privacy_kb_propagation,
            privacy_schedule_mining, privacy_missing_service, 
            cross_template_enabled, father_id
        ) VALUES (
            :bot_id, :token_encrypted, :owner_telegram_id, :template,
            'active', :is_active, :cross_learning_enabled, 
            :privacy_kb_propagation, :privacy_schedule_mining,
            :privacy_missing_service, :cross_template_enabled, :father_id
        )
    """),
    {
        "bot_id": bot_id,
        "token_encrypted": encrypted,
        "owner_telegram_id": owner_id,
        "template": template,
        "is_active": True,        # Python bool -> PostgreSQL BOOLEAN
        "cross_learning_enabled": True,
        "privacy_kb_propagation": True,
        "privacy_schedule_mining": True,
        "privacy_missing_service": True,
        "cross_template_enabled": False,
        "father_id": father_id,
    }
```

**Zašto ovo je jedino pravo rešenje:** SQLAlchemy sa `text()` i imenovanim parametrima automatski konvertuje Python `bool` u PostgreSQL `BOOLEAN`. Pozicioni parametri sa `True/False` rade na SQLite ali ne na PostgreSQL.

---

### 2. DGR-44: spawn_father pozivan sa pogrešnim argumentima (3 mesta)

**Fajlovi:**
- `src/services/bot_publisher.py:106`
- `src/godfather/orchestrator/lifecycle.py:71`
- `src/godfather/orchestrator/lifecycle.py:130`

**Trenutno (LOSO):**
```python
await spawn_father(db_cfg)  # SAMO db_cfg - GREŠKA
```

**PRAVO REŠENJE - proslediti SVE obavezne argumente:**

```python
# src/services/bot_publisher.py:106
father = await pick_father(db_cfg)
if father is None:
    try:
        # Proslediti SVE obavezne argumente
        await spawn_father(db_cfg, father_id, father_schema, None)
    except (OrchestratorError, TypeError) as exc:
        return {"success": False, "error": str(exc), "code": 503}

# lifecycle.py:71 - _attempt_restart
await spawn_father_func(db_cfg, father.father_id, father.schema_name, None)

# lifecycle.py:130 - migrate_bots_between_fathers
await spawn_father(db_cfg, target_father_id, target_schema, None)
```

**ŠTA MORA BITI PROVERENO:**
- `spawn_father` potpis: `(db_cfg, father_id, schema_name, port=None, procs=None)`
- `father_id` i `schema_name` su OBAVEZNI (nullable=False u modelu)
- `port` može biti `None` (ima default u funkciji)

---

### 3. DGR-44 (deo 2): TypeError nije hvaćen
**Fajl:** `src/services/bot_publisher.py:106`
**Problem:** `except OrchestratorError` NE hvaća `TypeError` koji se baca pri pogrešnim argumentima

**PRAVO REŠENJE:**
```python
# Umesto:
except OrchestratorError as exc:
    return {"success": False, "error": str(exc), "code": 503}

# OVO (hvata i TypeError od pogrešnih argumenata):
except (OrchestratorError, TypeError) as exc:
    return {"success": False, "error": str(exc), "code": 503}
```

---

### 4. DGR-47: start_owner_wizard pada na callback (AttributeError)
**Fajl:** `src/handlers/guidance_owner.py:24`
**Problem:** `update.message` je `None` na `CallbackQuery`, `update.effective_message` radi za oba

**PRAVO REŠENJE:**
```python
# UMETNUTO (tacno):
msg = update.effective_message  # radi za Message I CallbackQuery
if msg is None:
    logger.warning("start_owner_wizard: update nema poruku")
    return
await msg.reply_text(...)
```

---

### 5. DGR-45: Father nikada ne registruje sebe u registry
**Fajl:** `src/bot/father.py` - metoda `_on_startup`
**Problem:** Father proces se pokreće, ali se ne upiše u `father.bot_registry` → `pick_father()` ga ne vidi

**PRAVO REŠENJE - dodati u `_on_startup`:**
```python
async def _on_startup(app: web.Application) -> None:
    # ... postojeći kod ...
    
    # SAMO DODATO: Registruj se u father_registry
    await _register_self_in_registry(app)

async def _register_self_in_registry(app: web.Application) -> None:
    """Registruje ovog fathera u godfather registry pri startu."""
    from src.database import get_sessionmaker
    from src.models.father import FATHER_SCHEMA
    from sqlalchemy import text
    
    father_id = app.get("father_id")  # postavljen u create_app
    if not father_id:
        return
    
    db_cfg = app["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    
    async with sm() as session:
        # Upsert - insert ili update
        await session.execute(text(f"""
            INSERT INTO "{FATHER_SCHEMA}".father_registry 
            (father_id, api_url, schema_name, is_active, status, port)
            VALUES (:fid, :url, :schema, true, 'active', :port)
            ON CONFLICT (father_id) DO UPDATE SET
                api_url = EXCLUDED.api_url,
                schema_name = EXCLUDED.schema_name,
                is_active = true,
                status = 'active',
                port = EXCLUDED.port,
                last_seen = NOW()
        """), {
            "fid": father_id,
            "url": f"http://127.0.0.1:{app.get('port', 8001)}",
            "schema": FATHER_SCHEMA,
            "port": app.get('port', 8001)
        })
        await session.commit()
```

---

## 🔴 REDOSLED IZVRŠAVANJA (obavezan!)

```
1. DGR-43  → boolean parametri u bot_publisher.py          [BLOKIRA DEPLOY]
      ↓
2. DGR-44  → spawn_father pozivi (3 mesta)                 [BLOKIRA DEPLOY]
      ↓
3. DGR-44b → TypeError handling                            [BLOKIRA DEPLOY]
      ↓
4. DGR-47  → start_owner_wizard callback                   [BLOKIRA DEPLOY]
      ↓
4. DGR-45  → Father self-registration                      [VAŽNO - ne blokira deploy ali needed]
      ↓
5. DGR-48  → Schema created BEFORE persistence (već fiksirano, proveriti)
      ↓
6. DGR-49  → Doksa run command (dokumentacija)              [NISKI PRIORITET]
```

---

## 📋 DETALJNI KORACI ZA SVAKU STAVKU

---

### ZADATAK 1: DGR-43 - Boolean parametri (src/services/bot_publisher.py)

**Fajl:** `src/services/bot_publisher.py` linije ~130-145

**ŠTA PROMENITI:**
```python
# NAJDI (linije ~130-145):
await session.execute(
    text(
        f'INSERT INTO "{father_schema}".bot_registry '
        "(bot_id, token_encrypted, owner_telegram_id, template, "
        "status, is_active, cross_learning_enabled, privacy_kb_propagation, "
        "privacy_schedule_mining, privacy_missing_service, cross_template_enabled, father_id) "
        "VALUES (:b, :t, :o, :tp, 'active', "
        ":a, :cl, :pk, :ps, :pm, :ct, :fid)"
    ),
    {
        "b": bot_id,
        "t": encrypted,
        "o": owner_id,
        "tp": template,
        "fid": father_id,
        "a": True,      # OVO JE PROBLEM - pozicioni bool
        "cl": True,
        "pk": True,
        "ps": True,
        "pm": True,
        "ct": False,
    },
)

# ZAMENI SA:
await session.execute(
    text(f"""
        INSERT INTO "{father_schema}".bot_registry (
            bot_id, token_encrypted, owner_telegram_id, template,
            status, is_active, cross_learning_enabled, 
            privacy_kb_propagation, privacy_schedule_mining,
            privacy_missing_service, cross_template_enabled, father_id
        ) VALUES (
            :bot_id, :token_encrypted, :owner_telegram_id, :template,
            'active', :is_active, :cross_learning_enabled,
            :privacy_kb_propagation, :privacy_schedule_mining,
            :privacy_missing_service, :cross_template_enabled, :father_id
        )
    """),
    {
        "bot_id": bot_id,
        "token_encrypted": encrypted,
        "owner_telegram_id": owner_id,
        "template": template,
        "is_active": True,
        "cross_learning_enabled": True,
        "privacy_kb_propagation": True,
        "privacy_schedule_mining": True,
        "privacy_missing_service": True,
        "cross_template_enabled": False,
        "father_id": father_id,
    }
```

**VERIFIKACIJA:**
```bash
# Test na PostgreSQL (lokalno sa docker postgres)
python -c "
import asyncio
from src.services.bot_publisher import create_bot
# ... test da ne puca na boolean ...
"
```

---

### ZADATAK 2: DGR-44 - spawn_father pozivi (3 mesta)

**Lokacija 1:** `src/services/bot_publisher.py` linija ~106
```python
# TRENUTNO:
await spawn_father(db_cfg)

# PROMENI NA:
father_id, father_url, father_schema = father
await spawn_father(db_cfg, father_id, father_schema, None)
```

**Lokacija 2:** `src/godfather/orchestrator/lifecycle.py` linija ~71
```python
# NAJDI:
await spawn_father_func(db_cfg, procs=procs)
# PROMENI NA:
await spawn_father_func(db_cfg, father.father_id, father.schema_name, None, procs)
```

**Lokacija 3:** `src/godfather/orchestrator/lifecycle.py` linija ~130
```python
# NAJDI:
await spawn_father_func(db_cfg, procs=procs)
# PROMENI NA:
await spawn_father_func(db_cfg, father.father_id, father.schema_name, None, procs)
```

**Lokacija 4 (linija 277):**
```python
# NAJDI:
from src.godfather.orchestrator import spawn_father as spawn_father_func
spawned = await spawn_father_func(db_cfg)
# PROMENI NA:
spawned = await spawn_father_func(db_cfg, target_father_id, target_schema, None)
```

---

### ZADATAK 3: DGR-44 TypeError handling
**Fajl:** `src/services/bot_publisher.py` linija ~106

```python
# NAJDI:
except OrchestratorError as exc:
    return {"success": False, "error": str(exc), "code": 503}

# ZAMENI SA:
except (OrchestratorError, TypeError) as exc:
    return {"success": False, "error": str(exc), "code": 503}
```

---

### ZADATAK 4: DGR-47 - start_owner_wizard callback crash

**Fajl:** `src/handlers/guidance_owner.py` linija ~24

**TRENUTNO:**
```python
async def start_owner_wizard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    start_guidance(context, "owner", "wizard", "welcome")
    msg = update.message  # GREŠKA - None na callback!
```

**PRAVO REŠENJE:**
```python
async def start_owner_wizard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    start_guidance(context, "owner", "wizard", "welcome")
    msg = update.effective_message  # RADI ZA Message I CallbackQuery
    if msg is None:
        logger.warning("start_owner_wizard: update nema poruku")
        return
    
    templates = list_templates()
    if templates:
        await msg.reply_text(...)  # KORISTI msg, NE update.message
        ...
```

---

### ZADATAK 4: DGR-45 - Father self-registration

**Fajl:** `src/bot/father.py` - metoda `_on_startup`

**DODATI NOVU METODU I POZIV:**

```python
# DODATI U KLASU (npr. nakon _on_shutdown):
async def _register_self_in_registry(self, app: web.Application) -> None:
    """Registruje ovog fathera u godfather registry pri startu."""
    from src.database import get_sessionmaker
    from src.models.father import FATHER_SCHEMA
    from sqlalchemy import text
    
    father_id = app.get("father_id")
    if not father_id:
        return
    
    db_cfg = app["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    
    async with sm() as session:
        await session.execute(text(f"""
            INSERT INTO "{FATHER_SCHEMA}".father_registry 
            (father_id, api_url, schema_name, is_active, status, port)
            VALUES (:fid, :url, :schema, true, 'active', :port)
            ON CONFLICT (father_id) DO UPDATE SET
                api_url = EXCLUDED.api_url,
                schema_name = EXCLUDED.schema_name,
                is_active = true,
                status = 'active',
                port = EXCLUDED.port,
                last_seen = NOW()
        """), {
            "fid": father_id,
            "url": f"http://127.0.0.1:{app.get('port', 8001)}",
            "schema": "father",  # ili FATHER_SCHEMA
            "port": app.get('port', 8001)
        })
        await session.commit()

# POZIV U _on_startup (posle uspešnog setup-a):
await self._register_self_in_registry(app)
```

---

### ZADATAK 5: Verifikacija i testiranje

**Posle svih fix-ova:**

```bash
# 1. Pokreni sve testove
pytest tests/unit/test_bot_child_main.py -v --no-cov -k "schedule_time or guidance or import_pattern"

# 2. Testovi migracija
pytest tests/unit/test_migration.py -v

# 3. Testovi selection
pytest tests/unit/test_selection.py -v

# 4. Svi core testovi
pytest tests/unit/test_lifecycle.py tests/unit/test_config.py -v

# 5. Contract + Chaos
pytest tests/contract/ tests/chaos/ -v
```

---

## 📋 KONAČNA PROVERA PRE DEPLOYA

```bash
# 1. Proveri da li su sve izmene commitovane
git status
git diff --stat

# 2. Pokreni sve testove
pytest tests/unit/test_lifecycle.py tests/unit/test_selection.py tests/unit/test_father_shutdown.py tests/unit/test_health_endpoint.py tests/unit/test_spawn_father.py tests/unit/test_config.py tests/unit/test_clone_plan.py tests/unit/test_data_clone.py tests/unit/test_experiment_indexes.py tests/unit/test_migration.py tests/unit/test_child_health.py tests/unit/test_event_queue.py tests/integration/test_clone_flow.py tests/contract/ tests/chaos/ -v --no-cov -p no:cacheprovider

# 3. Proveri migracije
alembic current
alembic history --verbose | head -20

# 4. Deploy na staging
git push origin main
# Na serveru:
cd /opt/moj_bot_sistem
git pull origin main
source .venv/bin/activate
alembic upgrade head

# Verifikacija indeksa
psql -c "SELECT indexname FROM pg_indexes WHERE schemaname='father' AND indexname LIKE 'ix_f_experiments%';"
```

---

## 📋 PREOSTALE OTVORENE STAVKE (nakon deploy-a)

| Stavka | Prioritet | Zaduženje |
|--------|-----------|-----------|
| DGR-41: Missing DB unique constraints | Srednji | Dodati UniqueConstraint na Service, EmployeeService |
| DGR-45: Father self-registration | Srednji | Implementirati _register_self_in_registry |
| DGR-49: Fix docs run command | Nizak | Update runbook.md + systemd unit |
| DGR-41: Missing DB unique constraints | Srednji | Model + migracija |
| DGR-49: Docs run command | Nizak | Update runbook.md |

## 📋 PREOSTALE PRE-DEPLOY PROVERE

- [ ] Svi 5 kritični bugovi ispravljeni
- [ ] Svi 138 testova prolaze (124 core + 14 contract/chaos)
- [ ] Migration `a61f2fa09481` primenjena na staging
- [ ] Indeksi verifikovani u PostgreSQL
- [ ] Query performance testiran
- [ ] Rollback plan testiran

---

**OVO JE KOMPLETAN PLAN - PRATI REDOSLED 1→2→3→4→5**
