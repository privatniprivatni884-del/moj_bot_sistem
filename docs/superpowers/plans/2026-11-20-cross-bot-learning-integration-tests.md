# Cross-Bot Learning Integration Tests — Plan

**Datum:** 2026-11-20  
**Izvor:** `tests/unit/test_botops_cross_bot_learning.py` (mock testovi)  
**Cilj:** Zamena mock testova sa pravim integracionim testovima na SQLite/PostgreSQL bazi  
**Backlog:** `docs/superpowers/backlog.md` sekcija `[2026-11-17] Code Quality Improvements` → Sprint 2+

---

## Problem

Trenutni unit testovi (`test_botops_cross_bot_learning.py`) koriste `MockAsyncSession` i `MagicMock`:
- Ne testiraju prave SQL upite
- Ne proveravaju da li modeli zaista postoje u bazi (`KnowledgeBase`, `BotRegistry`)
- Ne hvataju FK constraints, indekse, migracije
- Lažan osećaj sigurnosti (testovi prolaze, a kod ne radi sa pravom bazom)

---

## Rešenje: Integracioni Testovi sa Pravom Bazom

Koristi isti pattern kao postojeći integracioni testovi (`tests/integration/test_cross_template_lifecycle.py`):
- SQLite in-memory (`sqlite+aiosqlite:///:memory:`)
- Schema stripping (uklanja `father` schema iz tabela za testove)
- Prav SQLAlchemy engine + sessionmaker
- `monkeypatch` za `get_sessionmaker` da vrati test sessionmaker

---

## Plan Implementacije

### Faza 1: Kreiranje Test Fajla
**Fajl:** `tests/integration/test_cross_bot_learning_integration.py`

**Test scenariji (mapiranje sa unit testova):**
1. `test_find_similar_bots_by_template` - pronalazak sličnih botova po template-u
2. `test_find_similar_bots_by_industry` - pronalazak sličnih botova po industriji
3. `test_propagate_kb_update_to_similar_bots` - propagacija KB ažuriranja
4. `test_propagate_kb_update_excludes_source` - source bot se isključuje
5. `test_share_anomaly_pattern` - deljenje anomaly pattern-a
6. `test_disabled_cross_bot_learning` - onemogućen cross-bot learning
7. `test_min_confidence_filter` - filter po minimalnom confidence-u
8. `test_cross_bot_learning_initialization` - inicijalizacija sa config-om
9. `test_default_config_values` - default vrednosti
10. `test_custom_config_values` - custom vrednosti

### Faza 2: Test Infrastructure (Fixtures)

```python
# Fixture: db_ctx (SQLite in-memory sa schema stripping)
# Fixture: cross_bot_learning (prav instanca sa test sessionmaker)
# Fixture: test_bots (prav BotRegistry zapisi u bazi)
```

### Faza 3: Helper Funkcije
- `_make_bot()` - kreira BotRegistry zapis
- `_make_kb_entry()` - kreira KnowledgeBase zapis
- `_make_cross_bot_learning()` - instancira CrossBotLearning sa test sessionmaker

### Faza 4: Verifikacija
- Svi 10 testova prolaze
- Pokrenuti sa `pytest tests/integration/test_cross_bot_learning_integration.py -v`
- Proveriti da rade i sa PostgreSQL (DATABASE_URL env var)

---

## Modeli Koji Se Testiraju

Iz `src/models/child.py`:
- `KnowledgeBase` - tabela `knowledge_base` (owner_id, question, answer, category, source_bot_id, template, confidence, itd.)

Iz `src/models/father/bot_models.py`:
- `BotRegistry` - tabela `bot_registry` (bot_id, template, industry, is_active)

---

## Komande za Pokretanje

```bash
# SQLite in-memory (default)
pytest tests/integration/test_cross_bot_learning_integration.py -v

# PostgreSQL (kada je postavljen DATABASE_URL)
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/test_db pytest tests/integration/test_cross_bot_learning_integration.py -v
```

---

## Očekivani Ishod

| Metrika | Vrednost |
|---------|----------|
| Broj testova | 10 |
| Vreme izvršavanja | < 10s |
| Code coverage (integration) | > 80% za cross_bot_learning.py |
| Baza | SQLite in-memory + PostgreSQL kompatibilan |

---

## Zavisnosti

- `src.father.botops.cross_bot_learning` - modul pod testom
- `src.models.child.KnowledgeBase` - model za KB
- `src.models.father.BotRegistry` - model za botove
- `tests/integration/conftest.py` - pattern za schema stripping
- `tests/helpers.py` - `SqliteDbCfg` helper

---

## Napomena

Ovaj plan je deo Sprint 2 (P2 - Duplicate Code + BotOps Quality) iz `docs/superpowers/plans/2026-11-17-code-quality-implementation-plan.md`. Integracioni testovi su preduslov za quality gates u Sprint 5.