# Kloniranje child bota sa podacima + ispravka korena registry kvara

**Datum:** 2026-09-30 (revizija 2026-10-01: A18, A19, §4.2b, G2, G3, G3b, §5.1, §5.2, §5.3, §5.4, §8.1, §8.4, §10)
**Status:** ODOBRENO (Plan A realizovan; Plan B čeka odobrenje plana)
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
| **A18** | **Sam klon kreira ciljnu šemu** pre gate-a pariteta (A7), **POSLE** `create_bot` | §4.2 i G3 tvrdili su da `create_bot()` stvara šemu `create_all`-om | **Ispravka netačne pretpostavke spec-a.** Dokazano u kodu: `create_bot()` (`bot_publisher.py`) ne dodiruje child šemu. Jedino mesto koje kreira child tabele je `src/bot/child/startup.py:21-24` (`init_schema` + `create_all`), i to **tek kad se child bot proces pokrene**. Normalan redosled je „kloniraj → pa pokreni novi bot", pa u trenutku gate-a/kopiranja ciljna šema gotovo sigurno **ne postoji**. Bez ovog amandmana svaki prvi klon pada na `relation does not exist`. Reuse je tačan: `init_schema(engine, schema)` + `[t for t in Base.metadata.tables.values() if not t.schema]`; `create_all` je po defaultu `checkfirst=True` → idempotentan. **Redosled:** posle `create_bot`, ne pre (§4.2, odluka vlasnika 2026-10-01) — inače pad `create_bot` ostavlja praznu šemu bez registry reda, koju korak 2 potom odbija, a I2 je ne briše. **Napomena:** `create_all` i dalje **ne dodaje kolone** postojećim tabelama, pa A7 gate ostaje obavezan. |
| **A19** | `copy_operational` kopira **samo operativne tabele** i prepisuje FK preko `id_map` | §5.2 je navodila svih 7 tabela, uključujući `owners`/`services`/`employees` | **Ispravka A/B preklapanja.** Korak 6 (`publish_profile(source=stari)`) već stvara `owners`/`services`/`employees`, i to **upsert-om po poslovnom ključu** → novi ID-jevi ne moraju biti isti kao izvorni. Da se `copy_operational` kopira i te tabele: (1) `owners.telegram_id` je `unique=True` (`child.py:63`) → konflikt kad A i B oba upišu ownera; (2) `appointments` kopirane SQL-om nose **izvorni** `employee_id`/`service_id` koji ne postoje u novoj šemi → FK puca ili pogađa pogrešan red. Zato `id_map` postaje obavezni ulaz u `copy_operational`, a §5.2 se svodi na operativni podskup. `employee_services` se dodaje u copy set sa guard-om (vidi §5.2). |
| **A20** | **`id_map` je NOVI izlaz `publish_profile`, ne postojeći** | §4.2 je pisao `publish_profile(source=stari, id_map)` kao da je `id_map` već ulaz | Dokazano u kodu: `publish_profile` (`bot_publisher.py:178-212`) **ne prima i ne vraća** nikakav mapping. Njegovi upsert-i rade **po imenu**: `_upsert_services` (`:137`) po `Service.name`, `_upsert_employee` (`:159`) po `Employee.name`, `_upsert_owner` (`:122`) po `Owner.telegram_id`. `_upsert_services` vraća samo `int` (`created`), ne objekte. Dakle spec je **izmišljao `id_map` kao postojeći** — Plan B ga mora **implementirati od nule**. Posledica: tri privremena helpera moraju promeniti potpis da vrate svoje ORM objekte, a `publish_profile` dobija novi ključ u povratnom `dict`-u. **Ovo je zaseban zadatak u Planu B**, ne deo A2. |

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
                 ├─ ensure_schema()             → database.py  (postoji, A18)
                 ├─ plan_clone()      → clone_plan.py   (NOVO, read-only)
                 ├─ backup_schema()   → services/backup.py (postoji)
                 ├─ create_bot()      → bot_publisher  (postoji, I1 popravljen)
                 ├─ publish_profile(source=stari) → id_map  (postoji + A2, **A20**)
                 ├─ copy_operational(id_map) → data_clone.py (NOVO)
                 └─ verify_clone()    → clone_plan.py
```

**Zašto `bot_cloner.py`, a ne `bot_publisher.py`:** `bot_publisher.py` je 235 linija;
`bots.py` je 357, `web_ui.py` je 331. Dodavanje klona u bilo koji od njih prelazi limit
od 400 linija. `bot_cloner.py` drži orkestraciju + HTTP rute; `clone_plan.py` je čist
(bez I/O, lako testabilan); `data_clone.py` je jedini modul sa `text()` SQL-om nad šemama.

### 3.1 Reuse tabela — šta već postoji

| Korak | postojeći mehanizam | Lokacija |
|---|---|---|
| Kreiranje configa + enkripcija tokena | `create_config()` | `scripts/create_bot.py:21` |
| Validacija `bot_id` | `is_valid_bot_id()` | `bot_publisher.py:57` |
| Odabir/spawn fathera | `pick_father()` / `spawn_father()` | `bot_publisher.py:73–79` |
| **Kreiranje ciljne šeme (A18)** | **`init_schema()` + `create_all`** | **`database.py:86`, `bot/child/startup.py:21-24`** |
| Registracija u registry | `INSERT "{father_schema}".bot_registry` | `bot_publisher.py:98` |
| Upsert vlasnika | `_upsert_owner()` | `bot_publisher.py:117` |
| Upsert delatnosti | `_upsert_services()` | `bot_publisher.py:132` |
| Upsert radnika | `_upsert_employee()` | `bot_publisher.py:151` |
| Raspored + lokacije | `_sync_schedules()` / `_sync_locations()` | `onboarding` (import `bot_publisher.py:15`) |
| Pisanje u child šemu | `child_session(db_cfg, bot_id)` | `bot_publisher.py:187` |
| Backup šeme | `backup_schema()` | `services/backup.py:58` |

**11 od 12 koraka postoji.** Novo: `clone_plan.py`, `data_clone.py`, `source` parametar,
`ensure_schema` poziv, ruta, forma, opcioni `copy_operational`, i **`id_map` izlaz
(A20)**. **Nijedan novi mehanizam kreiranja šeme nije izmišljen** — A18 samo poziva postojeći
`init_schema` + `create_all` iz `bot/child/startup.py:21-24`, prvi put izvan child startupa.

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
  "operational": {
    "appointments": 27,
    "client_history": 5,
    "employee_schedules": 4,
    "employee_services": 6,
    "recurring_rules": 0
  },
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
`information_schema.columns` za izvor. Ista lista se koristi u koraku 8, bez ponovnog
čitanja. Vidi §5.3 i §5.4.

### 4.2 Izvršenje

| # | Korak | Uslov | Mehanizam |
|---|---|---|---|
| 1 | Validacija `new_bot_id` | uvek | `is_valid_bot_id()` |
| 2 | Provera da `new_bot_id` ne postoji | uvek | config fajl + registry |
| 3 | `create_bot()` | uvek | postojeći (I1 popravljen) |
| 4 | **Kreiranje ciljne šeme** | uvek | `init_schema` + `create_all` (**A18**) |
| 5 | **Backup izvora + registry** | uvek (obavezan) | `backup_schema(izvor)` + `backup_schema(father)` — §4.2b |
| 6 | `publish_profile(source=stari) → id_map` | `A: profil` | postojeći + A2, **A20** |
| 7 | **Gate pariteta** | uvek, pre koraka 8 | NOVO, §5.4 (A7) |
| 8 | `copy_operational(id_map)` | `B: operativno` | NOVO, eksplicitne kolone (A6, A19) |
| 9 | `verify_clone()` | uvek | NOVO, read-only |
| 10 | Arhiviraj izvornika | `archive_source` flag | NOVO, A3 |

**Kreiranje ciljne šeme (4) ide POSLE `create_bot` (3), ne pre** — odluka vlasnika 2026-10-01.
Razlog je **redosledna bezbednost**: `create_bot` (`bot_publisher.py:68`) upisuje u `father.bot_registry`
i pravi config fajl. Ako bi šema kreirana prvo, a `create_bot` padne (503 nema fathera, 409
sukob, greška na disku), ostala bi **prazna child šema bez registry reda**. Korak 2 bi je
onda odbijao („već postoji"), a `cleanup_orphan_schemas` je ne bi obrisao jer nema podataka
(I2 pravilo: šema sa tabelama se ne briše). Obrnut redosled — registry prvo, šema drugi —
daje jednoznačno stanje: ili postoji registry red i šema, ili ništa.

**Gate pariteta (7) je uvek, i ide pre kopiranja (8)** — posle kreiranja šeme (4), jer
`CREATE TABLE IF NOT EXISTS` **ne dodaje kolone** postojećim tabelama. Upravo zato gate
(A7) ostaje obavezan **iako** klon sam kreira šemu.

**Nijedan korak ne briše podatke.** Backup (5) je mreža; sve ostalo samo dodaje.

### 4.2b Backup (5) — šta se zapravo backup-uje

Pošto korak 2 garantuje da `new_bot_id` **ne postoji**, ciljna šema u tom trenutku nema
sadržaj, pa `pg_dump --schema=<nova>` daje **prazan dump** (exit 0) — mreža koja nikad ne
uhvata ništa. Odluka vlasnika: backupuju se **izvorna** šema i `father` šema.

| Šta | Zašto | Kako |
|---|---|---|
| **Izvorna** šema | Jedina čiji se sadržaj čita u koraku 8; operater dobija referentni dump za proveru konačnog stanja | `backup_schema(db_cfg, source_bot_id, label="clone_src")` |
| **`father`** šema | Jedina koju korak 10 menja (`status='archived'`); `bot_registry` je bez nje nepovratno izmenjen | `backup_schema(db_cfg, father_schema, label="clone_registry")` |

Odluka vlasnika 2026-10-01: **oba** dump-a, bez `skip_backup` opcije (G2). Dump izvorne
šeme je veći i sporiji, ali jedini koji operateru pokazuje „šta je tačno klonirano", a
ponavlja se samo jednom po klonu.

### 4.3 Bezbednosne granice

| # | Granica | Mehanizam |
|---|---|---|
| **G1** | Bez `plan` koraka nema izvršenja | Rute ne primaju `confirm=true` bez prethodnog `plan_clone` u istom zahtevu ciklusa |
| **G2** | Backup je obavezan | Nema `skip_backup` opcije; backupuju se **izvorna** i **`father`** šema (§4.2b) |
| **G3** | Operativni deo ne kopira strukturu | Nova šema je već kreirana u koraku 4 (`init_schema` + `create_all`, **A18**); samo `INSERT..SELECT` |
| **G3b** | `copy_operational` **ne sme** dirati `owners`/`services`/`employees` | Vlasnost tih tabela je isključivo kod `publish_profile` (A19). SQL put ih prepisuje samo kroz `id_map`, i to **samo** operativne kolone koje na njih pokazuju (`appointments.owner_id` itd.) |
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

**Posledica:** `bot_id` se ne prepisuje — ni u jednoj koloni, ni u jednom upitu.

**A transformacija identiteta ipak postoji, i to je `id_map` (A19).** Iz prethodne rečenice
se ne može zaključiti da je kopiranje „trivialno `INSERT..SELECT`": `owners`/`services`/
`employees` se u novoj šemi dobijaju upsert-om, pa njihovi `id`-jevi **ne moraju** biti
izvorni. Zato operativne tabele u `INSERT..SELECT` prepisuju FK kolone preko `id_map` (§5.2).

Telegram ID-jevi (`owners.telegram_id`, `employees.telegram_id`,
`appointments.client_telegram_id`) se mapiraju u `publish_profile` (A5) — **ne** u SQL-u.

**Ali** „trivijalno `INSERT..SELECT`" je i dalje **pogrešno** po strukturi — i to je A6/F1.
Kopiranje je trivijalno po broju redova, ali ne i po strukturi: redosled kolona se razlikuje
(§5.3) i skup kolona može da se razlikuje (§5.4). Oba su tihi gubici podataka bez gate-a.

### 5.2 Vlasnost tabela i copy set (A19)

```
owners
  ├─→ services
  ├─→ employees ──→ employee_schedules
  │              └─→ employee_services ──→ services
  └─→ client_history
recurring_rules ──→ appointments (takođe → employees, owners, services)
```

Graf je isti, ali **ko kreira red** je bitno — i tu se rasklapa uvođenje greške:

| Tabela | Ko je kreira | Ključ upserta | Kako ID nastaje |
|---|---|---|---|
| `owners` | `publish_profile` (A) | `telegram_id` (`bot_publisher.py:122`) | upsert → novi `id` |
| `services` | `publish_profile` (A) | `name` (`:137`) | upsert po nazivu → novi `id` |
| `employees` | `publish_profile` (A) | `name` (`:159`) | upsert → novi `id` |
| `recurring_rules` | `copy_operational` (B) | eksplicitno, `GREATEST(max(id), …)` |
| `employee_schedules` | `copy_operational` (B) | eksplicitno, posle `employees` |
| `employee_services` | `copy_operational` (B) | eksplicitno, posle `employees` + `services` |
| `appointments` | `copy_operational` (B) | eksplicitno, posle svega navedenog |
| `client_history` | `copy_operational` (B) | eksplicitno, posle `owners` |

**Copy set za B je, dakle, 5 tabela:** `recurring_rules`, `employee_schedules`,
`employee_services`, `appointments`, `client_history`. `owners`, `services` i `employees`
nisu u copy setu — oni su ulaz `id_map`-a, ne izvor.

**Zašto ne „trivijalni `INSERT..SELECT` svih osam":** zato što A upsertuje po poslovnom ključu
(`services` i `employees` po **imenu**, `owners` po `telegram_id`), pa **izvorni `id` ne mora
postati novi `id`**. SQL koji bi slepo preslikao `appointments.employee_id = 17` bi stavio FK
na zaposlenog koji u novoj šemi možda ima `id = 23` — pogađa pogrešan red bez ijedne greške.
A uz `owners.telegram_id` `unique=True` (`child.py:63`), pisanje ownera i iz A i iz B je
direktan konflikt.

### 5.2a `id_map` — NOVO, i tačno šta sadrži (A20)

`id_map` **ne postoji u kodu** i mora se implementirati. Oblik:

```
id_map = {
    "owners":         {"111": 1},                    # telegram_id (str) → novi id
    "services":       {"Šišanje": 4, "Boja": 5},     # name → novi id
    "employees":      {"Ana": 6, "Marko": 7},        # name → novi id
}
```

**Zašto ključevi nisu izvorni `id`-jevi:** upsert radi po imenu (`_upsert_services:137`,
`_upsert_employee:159`), pa jedini pouzdani ključ za preslikavanje je **isti onaj po kome
je upsert tražio**. Ako bi `id_map` bio indeksiran po izvornom `id`, trebalo bi ga
napuniti pre upserta — za šta treba čitati izvornu šemu ručno, umesto da se iskoristi ono
što A već zna.

Obavezan uslov: **ime mora biti jedinstveno unutar ownera.** Ako dva zaposlena imaju isto
ime, `_upsert_employee` ih je već „spojio" u jedan red (`select` po imenu vraća
`scalar_one_or_none`, a drugi upsert neće ništa dodati) → mapping je gubitan pre nego što
počne. Zato `publish_profile` pri izvoru `source=` **mora** prijaviti duplikate imena kao
grešku, ne ih tiho spojiti.

**Ograničenje koje treba znati:** postojeći `_upsert_services` (`:136-152`) postojeće
delatnosti **ne ažurira** — samo dodaje nove po nazivu. Dakle klon **ne preuzima promene
trajanja/cene** usluga koje je operater menjao na izvoru; vredi se znati i prijaviti u
planu. A19 to ne popravlja jer bi promena trajanja/cene bila **kanonska izmena podataka**,
šire od opsega klona; prijavljuje se kao nalaz u backlog.

**Zato `id_map` postaje obavezni ulaz u `copy_operational`** (A2 ga je već predvideo za
A5/Telegram mapiranje). Njime se, u samom `INSERT..SELECT`, prepisuju:

| Tabela | Kolona | Prepis |
|---|---|---|
| `appointments` | `owner_id`, `service_id`, `employee_id` | `id_map` (bez preslikavanja → `NULL` za nullable, inače **blokiraj**) |
| `client_history` | `owner_id` | `id_map` |
| `employee_schedules` | `employee_id` | `id_map` |
| `employee_services` | `employee_id`, `service_id` | `id_map` |

`client_telegram_id` se **ne** prepisuje SQL-om — njega mapira A5 (`publish_profile`), §5.1.

**Guard za `employee_services`:** kopira se samo redovi koji postoje u novom `id_map`-u
(svaki `employee_id` **i** `service_id` mora da ima preslikavanje). Ako `id_map` ne pokriva
neki red, taj red se **preskače i prijavljuje u `clone_result`** — nikad tiho. Bez `id_map`-a
(B bez A) `employee_services` se uopšte ne kopira, i to se takođe prijavljuje; razlog je
šema delimično bez zaposlenih usluga, a ne tih gubitak podataka.

**Zašto `employee_services` uopšte u setu:** bez njih klon ima raspored zaposlenih
(`employee_schedules`) ali **nema nijedne veze zaposleni→usluga**, pa raspored ne može da
se primeni ni na jedan termin. Vezni redovi su mali (`INSERT..SELECT` jedne tabele) i
strogo se čuvaju kroz `id_map`.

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

Unutar **jedne transakcije**, sa FK proverom **uključenom**.

**Promena u odnosu na raniju verziju ovog dokumenta (A19):** ranije je ovde bio
`SET LOCAL session_replication_role = replica` na ulazu i `= DEFAULT` na izlazu, „da ne
bi FK-a smetala". Sa `id_map` prepisom (A19) FK vrednosti su **tačne**, pa ta mreža više
nije potrebna — i upravo suprotno, **isključivanje bi uklonilo jedinu proveru koja hvata
loš `id_map`**. Odluka vlasnika: proveru ne dirati. Loš `id_map` sada pada kao FK
violation → rollback (G4) → `clone_result` sa razlogom, umesto da tiho upiše termine na
pogrešnog zaposlenog.

Nakon kopiranja: `SELECT setval(pg_get_serial_sequence(...))` za svaku sekvencu u copy
setu, `GREATEST(max(id), last_value)` da se brojač ne vrati unazad. Ovo je potrebno jer
`id` se kopira **doslovno** sa izvora (izolovana šema → bez kolizije), pa sekvenca koja
je krenula od 1 posle `INSERT..SELECT` eksplicitnih `id`-eva nastavlja da broji od 1 i
sledeći običan `INSERT` bi pao na duplikat.

**Zašto eksplicitno `id` izvora, a ne `GENERATED` u cilju:** operativne tabele su u
izolovanoj šemi, pa nema kolizije sa izvorom, a **`id` se mora zadržati** da bi
`recurring_rule_id` i ostale veze ostale interne i konzistentne. Provera integriteta
posle prepisa je deo `verify_clone()` (korak 9).

### 5.4 Gate pariteta strukture (A7, F3)

`plan_clone` upoređuje skup kolona izvor/cilj za **svih 8 tabela** koje tok dodiruje — 3 koje
dodiruje A (`owners`, `services`, `employees`) i 5 iz copy seta B — i **blokira** pre
izvršenja ako se razlikuju. Prikaz u UI-ju: koja kolona nedostaje u kojoj šemi.

| Situacija | Ponašanje |
|---|---|
| Skupovi kolona identični (samo redosled različit) | OK — eksplicitne kolone pokrivaju |
| Cilj **nema** kolonu koju izvor ima | 🔴 **blokiraj**, prikaži naziv; traži `ALTER TABLE ADD COLUMN` ili migraciju izvora |
| Cilj **ima** kolonu koju izvor nema | 🟡 nastavi, ostavi `NULL`/default; prikaži u planu |
| Tabela ne postoji u cilju | 🔴 blokiraj |
| Tabela ne postoji u izvoru | ⚪ preskoči (nema je za kopiranje); prikaži u planu |

**Zašto i tabele koje dodiruje A:** `publish_profile(source=stari)` **čita** izvornu šemu
kroz ORM modele. Ako izvor nema kolonu koju model očekuje (`is_worker`,
`onboarding_complete`), čitanje puca — isto kao što bi `SELECT *` pucao za B. Gate ne
štiti samo `INSERT..SELECT`, štiti i put kojim se profil učitava.

**Napomena o prioritetu smera:** za 3 tabele iz A smer je „model je izvor istine"
(`src/models/child.py`), pa nedostatak u **izvoru** znači da je izvorna šema zastarela i
traži migraciju izvora. Za copy set smer je isti kao ranije — izvor čita, cilj prima.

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

**Šta `archived` zaista radi, a šta ne (provereno 2026-10-01):** svih 26 mesta u kodu koja
čitaju `BotRegistry` filtrira **`status == "active"`** ili **`is_active`** (npr.
`src/father/routes/bots.py:119,154,164,225`, `src/bot/father.py:150-151`,
`src/crews/father/db.py:334`). Nijedan ne razlikuje `archived` od bilo čega drugog — svi
traže tačno `"active"`.

Znači **`status='archived'` je informativno polje, ne mehanizam.** Arhiviranje bot-a
de facto radi **isključivo preko `is_active=false`**. `archived` daje operateru čitljivu
oznaku u UI-ju, ali da ga neko promeni u `'active'` dok `is_active` ostane `false`, bot
**nastavlja da bude isključen** (i obrnuto). Zato test iz §8.1 dokazuje isključenje preko
`is_active`, a ne preko `status`.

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
| Jedinični | `copy_operational` redosled tabela | tačan redosled iz FK grafa, **5 tabela** u copy setu (§5.2) |
| Jedinični | `copy_operational` ne dira `owners`/`services`/`employees` | nijedan `INSERT` u te tri tabele (G3b) |
| Jedinični | `id_map` preslikava FK u `INSERT..SELECT` | `appointments.employee_id` ide kao `id_map` izraz, ne sirovo |
| Jedinični | `id_map` bez pokrivanja za non-null FK | **blokirano**, ne upis sirovog izvornog `id` |
| Jedinični | `employee_services` guard | red bez pokrivenog `employee_id` se preskače **i prijavljuje** |
| Jedinični | FK provera nije isključena | u generisanom SQL-u **nema** `session_replication_role` |
| **Jedinični** | **A6: SQL sadrži eksplicitne kolone, ne `SELECT *`** | **`SELECT *` ne prolazi ni za jednu tabelu** |
| **Jedinični** | **A6: redosled kolona se ne menja** | **`payment_status` nikad ne ide u `id`** |
| **Jedinični** | **A7: paritet, cilj nema kolonu** | **blokirano, ne tiho preskočeno** |
| **Jedinični** | **A7: paritet, samo redosled različit** | **prolazi** |
| **Jedinični** | **A8: `grep bot_cloner_routes src/`** | **≥ 2 hita (import + upotreba)** |
| **Jedinični** | **A8: ruta na živom app objektu bez sesije** | **401, ne 404** (404 = nije montirana) |
| Jedinični | `id_map` prazan unos na nullable FK (`appointments.employee_id`) | upisuje `NULL`, ne stari `id` |
| Jedinični | `id_map` prazan unos na non-null FK (`appointments.service_id`) | **blokirano** (nema tihog pada na izvorni `id`) |
| Jedinični | A20: `publish_profile` vraća `id_map` sa 3 ključa | `owners`/`services`/`employees` prisutni |
| Jedinični | A20: `source=None` (template) vraća ponašanje identično | ključ `id_map` prisutan, ostalo isto |
| Jedinični | A20: duplikat imena zaposlenog pri `source=` | **greška, ne tiho spojen red** |
| Jedinični | A20: `id_map` ključevi su imena, ne izvorni `id`-jevi | `services["Šišanje"]`, ne `services[17]` |
| Jedinični | A10: arhiviranje isključuje bota | `is_active=false` izostavljuje iz `bots.py`-upita |
| Jedinični | G5: source == target | odbijeno, 400 |
| Integracioni | plan nad `frizer_e276ed25` | 27 termina, 6 delatnosti |
| Integracioni | puni ciklus A | brojevi pre == posle |
| Integracioni | puni ciklus A+B | isto, uključujući operativno |
| Integracioni | B bez A (nema `id_map`) | operativno se preskače **i prijavljuje**, ne tiho |
| Integracioni | FK kršenje namerno ubačeno (loš `id_map`) | rollback, `clone_result` sa razlogom |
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

**Plan A (završen, I1–I3):**

1. **Prvo** regresioni test: `create_bot` sa `godfather` `db_cfg` ne sme čitati
   `godfather.bot_registry`. Mora **PASTI** na trenutnom kodu. ✓
2. Zatim I1 fix → test prolazi. ✓
3. Zatim I2 (`cleanup_orphan_schemas`) i I3 (migracija). ✓

**Plan B (sledeći):**

4. **Prvo** test za **A20**: `publish_profile` vraća `id_map`; `source=None` ponašanje
   nepromenjeno; duplikat imena → greška. Mora **PASTI** pre implementacije.
5. Zatim **A2** test: `publish_profile(source=…)` čita izvor umesto template-a. Mora **PASTI**.
6. Zatim **A18** test: `ensure_schema` na nepostojeću šemu → šema i tabele postoje;
   na postojeću šemu → no-op. Mora **PASTI**.
7. Zatim **A19** test: `copy_operational` ne dira `owners`/`services`/`employees`; FK ide
   preko `id_map`; non-null bez pokrivenosti → blokiraj. Mora **PASTI**.
8. Zatim A6/A7/A8/A10 testovi pre implementacije.
9. Tek onda `clone_plan.py`, `data_clone.py`, `bot_cloner.py`, forma.

Bez koraka 1 ne vidimo da li je fix delovao — test koji nikad nije pao ne dokazuje ništa.
Isto važi za 4–8: **prvo pada, pa implementacija.**

**Redosled implementacije prati ovaj redosled, ne §4.2.** A20/A2 idu pre A18 jer `id_map`
ne zavisi od šeme cilja; A18 pre A19 jer `copy_operational` cilja šemu koju je klon tek
kreirao.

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
| **Termin upućuje na pogrešnog zaposlenog/uslugu** | 🔴 | **A19: FK prepis preko `id_map`; non-null bez pokrivenosti → blokiraj. FK provera ostaje uključena (§5.3), pa loš `id_map` pada kao violation, ne tiho.** |
| **Loš `id_map` upisuje termine na pogrešne redove** | 🔴 | A19 guard (non-null bez preslikavanja → blokiraj); FK provera ON; `verify_clone` (korak 9) broji nepodudarnosti |
| `id_map` nije dostupan (B bez A) | 🟡 | `employee_services` se preskače **i prijavljuje**; operativni brojevi se ne prepisuju tiho |
| Dupli `bot_id` pri kloniranju | 🟡 | Validacija korak 2; jedinična ograničenja na registryju |
| Klon u letu | 🟡 | `copy_operational` je transakcija; konkurencija se vidi u `verify_clone` |
| **Ciljna šema ne postoji u trenutku klona** | 🟡→✅ | **A18: klon sam kreira šemu (`init_schema` + `create_all`), ne čeka child proces. `create_all` je `checkfirst` → no-op ako bot već radi.** |
| Regression u `publish_profile` | 🟡 | `source=None` je podrazumevano → ponašanje identično |
| **`id_map` ne postoji — spec ga je izmišljao** | 🔴 | **A20: Plan B ga implementira od nule; tri helpera menjaju potpis da vrate ORM objekte; `publish_profile` dobija novi ključ u povratnom `dict`-u** |
| **Duplikat imena zaposlenog** — upsert po imenu (`_upsert_employee:159`) tiho spaja dve osobe u jedan red, mapping gubitan pre početka | 🔴 | `publish_profile` pri `source=` **mora** prijaviti duplikat imena kao grešku; `id_map` je bez toga nepotpun tiho |
| **`_upsert_services` ne ažurira postojeće usluge** (`:136-152`) — klon ne preuzima promene trajanja/cene | 🟡 | Van opsega klona (kanonska izmena podataka); **prijavljuje se u `clone_result` i backlog**, ne popravlja se tiho |
| **`status='archived'` ne menja ponašanje** — svih 24 upotrebe `BotRegistry` filtrira `status == "active"` ili `is_active`, nijedna ne razlikuje `archived` | ⚪ | A10: `archived` je **informativno**; `is_active` je izvor istine. Test dokazuje da arhiviranje isključuje bota iz `bots.py:119,154,164,225` |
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