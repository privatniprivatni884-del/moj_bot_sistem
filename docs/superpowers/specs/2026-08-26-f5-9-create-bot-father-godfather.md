# F5-9: create_bot.py — Father/Godfather CLI Opcije

**Status: Realizovano 2026-08-26 (main)**


## 1. Cilj

Proširiti `scripts/create_bot.py` sa `--father` i `--godfather` flagovima za kreiranje father/godfather instanci preko CLI, uz isti UX kao za child botove.

## 2. Arhitektura

```
create_bot.py
    ├── --template (child) → create_config() → child config + bot_publisher.create_bot()
    ├── --father      → create_father_config() → father config + FatherRegistry insert + (--start → father server)
    └── --godfather   → create_godfather_config() → godfather config (+ singleton check) + (--start → godfather server)
```

**Razlike po tipu:**

| Tip | Config sekcija | Port | Baza/Šema | Baza upis | Server start |
|-----|----------------|------|-----------|-----------|--------------|
| Child | `[bot]` | dinamički (father dodeljuje) | child šema | `bot_publisher.create_bot()` | child server |
| Father | `[father]` | `--port` (default 8001) | `father{N}` | `FatherRegistry` insert | `src.bot.father:main` |
| Godfather | `[godfather]` | `--port` (default 8002) | `godfather` | `GodfatherConfig` u config.toml | `src.bot.godfather:main` |

**Godfather singleton:** Samo jedna instanca dozvoljena — proveri da li `[godfather]` već postoji u `config.toml`.

## 3. CLI Interface

```bash
# Child (postojeće)
python scripts/create_bot.py --template frizer --owner-id 123 --token TOKEN [--start]

# Father (novo)
python scripts/create_bot.py --father --father-id father1 --port 8001 --owner-id 123 --token TOKEN [--start]

# Godfather (novo)
python scripts/create_bot.py --godfather --owner-id 123 --token TOKEN [--start]
```

**Argumenti:**

| Flag | Tip | Opis |
|------|-----|------|
| `--father` | flag | Kreira father instancu (mutually exclusive sa `--godfather` i `--template`) |
| `--godfather` | flag | Kreira godfather instancu (mutually exclusive) |
| `--father-id` | str | Father ID (default: `father1`, auto-increment ako zauzet) |
| `--port` | int | Port (father default: 8001, godfather default: 8002) |
| `--schema` | str | DB šema (father default: `father1`, auto) |
| `--template` | str | Child template (required za child, mutually exclusive sa father/godfather) |
| `--start` | flag | Pokreni server posle kreiranja (radi za sve tipove) |

## 4. Implementacija

### 4.1 Config Kreiranje

**Father config (`scripts/create_bot.py::create_father_config`):**
```toml
[bot]
token_encrypted = "..."
owner_id = 123

[father]
api_url = "http://127.0.0.1:8001"
port = 8001
schema = "father1"
```

**Godfather config (`scripts/create_bot.py::create_godfather_config`):**
```toml
[bot]
token_encrypted = "..."
owner_id = 123

[godfather]
token_encrypted = "..."
owner_telegram_id = 123
api_key = "..."
```

### 4.2 Baza Upis

**Father:** Insert u `FatherRegistry` (godfather bazi, `godfather` šema):
```sql
INSERT INTO "godfather".father_registry 
(father_id, api_key_hash, status, managed_by, port, schema_name)
VALUES ('father1', '', 'active', 'cli', 8001, 'father1')
```

**Godfather:** Samo config.toml update (`[godfather]` sekcija) — nema baze upis (singleton).

### 4.3 Server Start

```python
# Father
await father_main(bot_id)  # src.bot.father:main

# Godfather  
await godfather_main()  # src.bot.godfather:main
```

## 5. Validacije

1. **Mutually exclusive:** `--template` XOR `--father` XOR `--godfather`
2. **Godfather singleton:** Greška ako `[godfather]` već postoji u `config.toml`
3. **Father ID unique:** Auto-increment ako `--father-id` zauzet
3. **Port conflict:** Proveri da port nije zauzet (socket bind test)
4. **Schema unique:** Auto-increment ako `--schema` zauzet

## 6. Config.toml Update

Posle kreiranja father/godfather, ažuriraj `config/config.toml`:
```toml
# Father dodaje se kao sekcija u root config.toml
[father]
api_url = "http://127.0.0.1:8001"
```

## 7. Testovi

- Unit: `test_create_father_config`, `test_create_godfather_config`, `test_mutually_exclusive_args`
- Integration: `test_create_father_e2e`, `test_create_godfather_singleton`, `test_father_start`

## 8. Fajlovi za Izmenu

| Fajl | Promena |
|------|---------|
| `scripts/create_bot.py` | Dodaj `--father`, `--godfather`, `--father-id`, `--port`, `--schema` args + logika |
| `scripts/create_bot.py::create_config` | (opciono) refaktor za shared logic |
| `tests/unit/test_create_bot.py` | Novi testovi |

## 9. Success Criteria

1. ✅ `python scripts/create_bot.py --father --owner-id 123 --token TOKEN` kreira father config + DB upis
2. ✅ `python scripts/create_bot.py --godfather --owner-id 123 --token TOKEN` kreira godfather config (singleton)
3. ✅ `--start` pokreće odgovarajući server
4. ✅ Validacije rade (mutually exclusive, singleton, port/schema unique)
5. ✅ Testovi prolaze, ruff clean
