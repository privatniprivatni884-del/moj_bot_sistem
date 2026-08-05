# Dizajn: Profil (šablon) strukture biznisa

> Status: predlog za realizaciju
> Datum: 2026-08-05

## 1. Problem

Svaki novi child bot trenutno počinje **prazan**. Vlasnik mora ručno da:
- dodaje usluge (`/dodaj_usluga`),
- postavlja radno vreme,
- dodaje lokacije,
- poziva zaposlene.

`scripts/create_bot.py` samo upiše `template` naziv u config, a **struktura profila se ne prenese**. Postojeći `templates/*.toml` fajlovi (frizer, zubar, depilacija…) već sadrže usluge i raspored — ali se oni **nikada ne ubace u novi bot**.

Cilj: kada neko dobije bota, odmah se veže za odabrani profil i **struktura se automatski učitava**, čime se dalja konfiguracija svodi na dopunu (telefon, email, poziv zaposlenih).

## 2. Postojeće stanje (istraživanje koda)

| Komponenta | Lokacija | Šta radi |
|---|---|---|
| Template fajlovi | `templates/*.toml` (11 profila) | Usluge + raspored + osnovna podešavanja |
| Učitavanje template-a | `src/templates.py` (`load_template`, `list_templates`) | Čita TOML, validira ime |
| Kreiranje bota | `scripts/create_bot.py` | Stvara `config/{bot_id}.toml` ali **bez strukture** |
| Config model | `src/config.py` `BotConfig` | Sadrži `services`, `schedule`, `locations`, `template` |
| Sync u bazu | `src/services/onboarding.py` `sync_config_to_db` | Usluge + raspored iz config fajla → baza (na startu) |
| Registracija kod father | `src/services/registry_client.py` | Šalje `template` naziv father-u |
| Godfather listing | `src/godfather/services.py` | `/api/templates`, `propagate_template` (trenutno samo broji) |
| Invite zaposlenih | `src/handlers/employees.py` | `/dodaj_zaposlenog` → generiše `?start=zaposleni_{kod}` link |
| Aktivacija invite | `src/bot/child/handlers.py` | Radnik klikne link → vezan kao zaposleni |

## 3. Uočeni bug — cancel deadline razlika

Postoje **dva različita imena** za isto podešavanje:

| Izvor | Ime polja | Vrednost |
|---|---|---|
| `templates/*.toml` (11 fajlova) | `cancel_deadline_minutes` | 120–480 |
| `src/godfather/services.py` (listanje) | `cancel_deadline_minutes` | čita iz template-a |
| `src/godfather/telegram/formatters.py` | `cancel_deadline_minutes` | prikaz |
| `src/config.py` `BotConfig` | `cancel_deadline_min` | default 120 |
| `src/handlers/cancel.py` | `cfg.bot.cancel_deadline_min` | koristi deadline |

**Posledica:** kada se template jednom prenese u `BotConfig` (ili kada se kreira bot iz profila), ključ `cancel_deadline_minutes` se **ignoriše** (Pydantic ga ne mapira), pa bi deadline uvek pao na default 120min — iako je profil definisao npr. 480min (tetovaza).

**Rešenje:** standardizovati na `cancel_deadline_min` svuda:
- `templates/*.toml` → preimenovati ključ,
- `src/godfather/services.py` i `formatters.py` → čitati `cancel_deadline_min`,
- testovi: dodati asercije da svaki template ima `cancel_deadline_min`.

## 4. Dizajn funkcije

### 4.1 Tok vezivanja profila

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
   vlasnik: /dodaj_zaposlenog Ime ──► šalje radniku link ?start=zaposleni_{kod}
```

### 4.2 Šta profil sadrži (prošireni `templates/*.toml` format)

```toml
[bot]
template = "frizer"
timezone = "Europe/Belgrade"
language = "sr"
cancel_deadline_min = 120
booking_horizon_days = 14
location = "Knez Mihailova 5"

[[bot.services]]
name = "Šišanje"
duration_minutes = 30
price = 15.0

[[bot.schedule]]
day_of_week = 1
start_time = "09:00"
end_time = "17:00"

[[bot.locations]]
name = "Salon"
address = "Knez Mihailova 5"
```

### 4.3 Moduli

| Modul | Odgovornost |
|---|---|
| `src/templates.py` (postoji) | `load_template`, `list_templates` — ostaje |
| `src/profile_loader.py` (novo) | `apply_template_to_config(template: dict, cfg: dict) -> dict` — merdž strukture u config dict |
| `scripts/create_bot.py` (izmena) | nakon `load_template`, ubaci services/schedule/locations/settings u novi config |
| `src/handlers/profile_completeness.py` (postoji) | ostaje — prikazuje popunjenost |

### 4.4 Pravila merdža

1. `services`, `schedule`, `locations` iz profila se **kopiraju cele** u config (bot počinje sa strukturom profila).
2. `template`, `timezone`, `language`, `cancel_deadline_min`, `booking_horizon_days`, `location` se preuzmu iz profila **ako nisu eksplicitno dati** u CLI/`--template`.
3. `owner_id` i `token_encrypted` se uvek uzimaju iz CLI argumenta (profil **ne definiše** vlasnika/token — to je admin opseg).
4. `sync_config_to_db` ostaje jedini put do baze — bez novog migratornog koda.

## 5. Implementacija — plan realizacije

### Sprint 1: Ispravka cancel deadline bug-a (pre svih profila)
1. Preimenovati `cancel_deadline_minutes` → `cancel_deadline_min` u svih 11 `templates/*.toml`.
2. Izmeniti `src/godfather/services.py` (čitanje) i `src/godfather/telegram/formatters.py` (prikaz).
3. Dodati test u `tests/unit/test_templates.py`: svaki template ima `cancel_deadline_min` int.
4. Proveriti godfather testove koji koriste template polja.

### Sprint 2: Prenos strukture profila pri kreiranju bota
1. Novi `src/profile_loader.py` sa `apply_template_to_config`.
2. Izmeniti `scripts/create_bot.py` da učitava template i merdžuje u config.
3. Testovi: `tests/unit/test_profile_loader.py` (merdž, prioriteti, validacija), proširiti `tests/unit/test_create_bot.py`.

### Sprint 3 (opciono): /profil komanda u child botu
1. Nova komanda `/profil <naziv>` (owner) koja učitava profil i dodaje strukturu u bazu idempotentno.
2. Testovi po uzoru na `profile_completeness`.

### Sprint 4 (opciono): Godfather propagate
1. `propagate_template` da stvarno šalje strukturu (nije nužno za MVP).

## 6. Test plan

| Test | Šta pokriva |
|---|---|
| `test_templates.py` | svaki profil ima `cancel_deadline_min`, `services`, `schedule` |
| `test_profile_loader.py` | merdž strukture, prioritet CLI vs profil, validacija imena |
| `test_create_bot.py` | config sadrži usluge/raspored/lokacije iz profila |
| godfather formatters | prikazuje `cancel_deadline_min` |
| child `_on_startup` | `sync_config_to_db` učitava usluge u bazu (postojeći test) |

## 8. Status realizacije

| Sprint | Status |
|---|---|
| 1. Ispravka cancel deadline bug-a | ✅ commit `fdeb8ff` |
| 2. Prenos strukture profila pri kreiranju bota | ✅ commit `fa52aa1` |
| 3. /profil komanda u child botu | ✅ commit `75b346d` |
| 4. Godfather propagate_template šalje strukturu | ✅ commit (sledeći) |

Napomene iz realizacije:
- `propagate_template` sada primenjuje strukturu šablona na sve lokalne
  child config-e vezane za taj šablon (aditivno, bez izmene tuđih profila);
  vraća `propagated_to`, `bots` i `fathers`.
- Lokacije se sinhronizuju kroz `onboarding.sync_locations_to_db`, pozvan i
  iz startup-a i iz `sync_config_to_db`.

## 9. Rizici

- Template fajlovi su vlasnički sadržaj (cene) — prenos u config je ok, ali se ne smeju menjati tokeni/owner.
- `locations` polje: `BotConfig.locations` je `dict`, a template `[[bot.locations]]` je lista — potreban mapiranje (npr. `{name: {...}}`).
- Povratna kompatibilnost: postojeći `config/{bot_id}.toml` bez strukture i dalje rade (merdž samo pri kreiranju).
