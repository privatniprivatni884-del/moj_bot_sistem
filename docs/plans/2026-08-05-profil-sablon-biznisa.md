# Dizajn: Profil (šablon) strukture biznisa

> Status: **realizovano**
> Datum: 2026-08-05

## 1. Problem

Svaki novi child bot je počinjao **prazan** — vlasnik je morao ručno da dodaje usluge, raspored, lokacije i zaposlene. `scripts/create_bot.py` je upisivao samo `template` naziv u config, a struktura profila iz `templates/*.toml` se **nikada nije prenosila** u novi bot.

Cilj: kada neko dobije bota, odmah se veže za odabrani profil i **struktura se automatski učitava**, čime se dalja konfiguracija svodi na dopunu (telefon, email, poziv zaposlenih).

## 2. Arhitektura — kako to sada radi

```
                        ┌──────────────────────────┐
   admin                │  templates/<profil>.toml │  (centralno, deljeno)
   ┌──────────┐         └───────────┬──────────────┘
   │ create_bot.py --template frizer│
   └─────┬────┘                     │ load_template("frizer")
         ▼                          ▼
   config/<bot_id>.toml ◄───── struktura (services, schedule, locations, settings)
         │
         │ prvi start child bota
         ▼
   sync_config_to_db ──► baza (usluge, raspored, lokacije)
         │
         ▼
   vlasnik: /profil <naziv> ──► aditivno doda strukturu postojećem botu
   admin:   /propagiraj <naziv> ──► osveži strukturu svih botova tog profila
```

## 3. Komponente i moduli

| Modul | Lokacija | Odgovornost |
|---|---|---|
| Template fajlovi | `templates/*.toml` (11 profila) | Usluge + raspored + osnovna podešavanja |
| Učitavanje template-a | `src/templates.py` | `load_template(name)`, `list_templates()` |
| Merdž strukture (novi) | `src/profile_loader.py` | `apply_template_to_config` + `merge_template_additive` |
| Kreiranje bota | `scripts/create_bot.py` | Učitava template i ubacuje strukturu u novi config |
| `/profil` komanda (novi) | `src/handlers/profile_load.py` | Owner učitava strukturu profila u postojeći bot |
| Popunjenost profila | `src/handlers/profile_completeness.py` | `/popunjenost` — checklista vlasnik + zaposleni |
| Sync u bazu | `src/services/onboarding.py` | `sync_config_to_db` (usluge + raspored + lokacije), `sync_locations_to_db` |
| Registracija kod father | `src/services/registry_client.py` | Šalje `template` naziv father-u |
| Godfather propagate | `src/godfather/services.py` | `/api/propagate-template`, `propagate_template` — šalje strukturu |
| Invite zaposlenih | `src/handlers/employees.py` | `/dodaj_zaposlenog` → `?start=zaposleni_{kod}` link |

## 4. Dve vrste merdža (`src/profile_loader.py`)

### 4.1 `apply_template_to_config(template_data, cfg)` — za novi bot

Kopira strukturu cele: `services`, `schedule`, `locations` (lista → dict ključ po `name`). Skalari se preuzimaju iz profila **samo ako već nisu postavljeni** (CLI pobeđuje). Token i owner se **nikada** ne uzimaju iz profila.

### 4.2 `merge_template_additive(template_data, cfg)` — za postojeći bot

Aditivni merdž bez prepisivanja:
- usluge se dodaju samo ako ime već ne postoji (ključ: `name`),
- raspored samo ako `(day_of_week, start_time, end_time)` već ne postoji,
- lokacije samo ako `name` već ne postoji,
- skalari samo ako nisu postavljeni.

Koriste ga `/profil` (config fajl + baza) i `propagate_template` (config fajlovi botova).

### 4.3 Skalari koji se preuzimaju iz profila

`timezone`, `language`, `location`, `cancel_deadline_min`, `booking_horizon_days`, `booking_type`, `buffer_minutes`, `reminder_before_hours`, `reminder_before_2_hours`, `recurring_enabled`, `base_currency`, `display_currency`, `currency_rate`.

`template` naziv se **uvek postavlja iz CLI/komande**, ne preuzima se iz profila kao podatak.

## 5. Format `templates/*.toml`

Trenutni fajlovi sadrže: `template`, `timezone`, `language`, `cancel_deadline_min`, `booking_horizon_days`, `[[bot.services]]`, `[[bot.schedule]]`.

Kod **podržava** i `location` + `[[bot.locations]]` (lista → dict), ali **nijedan template ih još ne definiše** — dodavanje je opciono i bezbedno (aditivni merdž).

## 6. Uočeni i ispravljeni bug — cancel deadline

Templates i godfather su koristili `cancel_deadline_minutes`, a `BotConfig`/`cancel.py` su koristili `cancel_deadline_min` — Pydantic nije mapirao template ključ, pa bi deadline pao na default 120min iako je profil definisao 480min (tetovaza).

**Rešeno:** standardizovano na `cancel_deadline_min` u svih 11 template-a, godfather listing-u (`src/godfather/services.py`) i formatter-u (`src/godfather/telegram/formatters.py`). Test (`tests/unit/test_templates.py`) garantuje da svaki profil ima int `cancel_deadline_min` i da stari ključ ne postoji.

## 7. Tokovi korišćenja

### 7.1 Novi bot (admin)

```
scripts/create_bot.py --template frizer --owner-id <id>
  → config/<bot_id>.toml dobija usluge/raspored/podešavanja iz profila
  → prvi start: sync_config_to_db → baza
```

### 7.2 Postojeći bot (vlasnik)

```
/profil frizer
  → aditivni merdž u config fajl (merge_template_additive)
  → sync_config_to_db → baza (idempotentno, postojeće se ne dira)
  → poruka: dodato usluga / raspored dana / lokacija
```

### 7.3 Propagacija na više botova (admin, godfather)

```
/propagiraj frizer  (ili POST /api/propagate-template)
  → propagate_template(dbc, "frizer")
  → za svaki config/<id>.toml gde je bot.template == "frizer":
       merge_template_additive + upis
  → vraća { propagated_to, bots[], fathers[] }
```

Botovi sa drugim profilom se **ne diraju**. Da bi se struktura prenela u bazu, bot se mora restartovati (startup → `sync_config_to_db`) ili vlasnik pokrene `/profil <naziv>`.

## 8. Pravila i garancije

1. Token i owner se uvek uzimaju iz CLI-a, nikad iz profila.
2. CLI/komanda pobeđuje nad profilom za skalare.
3. `sync_config_to_db` je jedini put do baze (startup, `/profil`); lokacije se sinhronizuju kroz `sync_locations_to_db` iz `sync_config_to_db`.
4. Aditivni merdž ne prepisuje postojeće usluge/raspored/lokacije.
5. Povratna kompatibilnost: postojeći `config/*.toml` bez strukture i dalje rade.

## 9. Test plan

| Test | Šta pokriva |
|---|---|
| `test_templates.py` | svaki profil ima int `cancel_deadline_min`, nema stari ključ, ima services+schedule |
| `test_profile_loader.py` | `apply_template_to_config` (kopira, CLI pobeđuje, token/owner netaknuti, lokacije lista→dict) i `merge_template_additive` (aditivno, dedup, lokacije) |
| `test_create_bot.py` | config sadrži strukturu iz profila, owner/token netaknuti, nepoznat template greška |
| `test_profile_load.py` | `/profil`: owner check, dostupni profili, nepoznat profil, merdž + sync, vlasnik nije u bazi |
| `test_onboarding.py` | `sync_config_to_db` kreira owner/usluge/raspored/lokacije, idempotentno |
| `test_godfather_propagate.py` | `propagate_template`: primenjuje samo na botove tog profila, čuva postojeće, preskače nečitljive, vraća bots/fathers |
| `test_godfather_routes.py` | `/api/propagate-template`: invalid json, no db, success, not found |

## 10. Status realizacije

| Sprint | Commit |
|---|---|
| 1. Ispravka cancel deadline bug-a | `fdeb8ff` |
| 2. Prenos strukture pri kreiranju bota | `fa52aa1` |
| 3. `/profil` komanda u child botu | `75b346d` |
| 4. Godfather propagate_template šalje strukturu | `cf1106a` |
| 5. Cleanup (startup dupli poziv lokacija, sync dizajn sa kodom) | — |

## 11. Napomene iz realizacije

- `startup.py` više ne vrši posebnu sinhronizaciju lokacija — lokacije pokriva `sync_config_to_db` (u skladu s pravilom "jedini put do baze"); time je uklonjen i latentni bug koji je koristio zatvorenu sesiju.
- CSV/JSON template-ovi za unos podataka (`template_import.csv` itd.) postoje odvojeno u `src/handlers/bulk_import/templates.py` i nisu deo ovog feature-a.
