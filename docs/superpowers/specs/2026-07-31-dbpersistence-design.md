# DBPersistence — DB-based PTB Persistence Design

> **Datum:** 2026-07-31
> **Status:** Odobren za implementaciju
> **Problemi koje rešava:** T013 (wizard stanje se gubi na restart), PicklePersistence fajl zavisnost (FileNotFoundError), nedostajala provera da li je baza pokrenuta pre botova.

## Kontekst

Trenutno PTB (python-telegram-bot 22.8) persistence koristi `PicklePersistence`
sa fajlom `data/child_bot.pkl`. Zamenjujemo ga DB-based `DBPersistence`-om koji
čuva stanje u PostgreSQL. Motivacija:

1. **T013** — wizard stanje u `context.user_data` se gubilo na restart (in-memory).
   Fix PicklePersistence je bio validan, ali fajl-based: `data/` dir nije postojao,
   pa je persistence bacao `FileNotFoundError` koji je generički handler prijavio
   kao "baza nije dostupna".
2. **Konzistentnost** — sve ostalo u sistemu je u PostgreSQL; persistence treba da
   bude u istom sistemu (pregledan kroz DB, preživljava gubitak fajl sistema).
3. **Procedura provere** — `scripts/check_system.sh` garantuje da je baza podignuta
   pre pokretanja botova.

## Odluke

| Odluka | Izbor | Obrazloženje |
|---|---|---|
| Format skladištenja | Pickle u `bytea` koloni | `user_data` sadrži dataclasses (`GuidanceSession`, `Slot`) i pydantic objekte (`ServiceItem`) koji nisu JSON-serializibilni. Pickle radi bez izmena u handlerima. |
| Opseg | Sve: user + chat + bot + conversations | Potpuna zamena za PicklePersistence. |
| Engine | Deljeni `get_engine()`/`get_sessionmaker()` iz `src/database.py` | Već postoji engine cache; ne pravimo duple konekcije. |
| Šema | U child šemi (npr. `frizer_e276ed25`) | Konzistentno sa ostalim child modelima. |
| Tabela | Jedna `bot_persistence` key-value | DRY, jedan set read/write metoda za sve tipove. |
| TTL cleanup | 180 dana, lazy (1% šansa na `update_*`) | Prolazno stanje, ali sa sigurnosnom marginom od 6 meseci. |

## Arhitektura

### Novi modul `src/persistence.py`

`DBPersistence(BasePersistence)` — prima `DatabaseConfig` i koristi deljeni
`get_sessionmaker(cfg)` iz `src/database.py`.

- `store_data`: `PersistenceInput(
    store_user_data=True, store_chat_data=True, store_bot_data=True,
    store_conversations=True, store_callback_data=False)`
- `update_interval = 60` (lazy batch upis, kao PicklePersistence)

### Model `PersistenceEntry` — `src/models/persistence.py`

| Kolona | Tip | Napomena |
|---|---|---|
| `key` | String(255) PK | deterministički encoded key |
| `data` | LargeBinary | pickle-ovani dict/state |
| `created_at` | DateTime(timezone=True) | TimestampMixin |
| `updated_at` | DateTime(timezone=True) | TimestampMixin — koristi se za TTL |

Klasa koristi `Base`, `TimestampMixin` iz `src/models/base.py`.

### Key encoding (deterministički)

| Vrsta | Format | Primer |
|---|---|---|
| user_data | `user:{user_id}` | `user:5718409587` |
| chat_data | `chat:{chat_id}` | `chat:8652030710` |
| bot_data | `bot` | `bot` |
| conversations | `conv:{name}:{chat_id}:{user_id}` | `conv:booking:5718409587:_` (None → `_`) |

Encode i decode funkcije su čiste (bez DB), lako testiraju se.

- `encode_key(kind, *parts)` → str
- `decode_key(key)` → (kind, parts)
- Conversation key je tuple `(chat_id, user_id)`; None se mapira na `_`
  (deterministički, bez ambiguiteta sa int vrednostima).

## Kritični redosled: `_ensure_table()`

`Application.initialize()` poziva `get_user_data()`, `get_chat_data()`,
`get_bot_data()`, `get_conversations()` **pre** `post_init` callback-a.
`post_init` (`_on_startup`) je ono što pokreće `_setup_db` i kreira tabele.

**Rešenje:** svaka `get_*` i `update_*` metoda počinje sa
`await self._ensure_table()`. Implementacija:

```python
async def _ensure_table(self) -> None:
    engine = get_engine(self._db_cfg)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync_conn: PersistenceEntry.__table__.create(
                sync_conn, checkfirst=True
            )
        )
```

Idempotentno (`checkfirst=True`). Ne zavisi od `post_init`.

## Migracija iz PicklePersistence (jednokratna)

Poziva se u `build_app` nakon konstrukcije `DBPersistence`:

1. Ako fajl `data/child_bot.pkl` postoji → učitaj pickle sadržaj.
2. Prebaci svaki entitet u DB preko `update_*` metoda.
3. Obriši fajl.
4. Best-effort: fajl ne postoji / korumpiran / DB greška → log, nastavi.

Struktura pickle fajla (PTB `PicklePersistence` single-file format) je dict
sa ključevima `"user_data"`, `"chat_data"`, `"bot_data"`, `"conversations"`.

## PTB API pokrivenost

| Metoda | Implementacija |
|---|---|
| `get_user_data()` | `_read_all("user")` → dict[int, dict] |
| `get_chat_data()` | `_read_all("chat")` → dict[int, dict] |
| `get_bot_data()` | `_read_one("bot")` → dict (ili prazan) |
| `get_conversations()` | `_read_all("conv")` → dict[tuple, object] |
| `update_user_data(uid, data)` | `_write("user:{uid}", pickle(data))` |
| `update_chat_data(cid, data)` | `_write("chat:{cid}", pickle(data))` |
| `update_bot_data(data)` | `_write("bot", pickle(sanitized))` |
| `update_conversation(name, key, state)` | `_write("conv:{name}:{key}", pickle(state))` |
| `drop_user_data(uid)` | `_delete("user:{uid}")` |
| `drop_chat_data(cid)` | `_delete("chat:{cid}")` |
| `refresh_user_data(uid)` | ponovo čita iz DB |
| `refresh_chat_data(cid)` | ponovo čita iz DB |
| `flush()` | best-effort (svaki update već piše) |

### `update_bot_data` — sanitizacija

`bot_data` sadrži `_sessionmaker`, `_bot_id`, `_owner_id`, `_owner_db_id`.
`_sessionmaker` se uvek re-kreira u `post_init` — čuvanje je beskorisno.

Pri `update_bot_data`: izbaciti sve ključeve koji počinju sa `_` pre pickle-a.
Pri `get_bot_data`: PTB samo učitava — `post_init` ionako ponovo postavi runtime
ključeve.

## Lazy TTL cleanup — 180 dana

Pri svakom `update_*` pozivu:

```python
if random.random() < 0.01:
    await self._cleanup_expired()
```

```python
async def _cleanup_expired(self) -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(days=180)
    async with self._session() as session:
        await session.execute(
            delete(PersistenceEntry).where(
                PersistenceEntry.updated_at < cutoff
            )
        )
        await session.commit()
```

Kolona `updated_at` (TimestampMixin) već postoji i ažurira se na svaki upis.
Nema dodatnog scheduler-a — 1% šansa na svakom upisu drži tabelu pod kontrolom
bez infrastrukture.

## Greške

- **Baza nedostupna pri `get_*`** → vrati prazan dict (graceful degradacija,
  ne ruši bot). Log error.
- **Baza nedostupna pri `update_*`** → log error, ne bacaj. Persistence je
  "best effort" — poruka se ipak obradi.
- **Engine lifecycle** → DBPersistence NE dispose-uje engine pri shutdown-u.
  To radi postojeći `close_all()` u `_on_shutdown`.

## Testovi

Nova datoteka `tests/unit/test_persistence.py`:

1. **Key encoding/decoding** — sve vrste, uključujući `conv` sa `None` → `_`.
2. **UPSERT** — novi red + overwrite postojećeg.
3. **Pickle roundtrip** — `GuidanceSession` (dataclass) i `ServiceItem` (pydantic).
4. **`_ensure_table` idempotentnost** — pozvan više puta bez greške.
5. **Prazan fallback** — `get_*` vraća prazan dict kad nema reda.
6. **`drop_*`** — briše po prefixu, ne diže druge.
7. **Migracija iz pickle** — fajl postoji / ne postoji / korumpiran.
8. **TTL cleanup** — redovi stariji od 180 dana se brišu, svežiji ostaju.

Testovi koriste mock `async_sessionmaker` ili SQLite in-memory (ako model
podržava). Preporučeno: SQLite in-memory za determinističnost.

## Dokumentacija (posle implementacije)

- `README` / `AGENTS.md`: napomena "persistence ide u PostgreSQL (`bot_persistence`
  tabela), ne u fajl".
- `data/` dir postaje nepotreban — migracija ga prazni.
