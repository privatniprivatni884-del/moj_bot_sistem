# Kloniranje child bota sa podacima + ispravka korena registry kvara

**Datum:** 2026-09-30
**Status:** DRAFT — čeka odobrenje
**Nadređeni dizajn:** [2026-08-11-godfather-bot-publish-design.md](2026-08-11-godfather-bot-publish-design.md) (REALIZOVANO)
**Povezani:** [2026-09-30-bot-registry-schema-drift-analiza.md](2026-09-30-bot-registry-schema-drift-analiza.md) (dijagnostika)

---

## 1. Cilj

Godfather dashboard dobija **kloniranje child bota sa podacima**: izbor izvornog bota,
izbor šta se klonira, opciono mapiranje Telegram ID-ja po entitetu, kreiranje novog bota
sa kompletnim katalogom delatnosti, i opciono arhiviranje izvornika.

U isto vreme popravljamo **koren** greške `column bot_registry.father_id does not exist`,
utvrđen u povezanoj analizi, i zatvaramo dve rupe koje bi mehanizam ponovo upotrebljive
zaštite učinile opasnim (`cleanup_orphan_schemas.py`, nemogućnost vraćanja podataka).

**Van opsega:** multi-tenant izolacija, verzionisanje podataka bota, selektivno kloniranje
po koloni, kloniranje između različitih father instanci.

---

## 2. Nadređeni dizajn — šta se menja, a šta se samo popravlja

Odluke su mapirane na pasuse nadređenog spec-a. Razlikujemo tri kategorije:

### 2.1 Ispravka usklađivanja (BEZ amandmana — spec je već rekao)

| # | Odluka | Pasus nadređenog spec-a | Kod obrazac | Obrazloženje |
|---|---|---|---|---|
| **I1** | `create_bot` razrešava `BotRegistry` **uvek u `father` šemi**, nezavisno od `db_cfg` pozivaoca | **L74**: *„Registruje u father (BotRegistry)"*; **L52–55**: Father API je vlasnik child pisanja | `_load_father_db_cfg()` (`bot_publisher.py:21`) — već postoji i postavlja `db_schema=FATHER_SCHEMA` | Implementacija je odstupila od spec-a: `bot_publisher.py:66` je nešemirani `select(BotRegistry)`. I1 **vraća** ponašanje koje spec traži. Nije amandman. |
| **I2** | `cleanup_orphan_schemas.py` odbija da obriše šemu koja ima redove | **L20** (van opsega pod-projekta „Web dashboard za upravljanje svim botovima") → zaštita baze je **nužan precondition** za to | Fail-safe već postoji: `RegistryUnavailableError` → skripta stane | Dry-run dokaz: skripta nudi `child, config, father3, father9`. `child` je živa (`child/startup.py` je koristi). Skripta proverava samo „da li je `bot_id` u registryju", ne „da li šema ima podatke". |
| **I3** | Nova idempotentna Alembic revizija za `bot_registry.father_id`; ručni ALTER postaje verzionisan | **L136** produkcijski kod; ručni DDL nije verzionisan | `b0a1c2d3e4f5:46` — `_column_exists()` guard; `b0a1c2d3e4f5:35` — `reg_schema = None if is_sqlite else "father"` | `father.bot_registry.father_id` je dodat ručno u sesiji 2026-09-30. Nova instalacija bi bila bez kolone → isti kvar se vraća. `down_revision = d2b3c4d5e6f7` (trenutni `head`). |

### 2.2 Amandmani (menjaju ili proširuju nadređeni spec)

| # | Amandman | Pasus nadređenog spec-a | Obrazloženje |
|---|---|---|---|
| **A1** | Novi endpoint `POST /api/clone-bot` | **L118–129** tabela fajlova ne predviđa `bot_cloner`; **L69–91** predviđa samo `create-bot`, `publish-profile`, `profile` | Kloniranje je nova sposobnost. Proširenje, ne kontradikcija. Upisuje se kao dodatak u tabelu fajlova. |
| **A2** | `publish_profile` dobija `source` parametar (`None` = template, `str` = `bot_id` izvora) | **L82**: *„Template propagacija: Service iz template-a (upsert po nazivu)"* — spec predviđa **ispključivi** template kao izvor | Spec ne predviđa izvor koji nije template. Parametar čini izvor izborom; podrazumevano ponašanje ostaje identično (template). Nema promene za postojeće pozive. |
| **A3** | Status arhive: `is_active=false` + `status='archived'` | **L36** predviđa statuse `pending`/`hosted`/`client_hosted`; **L157** beleži odstupanje → implementacija koristi `status="active"` | Spec **ne predviđa arhiviranje**. Uvozimo vrednost `archived` kao novi, eksplicitan životni ciklus. Ne ruši postojeće statuse. |
| **A4** | Kloniranje operativnih podataka (termini, klijenti) | **L15** van opsega: *„Klijentski profili (ClientHistory)"*; **L146–151** van opsega | Operativni deo klonira `ClientHistory`, što je nadređeni spec stavio **van opsega**. Uključujemo ga jer je izvor podataka uvek postojeći (`frizer_e276ed25.client_history = 5` redova), a ne nova tabela. Bez novih tabela — samo kopiranje postojećih struktura. |
| **A5** | Mapiranje Telegram ID-ja po entitetu (vlasnik + svaki radnik) | **L79** `employees` lista dolazi iz **zahteva**; **L87** autorizacija „pozivaoc ima pravo (owner ili godfather)" | Spec pretpostavlja da ID-jevi dolaze spolja. Klon u opciji (c) zahteva **opciono** preslikavanje po entitetu: prazno polje = zadrži stari ID. Proširenje ulaznog ugovora, ne promena izlaza. |
| **A6** | Kopiranje koristi **eksplicitnu listu kolona**, nikad `SELECT *` | **L157** odstupanje: spec ne predviđa migraciju strukture child šema | Dokazano (F1): `frizer_e276ed25.appointments` ima drugačiji **redosled** kolona od sveže kreirane šeme — poz. 12 `notes`→`location`, poz. 18 `location`→`recurring_rule_id`, poz. 20 `payment_status`→**`id`**. `SELECT *` bi tiho upisao `payment_status` u primarni ključ 27 termina. Eksplicitne kolone čine kopiranje nezavisnim od redosleda. |
| **A7** | `plan_clone` uključuje **gate pariteta strukture** (blokira, ne preskače) | **L20** van opsega: „Web dashboard za upravljanje svim botovima" | Dokazano (F3): `frizer_e276ed25.owners` ima `is_worker`+`onboarding_complete` (`child.py:72-73`), `config.owners` ih nema. Drift postoji i smer se menja po tablici. Bez gate-a `SELECT *` pada na broju kolona ili tiho gubi vrednosti. |
| **A8** | Rute se **eksplicitno registruju** u `src/godfather/routes/__init__.py` | **L93-99** Web UI; **L118-129** tabela fajlova | Dokazano (F2): `godfather.py:197` `app.add_routes(routes)` ← `routes` je konatenacija 7 modula (`routes/__init__.py:11-15`). Modul sa rutama, ali bez import-a = mrtav kod. Vidi §3.2. |
| **A9** | Nova kolona `bot_registry.cloned_from` (nullable) | **L118-129** tabela fajlova; **L74** „Registruje u father (BotRegistry)" | Dokazano (F5): bez traga izvora, posle više kloniranja nema odgovora „koji bot je klon čega". Kolona se dodaje u **istu** Alembic reviziju kao I3 → jedan prolaz kroz migraciju. |
| **A10** | `status='archived'` je **dokumentovano deljena vrednost** | **L36** predviđa `pending`/`hosted`/`client_hosted`; **L157** odstupanje | Dokazano (F4): `'archived'` već postoji u `ml_conflict_resolver.py:190`, ali za **`ConflictModelRegistry`**, ne `BotRegistry`. `bot_models.py:51` je `String(20)` bez CHECK ograničenja. Odluka vlasnika: `is_active=false` + `status='archived'`; svesno se prihvata dijeljenje vrednosti između dva domena. Vidi §7.4. |

### 2.3 Odluke mapirane na kućna pravila (L131–136)

| Pravilo | Primena |
|---|---|
| Fajlovi ≤ 400 linija | `bot_publisher.py` 235→**~270** ✓; `bots.py` 357→**ne raste** (nova ruta u `bot_cloner.py`); `web_ui.py` 331→**ne raste** (nova forma u `bot_cloner.py`); nova 2 fajla ~200/~180 ✓ |
| Bez komentara u kodu | Sve nove funkcije bez docstring komentara; docstring samo za javne funkcije |
| Coverage ≥ 90% | Svaka nova funkcija ima test; `clone_plan` i `data_clone` se testiraju bez DB (mock) i sa DB |
| `require_auth` na svim rutama | `POST /api/clone-bot` nosi `@require_auth` (ista kao `bots.py`) |
| Korisničke poruke srpski | Sve poruke kroz postojeći obrazac `{"success": False, "error": "...", "code": N}` |
| `_child_session` za pisanje u child šemu | Sve pisanje ide kroz `child_session(db_cfg, bot_id)` (`bot_publisher.py:187`) |

---

## 3. Arhitektura

```
GODFATHER DASHBOARD
  └─ forma "Kloniraj bota"
       └─ POST /api/clone-bot   (@require_auth)
            └─ src/services/bot_cloner.py      ← NOVO: orkestracija + rute
                 ├─ plan_clone()      → clone_plan.py   (NOVO, read-only)
                 ├─ create_bot()      → bot_publisher  (postoji, I1 popravljen)
                 ├─ publish_profile(source=stari)     (postoji, A2)
                 ├─ copy_operational()→ data_clone.py (NOVO)
                 └─ verify_clone()    → clone_plan.py
```

**Zašto `bot_cloner.py`, a ne `bot_publisher.py`:** `bot_publisher.py` je 235 linija;
`bots.py` je 357, `web_ui.py` je 331. Dodavanje klona u bilo koji od njih prelazi limit
od 400 linija. `bot_cloner.py` drži orkestraciju + HTTP rute; `clone_plan.py` je čist
(bez I/O, lako testabilan); `data_clone.py` je jedini modul sa `text()` SQL-om nad šemama.

### 3.1 Reuse tabela — šta već postoji

| Korak | postojeći mehanizam | Lokacija |
|---|---|---|
| Kreiranje configa + enkripcija tokena | `create_config()` | `create_bot.py:21` |
| Validacija `bot_id` | `is_valid_bot_id()` | `bot_publisher.py:57` |
| Odabir/spawn fathera | `pick_father()` / `spawn_father()` | `bot_publisher.py:73–79` |
| Registracija u registry | `INSERT "{father_schema}".bot_registry` | `bot_publisher.py:98` |
| Upsert vlasnika | `_upsert_owner()` | `bot_publisher.py:117` |
| Upsert delatnosti | `_upsert_services()` | `bot_publisher.py:132` |
| Upsert radnika | `_upsert_employee()` | `bot_publisher.py:151` |
| Raspored + lokacije | `_sync_schedules()` / `_sync_locations()` | `onboarding` (import `bot_publisher.py:15`) |
| Pisanje u child šemu | `child_session(db_cfg, bot_id)` | `bot_publisher.py:187` |
| Backup šeme | `backup_schema()` | `services/backup.py:58` |

**9 od 10 koraka postoji.** Novo: `clone_plan.py`, `data_clone.py`, `source` parametar,
ruta, forma, opcioni `copy_operational`.

### 3.2 Runtime wiring (A8, F2) — bez ovoga je sve mrtvo

Rute **nisu automatski registrovane**. Dokazano tačke:

- `src/bot/godfather.py:197` → `app.add_routes(routes)`
- `routes` se uvozi sa `godfather.py:14` iz `src/godfather/routes/__init__.py`
- `routes/__init__.py:11-15` je **eksplicitna konatenacija** 7 modula

Obavezan lanac registracije:

1. `src/services/bot_cloner.py` definiše `routes = web.RouteTableDef()`
2. `src/godfather/routes/__init__.py` — **novi import**:
   `from src.services.bot_cloner import routes as bot_cloner_routes`
3. `routes/__init__.py` — **dodati** `+ list(bot_cloner_routes)` u konatenaciju
4. `src/bot/godfather.py:197` — **bez izmene** (`routes` već sadrži sve)

**Obavezan test:** `grep -rn "bot_cloner_routes" src/` mora vratiti **min 2** hita
(import + upotreba). Jedan hit = definicija bez call site-a = mrtav kod.

**Obavezan test:** `POST /api/clone-bot` na živom app objektu vraća 401 bez sesije
(dokaz da je `@require_auth` živ i da je ruta stvarno montirana).

---

## 4. Tok izvršenja

### 4.1 Plan (obavezan, read-only, prvi)

Izvor: read-only upiti nad izvornom šemom. Vraća spisak sa brojem redova po kategoriji,
za potvrdu u UI-ju. **UI ne može preskočiti ovaj korak.**

```
plan = {
  "source_bot_id": "frizer_e276ed25",
  "template": "frizer",
  "owner": {"telegram_id": 111, "name": "..."},
  "employees": [{"name": "...", "telegram_id": 222}],
  "services": [{"name": "...", "duration_minutes": 30, "price": 30.0}],
  "operational": {"appointments": 27, "client_history": 5},
  "structure_parity": {
    "ok": false,
    "mismatch": {"owners": {"missing_in_target": ["is_worker", "onboarding_complete"]}}
  },
  "clone_columns": {
    "appointments": ["owner_id", "service_id", "employee_id", "..."]
  }
}
```

Plan **takođe** nosi listu kolona po tabeli (`clone_columns`) — čitanu iz
`information_schema.columns` za izvor. Ista lista se koristi u koraku 6, bez ponovnog
čitanja. Vidi §5.3 i §5.4.

### 4.2 Izvršenje

| # | Korak | Uslov | Mehanizam |
|---|---|---|---|
| 1 | Validacija `new_bot_id` | uvek | `is_valid_bot_id()` |
| 2 | Provera da `new_bot_id` ne postoji | uvek | config fajl + registry |
| 3 | **Backup nove šeme** | uvek (obavezan) | `backup_schema()` |
| 4 | `create_bot()` | uvek | postojeći (I1 popravljen) |
| 5 | `publish_profile(source=stari, id_map)` | `A: profil` | postojeći + A2 |
| 6 | **Gate pariteta** | uvek, pre koraka 7 | NOVO, §5.4 (A7) |
| 7 | `copy_operational()` | `B: operativno` | NOVO, eksplicitne kolone (A6) |
| 8 | `verify_clone()` | uvek | NOVO, read-only |
| 9 | Arhiviraj izvornika | `archive_source` flag | NOVO, A3 |

**Gate pariteta (6) je uvek, i ide pre kopiranja** — ali posle `create_bot`, jer se ciljna
šema tek u koraku 4 stvara (`create_all` sa `CREATE TABLE IF NOT EXISTS` ne dodaje kolone
postojećim tabelama). Bez ovog koraka `copy_operational` bi napao cilj sa nedovoljnim
kolonama.

**Nijedan korak ne briše podatke.** Backup (3) je mreža; sve ostalo samo dodaje.

### 4.3 Bezbednosne granice

| # | Granica | Mehanizam |
|---|---|---|
| **G1** | Bez `plan` koraka nema izvršenja | Rute ne primaju `confirm=true` bez prethodnog `plan_clone` u istom zahtevu ciklusa |
| **G2** | Backup je obavezan | Nema `skip_backup` opcije |
| **G3** | Operativni deo ne kopira strukturu | Nova šema je već kreirana `create_all`-om u koraku 4; samo `INSERT..SELECT` |
| **G4** | Transakcija ili ništa | `copy_operational` je jedna transakcija; greška → rollback |
| **G5** | Source ne sme biti isti kao target | Validacija prije koraka 3 |

---

## 5. Operativni deo (A2/B): kopiranje podataka

### 5.1 Zašto NEMA prepisivanja `bot_id` (provereno)

```
frizer_e276ed25.appointments      → nema kolonu bot_id
frizer_e276ed25.services          → nema kolonu bot_id
frizer_e276ed25.owners            → nema kolonu bot_id
frizer_e276ed25.employees         → nema kolonu bot_id
frizer_e276ed25.client_history    → nema kolonu bot_id
```

Poslovni podaci su razdvojeni **šemom**, ne kolonom. `bot_id` postoji na 14 tablica
(`bot_questions`, `pending_events`, `daily_reports`, …) — ali to su operativne/log tabele
starog bota i **ne kloniraju se**.

**Posledica:** nema transformacije identiteta po entitetima — mapiranje Telegram ID-ja
se radi u `publish_profile` (A5), ne u SQL kopiranju.

**Ali** „trivijalno `INSERT..SELECT`" je **pogrešno** — i to je A6/F1. Kopiranje je
trivijalno po broju redova, ali ne i po strukturi: redosled kolona se razlikuje (§5.3)
i skup kolona može da se razlikuje (§5.4). Oba su tihi gubici podataka bez gate-a.

### 5.2 Redosled iz FK grafa (izveden iz `information_schema`, ne pretpostavljen)

```
owners
 ├─→ services
 ├─→ employees ──→ employee_schedules
 └─→ client_history
recurring_rules ──→ appointments (takođe → employees, owners, services)
```

Tabela → redosled kopiranja:

| # | Tabela | Zavisnost |
|---|---|---|
| 1 | `owners` | — (koren) |
| 2 | `services` | `owners` |
| 3 | `employees` | `owners` |
| 4 | `recurring_rules` | (nezavisan, ali `appointments` ga traži) |
| 5 | `employee_schedules` | `employees` |
| 6 | `appointments` | `employees`, `owners`, `recurring_rules`, `services` |
| 7 | `client_history` | `owners` |

### 5.3 Mehanizam

**NIKAD `SELECT *`.** Kolone se navode eksplicitno, u istom redosledu na obe strani:

```sql
INSERT INTO "<nova>.<tabela>" ("col_a", "col_b", "col_c")
SELECT "col_a", "col_b", "col_c" FROM "<stara>.<tabela>";
```

Lista kolona se **ne hardkoduje** — čita se iz `information_schema.columns` za izvornu
šemu pri planiranju (korak 1), filtrira na kolone koje postoje u ciljnoj šemi, i nosi se
kao deo plana do izvršenja.

**Zašto eksplicitno (A6, F1):** dokazano — `frizer_e276ed25.appointments` i sveže kreirana
šema imaju **iste 20 kolona u različitom redosledu**. Pozicija 12 je `notes` u izvoru, a
`location` u cilju; pozicija 18 je `location` → `recurring_rule_id`; pozicija 20 je
`payment_status` → **`id`**. `SELECT *` ne bi prijavio grešku — upisao bi
`payment_status` u primarni ključ svih 27 termina, a `employee_schedules` bi referencirao
nepostojeće ID-jeve. Eksplicitne kolone uklanjaju zavisnost od redosleda potpuno.

Unutar **jedne transakcije**, sa `SET LOCAL session_replication_role = replica`
na ulazu (isključuje FK proveru tokom kopiranja) i `SET LOCAL session_replication_role = DEFAULT`
na izlazu. Nakon kopiranja: `SELECT setval(pg_get_serial_sequence(...))` za svaku sekvencu,
`GREATEST(max(id), last_value)` da se ne vrati brojač.

**Zašto `replica`, a ne `disable_trigger`:** `session_replication_role` je jedna izjava,
resetuje se u `finally`, i pokriva sve FK trigere uniformno. `ALTER TABLE ... DISABLE TRIGGER`
zahteva poseban lock po tabeli.

### 5.4 Gate pariteta strukture (A7, F3)

`plan_clone` upoređuje skup kolona izvor/cilj za svih 7 tabela i **blokira** pre izvršenja
ako se razlikuju. Prikaz u UI-ju: koja kolona nedostaje u kojoj šemi.

| Situacija | Ponašanje |
|---|---|
| Skupovi kolona identični (samo redosled različit) | OK — eksplicitne kolone pokrivaju |
| Cilj **nema** kolonu koju izvor ima | 🔴 **blokiraj**, prikaži naziv; traži `ALTER TABLE ADD COLUMN` ili migraciju izvora |
| Cilj **ima** kolonu koju izvor nema | 🟡 nastavi, ostavi `NULL`/default; prikaži u planu |
| Tabela ne postoji u cilju | 🔴 blokiraj |

**Ovo nikad ne preskače tiho.** Gubitak vrednosti zbog nepodudarne strukture je tačno
klasa greške koju ovaj projekat već ima (`Z2` u povezanoj analizi: `DEFAULT ''` bez prenosa
`father_id` briše vrednost bez greške).

**Dokaz da drift postoji i da je smer promenljiv:** `frizer_e276ed25.owners` ima
`is_worker` + `onboarding_complete` (koji postoje u modelu, `child.py:72-73`), dok
`config.owners` ih **nema** — `config` je šema starija od tih polja modela. Zato se paritet
proverava **runtime**, iz izvora, i ne pretpostavlja se iz modela.

**Zašto ne `pg_dump` + rename dump-a:** apsolutna imena šema u dump-u traže tekstualnu
zamenu (`frizer_e276ed25` → `novi_id`), što je krhko i zaobilazi validaciju i `require_auth`.
Osim toga `pg_dump --clean --if-exists` **briše** destinaciju.

---

## 6. Ispravka `cleanup_orphan_schemas.py` (I2)

Trenutno ponašanje (dry-run 2026-09-30, potvrđeno):

```
Pronadjeno 4 sirotih shema: child, config, father3, father9
```

`child` je **živa** (`child/startup.py` je koristi; `db_schema` iz configa).

### 6.1 Nova pravila

| # | Pravilo | Ponašanje |
|---|---|---|
| **R1** | Šema sa redovima u bilo kojoj tabeli | **odbiti**, uz poruku koliko redova |
| **R2** | Šema koja nije u `father.bot_registry` ali ima tabele | zahteva eksplicitan `--allow <shema>` |
| **R3** | Rezirvedovane (`father`, `godfather`, `public`, `pg_*`) | nikad ne dirati (postojeće) |
| **R4** | Nedostupan registry | stani (postojeće, zadržati) |

R1 i R2 proširuju postojeći fail-safe princip iz `RegistryUnavailableError`
na ceo skup šema, ne samo na jednu.

**Zašto je ovo deo ovog spec-a, a ne zasebna stavka:** kloniranje proizvodi **nove šeme**
po botovima. Skripta koja određuje „koje šeme su legitimne" mora biti tačna pre nego što
se koristi na šemama nastalim kloniranjem. Inače isti mehanizam koji je doveo do
predloga za brisanje `frizer_e276ed25` ostaje aktivan.

---

## 7. Dashboard

### 7.1 Forma (novi fajl, ne u `web_ui.py` — granica 400 linija)

`src/godfather/templates/bot_clone.html`, obrađen u `src/services/bot_cloner.py`.

| Korak | Sadržaj |
|---|---|
| 1. Izvor | dropdown botova; checkbox **A: profil**, checkbox **B: operativno** |
| 2. Plan | prikaz sa brojem redova; duh „stari bot ostaje aktivan" |
| 3. Novi bot | `bot_id` (predložen), token, **checkbox „arhiviraj stari bot"** (A3, podrazumevano neproveren), tabela mapiranja ID-ja (A5) |
| 4. Izvršenje | progress po koracima, sa greškama po koraku |
| 5. Rezultat | `bot_id`, link na profil, link na kreiranje Telegram naloga |

### 7.2 Mapiranje ID-ja (A5)

Tabela: entitet | stari ID | novo polje. Prazno polje = zadrži stari ID.
Primenjuje se **pre** upisa, u `publish_profile` preko prosleđenog `id_map`.

### 7.3 API

`POST /api/clone-bot/plan` i `POST /api/clone-bot`, obe `@require_auth`.
Odgovori u postojećem obrazcu `{"success": bool, "error": str, "code": int}` / `{"success": bool, ...}`.

### 7.4 Arhiviranje: dva polja, jedan signal (A10, F4)

`is_active=false` **i** `status='archived'`.

**Svesno prihvaćeno preklapanje vrednosti:** `status='archived'` već postoji za
`ConflictModelRegistry` (`ml_conflict_resolver.py:190`). Oba entiteta dijele reč
„arhiviran", ali u različitim domenima i u različitim tabelama — nema kolizije upita,
jer se nikad ne filtrira zajedno. `bot_models.py:51` je `String(20)` bez `CHECK`
ograničenja, pa vrednost nije validirana ni na jednom nivou.

Odluka vlasnika: zadržati oba polja. `is_active` je mašinski čitljiv (koristi ga
`cleanup_orphan_schemas.py`); `status` je čoveku čitljiv. Ako se jednog dana pojavi
potreba za jednim izvorom istine, `is_active` je taj.

### 7.5 Obuhvat entiteta: `bot_registry`, ne `father_registry` (F7)

Baza ima **dva nezavisna registryja**:

| Entitet | Tabela | Putanja | Uloga |
|---|---|---|---|
| `FatherRegistry` | `godfather.father_registry` | `scripts/create_bot.py:154` | evidence father procesa |
| `BotRegistry` | `father.bot_registry` | `bot_publisher.py:98` | child botovi, `bot_id` ključ |

Ovaj spec dira **samo `BotRegistry`**. I1 popravka je u `create_bot`, koji upisuje
`bot_registry` — `father_registry` putanja u `create_bot.py:154` je **pravilno**
schema-qualified (`INSERT INTO "godfather".father_registry`) i nije zahvaćena.

### 7.6 Secreti i backup (F6)

Provereno: `.gitignore` pokriva `backups/` (linija 17), `config/*.toml` (4), `.env` (3).
Nema curenja. Pravila za ovaj spec:

- Backup šeme ide ispod `backups/` — gitignorisan.
- Telegram token se **nikad** ne loguje; `create_config()` ga enkriptuje pre upisa
  (`create_bot.py:31` `encrypt_token`).
- Plan ne prikazuje token, ni maskiran ni delimično.
- Greška kloniranja prikazuje korisniku poruku bez internih putanja do config fajlova.

---

## 8. Testiranje

### 8.1 Novi testovi

| Nivo | Test | Očekivanje |
|---|---|---|
| Jedinični | `clone_plan` bez DB (mock) | vraća prazan plan, ne puca |
| Jedinični | `copy_operational` redosled tabela | tačan redosled iz FK grafa (7 tabela) |
| **Jedinični** | **A6: SQL sadrži eksplicitne kolone, ne `SELECT *`** | **`SELECT *` ne prolazi ni za jednu tabelu** |
| **Jedinični** | **A6: redosled kolona se ne menja** | **`payment_status` nikad ne ide u `id`** |
| **Jedinični** | **A7: paritet, cilj nema kolonu** | **blokirano, ne tiho preskočeno** |
| **Jedinični** | **A7: paritet, samo redosled različit** | **prolazi** |
| **Jedinični** | **A8: `grep bot_cloner_routes src/`** | **≥ 2 hita (import + upotreba)** |
| **Jedinični** | **A8: ruta na živom app objektu bez sesije** | **401, ne 404** (404 = nije montirana) |
| Jedinični | `id_map` prazan unos | zadržava stari ID |
| Jedinični | G5: source == target | odbijeno, 400 |
| Integracioni | plan nad `frizer_e276ed25` | 27 termina, 6 delatnosti |
| Integracioni | puni ciklus A | brojevi pre == posle |
| Integracioni | puni ciklus A+B | isto, uključujući operativno |
| Integracioni | rollback pri grešci u kopiranju | nema parcijalnih podataka |
| Integracioni | reset sekvenci posle kopiranja | sledeći insert ne pokušava duplikat `id` |

### 8.2 Edge case testovi (F9)

| # | Slučaj | Očekivanje |
|---|---|---|
| **F9-1** | Izvor sa 0 redova u svim tabelama | plan prolazi, kopiranje radi, brojevi 0 |
| **F9-2** | `new_bot_id` šema već postoji (delimičan klon) | korak 2 odbija, 400; **ne prelije** |
| **F9-3** | `id_map` sa duplikatom Telegram ID-ja | 400, pre bilo kakvog upisa |
| **F9-4** | Template ne postoji | jasan error, ne `KeyError` |
| **F9-5** | Cilj ima dodatnu kolonu koju izvor nema | prolazi, kolona ostaje `NULL`, prikazano u planu |
| **F9-6** | Kopiranje prekinuto između dve tabele | rollback, **nema** parcijalnih redova |

### 8.3 Regresija — postojeći testovi koje I1 dira (F8)

Ovo nisu novi testovi; ovo je ** lista testova koji će pasti ili postati netačni** kada
I1 promeni session fabrik u `create_bot`:

| Fajl | Linije | Čemu patch-uje | Rizik |
|---|---|---|---|
| `tests/unit/test_bot_publisher.py` | 103, 122, 140, 167 | `src.services.bot_publisher.get_sessionmaker` | 🔴 I1 menja koja se session fabrika koristi za registry — patch može postati **netačan** (test prolazi iz pogrešnog razloga) |
| `tests/unit/test_bot_publisher.py` | 193, 204, 215, 230 | `src.services.bot_publisher.child_session` | 🟡 `child_session` ostaje isti, ali redosled poziva se menja |
| `tests/unit/test_father_publisher_routes.py` | — | ruta `publish_profile` | 🟡 nova `source` parametar putanja |
| `tests/unit/test_publisher_orchestration.py` | — | orkestracija publisher-a | 🟡 `source=None` mora biti identično ponašanje |
| `tests/unit/test_godfather_web_ui.py` | — | UI rute | ⚪ ne dira, ali regresija za 401 |

**Obavezan korak prije I1:** pokrenuti ove testove, zabeležiti baseline, i **ne** pretpostaviti
da padaju. Ako `test_bot_publisher.py:103` i dalje prolazi posle I1, to znači da patchuje
pogrešno mesto i test ne pokriva I1 — signal da regresioni test iz §8.4 nedostaje.

### 8.4 TDD redosled (strogo)

1. **Prvo** regresioni test: `create_bot` sa `godfather` `db_cfg` ne sme čitati
   `godfather.bot_registry`. Mora **PASTI** na trenutnom kodu.
2. Zatim I1 fix → test prolazi.
3. Zatim A6/A7/A8 testovi pre implementacije.
4. Tek onda clone.

Bez koraka 1 ne vidimo da li je fix delovao — test koji nikad nije pao ne dokazuje ništa.

---

## 9. Primena na `frizer-e276ed25` (odobren scenario (a))

Posle I1 → I2 → I3, primeniti klon:

```
izvor:  frizer-e276ed25   (A: profil ✓, B: operativno ✓)
cilj:   frizer-<novi>     token: od @BotFather
arhiviraj izvornika: da (odluka vlasnika)
stvarno stanje:  appointments=27 employees=1 services=6
                  owners=1 schedules=5 client_history=5 bot_registry=1
```

**Klon ne briše ništa.** Stara šema ostaje dok se ne potvrdi arhiviranje, a arhiviranje
je `is_active=false`, ne `DROP`.

---

## 10. Rizici

| Rizik | Nivo | Rešenje |
|---|---|---|
| **`SELECT *` tiho kvari primarni ključ** | 🔴 | **A6: eksplicitne kolone + test koji hvata `payment_status→id`** |
| **Nepodudarna struktura tiho gubi vrednosti** | 🔴 | **A7: gate pariteta koji blokira, ne preskače** |
| **Rute nisu montirane (mrtav kod)** | 🔴 | **A8: obavezna registracija + test 401 ≠ 404** |
| `cleanup_orphan_schemas` obriše novu šemu | 🔴 | I2 (R1/R2) pre kloniranja |
| Dupli `bot_id` pri kloniranju | 🟡 | Validacija korak 2; jedinična ograničenja na registryju |
| Termin upućuje na stare `owner_id`/`service_id` | 🟡 | Zadržava se **konstantan** ID u `INSERT..SELECT`; legitimni su u novoj šemi |
| Klon u letu | 🟡 | `copy_operational` je transakcija; konkurencija se vidi u `verify_clone` |
| Novi `child` servis se ne pokrene | 🟡 | Klon ne zavisi od servisa; `create_all` već pravi šemu |
| Regression u `publish_profile` | 🟡 | `source=None` je podrazumevano → ponašanje identično |
| **`status='archived'` deli vrednost sa `ConflictModelRegistry`** | 🟡 | **A10: svesno prihvaćeno (§7.4); `is_active` je izvor istine** |
| **`cloned_from` nije popunjen za ručno kreirane botove** | 🟡 | nullable po dizajnu; `verify_clone` prijavljuje prazno |

---

## 11. Reprodukcija nalaza

Sve komande su čitljive (read-only), bez upisa.

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem

# --- Koren kvara (I1) ---
sed -n '64,69p' src/services/bot_publisher.py     # nešemirani select(BotRegistry)
sed -n '96,99p' src/services/bot_publisher.py     # schema-qualified INSERT
sed -n '206,211p' src/godfather/telegram/confirm.py   # godfather db_cfg

# --- F1: dokaz da je SELECT * opasan (redosled kolona) ---
docker exec moj_bot_sistem_postgres_1 psql -U bot -d moj_bot_sistem -c "
SELECT table_schema, string_agg(column_name, ', ' ORDER BY ordinal_position)
FROM information_schema.columns
WHERE table_name='appointments' AND table_schema IN ('frizer_e276ed25','config')
GROUP BY 1;"

# --- F3: dokaz da skup kolona odstaje (owners) ---
docker exec moj_bot_sistem_postgres_1 psql -U bot -d moj_bot_sistem -c "
SELECT table_schema, count(*) FROM information_schema.columns
WHERE table_name='owners' AND column_name IN ('is_worker','onboarding_complete')
GROUP BY 1 ORDER BY 1;"

# --- 5.1: nema bot_id na poslovnim tabelama ---
docker exec moj_bot_sistem_postgres_1 psql -U bot -d moj_bot_sistem -c "
SELECT table_name FROM information_schema.columns
WHERE table_schema='frizer_e276ed25' AND column_name='bot_id' ORDER BY 1;"

# --- 5.2: redosled FK ---
docker exec moj_bot_sistem_postgres_1 psql -U bot -d moj_bot_sistem -c "
SELECT tc.table_name, ccu.table_name FROM information_schema.table_constraints tc
JOIN information_schema.constraint_column_usage ccu ON tc.constraint_name=ccu.constraint_name
WHERE tc.constraint_type='FOREIGN KEY' AND tc.table_schema='frizer_e276ed25'
GROUP BY 1,2 ORDER BY 1;"

# --- F2: rute nisu automatski registrovane ---
sed -n '11,15p' src/godfather/routes/__init__.py    # eksplicitna konatenacija
sed -n '195,198p' src/bot/godfather.py             # app.add_routes(routes)

# --- F4: 'archived' pripada drugom entitetu ---
grep -rn "archived" src/ --include=*.py

# --- F8: testovi koje I1 dira ---
grep -n "patch(\"src.services.bot_publisher" tests/unit/test_bot_publisher.py

# --- F6: secreti pokriveni ---
grep -n "backups/\|\.env\|config/\*.toml" .gitignore
```