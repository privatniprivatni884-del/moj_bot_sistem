# Godfather: Kreiranje child bota + propagacija profila + nadoknada poruka — Dizajn dokument

**Datum:** 2026-08-11
**Status:** REALIZOVANO

**Povezani dokumenti:** [2026-07-27-father-godfather-data-forward-design.md](2026-07-27-father-godfather-data-forward-design.md), [2026-07-27-godfather-dashboard-design.md](2026-07-27-godfather-dashboard-design.md), [2026-08-09-owner-child-bot-dizajn.md](../plans/2026-08-09-owner-child-bot-dizajn.md).

## Goal

Godfather dobija mogućnost da **kreira i publikuje child bot** na osnovu template-a + Telegram ID-ova, sa **vlasničkim i radničkim profilom**, kroz 3 interfejsa (Web UI, Telegram Mini App, bot komande). Dodatno, sistem prati **nadoknadu propuštenih poruka vlasniku** kad je bio nedostupan.

## Opseg

- **Pod-projekat A (ovaj spec):** Father API za kreiranje/publikovanje (template + vlasnik + radnici), Godfather Web UI forme, Telegram bot komande, i catch-up poruka vlasniku.
- **Van opsega (sledeći pod-projekti):** Telegram Mini App, klijentski profili, infrastruktura za hosting (dolazi kasnije — dizajn mora biti spreman, ali se sada implementira lokalno).

## Trenutno stanje (polazna tačka)

- `scripts/create_bot.py` — CLI skripta koja generiše `bot_id` (template + random hex), kreira config, enkriptuje token (od @BotFather), primenjuje template. Postoji ali NIJE izložena kao API.
- Father ima `_child_session` (fallback.py:174) — context manager koji prebacuje `search_path` na child šemu (`bot_id.replace("-", "_")`). **Mehanizam pisanja u child šemu već postoji.**
- Child pri registraciji šalje `owner_telegram_id` + `template` (registry_client.py:106-110).
- Template fajlovi (`templates/*.toml`) sadrže usluge, raspored, lokacije (preko `load_template`, `merge_template_additive`, `apply_template_to_config`).
- `PendingEvent` + `_flush_pending` — event queue ka father-u (ne pokriva poruke vlasniku).
- Godfather već ima: aiohttp Web UI (templates/*.html), Telegram bot (`_telegram_bot_task` u bot/godfather.py), API rute (routes/).
- Telegram bot token se NE može programski generisati — dobija se samo kroz @BotFather.

## Dva odvojena toka kreiranja

| | Tok A — klijent hostuje | Tok B — mi hostujemo (full packet) |
|---|---|---|
| **Ko kreira bota** | Klijent kod @BotFather, dostavi token | Klijent dostavi token (ili uputstvo), mi sve ostalo |
| **Ko hostuje** | Klijentov uređaj/server | Naš server (budućnost) |
| **Dostupnost** | Zavisi od klijenta (internet, održavanje) | Mi garantujemo — uvek radi |
| **U godfather UI** | "Uvedi postojeći bot" (token + template + profili) | "Kreiraj bot za klijenta" (isti proces + status hosted) |

Oba toka koriste **isti backend proces** (kreiranje config + template + profili + registracija), razlikuju se samo u statusu hostinga. Status bota: `pending` (dok se token ne potvrdi), `hosted` (Tok B), `client_hosted` (Tok A).

## Arhitektura

```
┌─────────────────────────────────────────────┐
│  GODFATHER (web UI + telegram bot + API)     │
│  ├─ Web UI forme (kreiranje bot, vlasnik,    │
│  │   radnici)                                │
│  ├─ Telegram bot komande (wizard, rezerva)   │
│  └─ poziva Father API                        │
└────────────────┬────────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────────┐
│  FATHER (API)                                │
│  ├─ POST /api/publish-profile               │
│  ├─ GET /api/profile                        │
│  ├─ POST /api/create-bot                    │
│  └─ _child_session → piše u child šemu       │
└────────────────┬────────────────────────────┘
                 │ propagira template + profili
                 ▼
┌─────────────────────────────────────────────┐
│  CHILD ŠEMA (frizer_e276ed25)                │
│  Owner, Employee, Service, Schedule          │
└─────────────────────────────────────────────┘
```

## Komponente

### 1. Father API rute (novo)

#### `POST /api/create-bot`
- Zahtev: `{"bot_id": "...", "template": "frizer", "owner_telegram_id": 123, "token": "...", "hosting": "client"|"hosted"}` (token od @BotFather).
- Proces (reuse `scripts/create_bot.py` logike kao servis):
  1. Validira: template postoji, bot_id validan, owner_telegram_id broj, token format.
  2. Generiše config (apply_template_to_config), enkriptuje token.
  3. Registruje u father (BotRegistry).
  4. Vraća status + bot_id.
- Autorizacija: `require_auth` (master key).

#### `POST /api/publish-profile`
- Zahtev: `{"bot_id": "...", "owner_telegram_id": 123, "template": "frizer", "employees": [{"telegram_id": 456, "name": "Ana"}, ...]}` (`employees` opciono — hibrid).
- Proces:
  1. Otvori child šemu kroz `_child_session`.
  2. **Template propagacija:** Service iz template-a (upsert po nazivu), ScheduleOverride/raspored, lokacije.
  3. **Vlasnički profil:** upsert `Owner` po `telegram_id`; popuni iz template-a (`business_name`, `timezone`, `language`, `name`).
  4. **Radnički profili:** za svakog iz `employees` → upsert `Employee` (telegram_id, name, owner_id); ako lista nije data → koristi postojeće Employee zapise.
  5. **Radnički raspored:** primeni template raspored na svakog radnika (EmployeeSchedule) ili ostavi globalni.
  6. Povratna poruka: koliko Service/Owner/Employee kreirano/ažurirano.
- Autorizacija: `require_auth` + provera da pozivaoc ima pravo (owner ili godfather).

#### `GET /api/profile?bot_id=...`
- Vraća trenutno stanje: vlasnik (Owner), radnici (Employee), usluge (Service), raspored.
- Autorizacija: `require_auth`.

### 2. Godfather Web UI (proširiti postojeće)

Nove stranice/forme (reuse postojećih `templates/*.html` pattern):
- **Kreiraj bot** — forma: template (dropdown), owner_telegram_id, token, hosting (client/hosted) → POST /api/create-bot.
- **Uvedi postojeći bot** (Tok A) — forma: bot_id, template, owner_telegram_id → POST /api/publish-profile.
- **Unos radnika** — forma: lista `telegram_id + name` (dinamički dodaj) → POST /api/publish-profile (employees deo).
- **Pregled profila** — GET /api/profile → prikaz vlasnika, radnika, usluga.

### 3. Telegram bot komande (godfather, rezerva)

- `/kreiraj_bot <template> <owner_id> <token> [hosting]` — wizard za kreiranje.
- `/publikuj_profil <bot_id>` — wizard: unos vlasnika, pa radnika.
- `/profil <bot_id>` — pregled.
- (Reuse postojećeg godfather Telegram handlera pattern.)

### 4. Nadoknada propuštenih poruka vlasniku (catch-up)

**Mehanizam (preporučeno — kombinacija):**
1. **Primarno — Telegram delivery:** uspešno poslate poruke Telegram sam dostavi kad vlasnik postane online (ugrađeno, do 30 dana). Bez izmena.
2. **Safety net — nova tabela `owner_notifications`** (u child šemi):
   - Polja: `id`, `owner_id`, `bot_id`, `text`, `created_at`, `delivered_at` (nullable).
   - Bot upisuje poruku ovde **samo kad `send_message` vlasniku baci error** (blokada, prekid).
   - Kad se utvrdi da je vlasnik dostupan (sledeći uspešan send / health check) → bot šalje **sažetak**: "Dok ste bili nedostupni: N poruka" + pojedinačne, pa markira `delivered_at`.
3. **Praćenje perioda:** nema posebnog praćenja "prvi nedostupan → dostupan"; jednostavno se čuvaju neisporučene poruke i nadoknade pri sledećem uspešnom kontaktu. (YAGNI — ne pravimo kompleksan tracker; Telegram već pokriva online/offline.)

## Fajlovi (okvirno)

| Fajl | Promena |
|------|---------|
| `src/services/bot_publisher.py` (novo) | logika kreiranja bota + propagacije (reuse create_bot.py, templates, profile_loader) |
| `src/father/routes/bots.py` | `POST /api/create-bot`, `POST /api/publish-profile`, `GET /api/profile` |
| `src/models/child.py` | nova tabela `OwnerNotification` |
| `src/godfather/routes/web_ui.py` | nove forme (kreiraj bot, uvedi bot, radnici, profil) |
| `src/godfather/templates/` | novi HTML template-i |
| `src/godfather/telegram/` | nove komande (kreiraj_bot, publikuj_profil, profil) |
| `src/services/notifications.py` (novo) | catch-up logika (write owner_notifications, sažetak pri povratku) |
| `tests/` | rute, propagacija, web forme, komande, catch-up |

## Kućna pravila

- Bez komentara u kodu; fajlovi ≤ 400 linija; coverage ≥ 90%; suite zelen; ruff čist.
- Korisnički vidljive poruke srpski.
- `_child_session` pattern za pisanje u child šemu (postoji, reuse).
- Autorizacija na svim novim rutama (`require_auth`).

## Testiranje

- API: create-bot (validacija, registracija), publish-profile (upsert Service/Owner/Employee, hibrid radnici, povratna poruka), get-profile.
- Web UI: forme renderuju, POST radi.
- Bot komande: wizard tokovi.
- Catch-up: kad send vlasniku padne → upiše u owner_notifications; kad dostupan → sažetak + markira delivered.
- Suite zelen, coverage ≥ 90.

## Van opsega (sledeći pod-projekti)

- Telegram Mini App (web UI unutar Telegrama).
- Klijentski profili (ClientHistory).
- Infrastruktura za hosting (server, deploy) — dizajn spreman, implementacija kasnije.
- Web dashboard za upravljanje svim botovima (postoji delom u godfather dashboard).

## Implementacione napomene

Namerena odstupanja realizacije od ovog dizajna (svesne odluke, bez izmene koda):

- **Status bota i hosting:** spec predviđa statuse `pending`/`hosted`/`client_hosted`; implementacija upisuje `status="active"`, a `hosting` se vraća u odgovoru ali se ne perzistira u `BotRegistry`. Infrastruktura za hosting je van opsega (van opsega iznad) — status i perzistencija hostinga se dorade u sledećem pod-projektu.
- **EmployeeSchedule:** spec dozvoljava „ili ostavi globalni" (korak 5 publish-profile). Template-i ne nose raspored po radniku, pa se `EmployeeSchedule` ne upisuje — radnici koriste globalni raspored iz template-a preko `_sync_schedules`.
