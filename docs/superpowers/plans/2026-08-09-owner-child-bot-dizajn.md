# Vlasnički deo child bota — Dizajn dokument

**Status:** REALIZOVANO (implementacija završena, testovi prođu). Ovaj dokument je specifikacija za implementaciju koja je sada u produkciji.

**Goal:** Jedinstven i konzistentan vlasnički UX u child botu: čisto vlasnički meni, uniformna autorizacija kroz registar, konzistentan `/pomoc`, svi meniji generisani iz registra, uklonjene ručne i duplirane stvari.

**Opseg:** Samo vlasničke komande u child botu (ne godfather bot, ne klijentski/zaposleni deo). Preventivno sređivanje — nema kritičnog bug-a koji se rešava.

**Povezani dokument:** redizajn dugmića (konzistentan UI jezik u chatu, komande → dugmići, vlasnik kao jedini radnik) — [2026-08-10-button-redesign-design.md](../specs/2026-08-10-button-redesign-design.md). Ovaj dizajn pokriva strukturu vlasničkog dela; dugmićki UI i interaktivne komande su nastavak definisan u povezanom spec-u.

---

## 1. Trenutno stanje (dijagnoza)

### 1.1 Dva paralelna vlasnička menija

Postoje **dva odvojena menija za vlasnika** sa **različitim strukturama**, što zbunjuje i duplira održavanje:

| | ReplyKeyboard (`/start`) | InlineKeyboard (`/pomoc`) |
|---|---|---|
| Lokacija | `MENU_LAYOUT["owner"]` u `src/commands/spec_data.py:29` | `HELP_MENUS["owner"]` u `src/handlers/guidance.py:37` |
| Struktura | `services, book, cancel_apt` / `my_appts, owner_services, reports` / `settings` | Usluge, Zaposleni, Termini, Podešavanja, Sve komande |
| Vlasničke stavke | `my_appts`, `owner_services`, `reports`, `settings` | Usluge, Zaposleni, Termini, Podešavanja |
| Napomena | Pomešane sa klijentskim stavkama | Grupe ne odgovaraju `MENU_LAYOUT` |

### 1.2 Autorizacija na tri mesta

1. `src/commands/wiring.py:13` — registar gate: `spec.owner_only → require_owner(handler)` (jedino mesto koje treba da postoji).
2. `src/services/guidance.py:57` — `resolve_role` za meni odluku (ko je ko). OK, druga svrha.
3. `src/bot/child/handlers.py:202` — direktna provera `user.id != cfg.bot.owner_id` u `show_owner_appointments` — **zaobilazi registar gate**, duplira logiku.

### 1.3 Meniji sa hardkodovanim komandama

`show_owner_services_menu`, `show_owner_reports`, `show_owner_settings` (i `HELP_MENUS`) sadrže ručno upisane liste komandi koje:
- ne prate registar (rizik rasipanja: `/statistika` se prikazuje, a nije u registru; `/backup` se prikazuje, a uklanjamo ga),
- nisu i18n (samo srpski; `MENU_LABELS["en"]` nije pokriven),
- koriste stara imena (npr. `/import`, `/sablon_csv`) umesto kanon-ID-eva.

### 1.4a `/statistika` — prikazana, ali nema handler

`show_owner_reports` prikazuje `/statistika` kao komandu, ali **ne postoji** ni handler ni `CommandSpec` za statistiku u child botu — samo tekstualni unos. Vlasnik želi statistiku/analitiku svog bota, pa se komanda **zadržava i dobija implementaciju** (koristi postojeći `generate_daily_report` iz `src/services/reporter.py`).

### 1.4 Ručna backup komanda

`CommandSpec(id="backup", handler=cmd_backup)` u `src/commands/spec_data_child.py:65` + `src/handlers/backup_cmd.py` omogućavaju vlasniku ručni backup bilo kada. Backup je već automatika (noćni cron `scripts/backup.sh`, rotacija 14 dana, mesečni restore-verify). Ručna komanda nije poželjna — vlasnik ne sme imati mogućnost da backupuje kad mu padne na pamet.

### 1.5 Broj komandi

Ukupno 41 komanda sa `owner_only=True`. Raspodela po kategorijama:

| Kategorija | Broj | Komande (kanon ID) |
|---|---|---|
| sistem | 3 | online_placanje, podesavanje, rezervna_kopija (backup → ukloniti) |
| usluge | 3 | add_service, list_services, remove_service |
| klijenti | 5 | client, my_clients, mark_arrival, client_search, unmet_requests |
| blacklist | 3 | block, unblock, list_blocked |
| zaposleni | 5 | add_employee, remove_employee, list_employees, add_employee_service, link_services |
| raspored | 7 | employee_schedule, working_day, non_working_day, non_working_period, modify_day, schedule_override, delete_override |
| promo | 3 | promotion, remove_promotion, notify_clients |
| profil | 2 | profile (biznis šablon → Podešavanja), profile_completeness (checklist → Izveštaji) |
| izvestaji | 1 | daily_report (+ statistics — nova, zadržava postojeći tekstualni unos) |
| uvoz | 9 | import, export, import_log, cancel_import, template_csv, template_json, import_appointments, import_appointments_log, cancel_appointments_import |

### 1.6 Stale KEYBOARD konstante (Minor #3)

`OWNER_KEYBOARD`, `CLIENT_KEYBOARD`, `EMPLOYEE_KEYBOARD` u `src/bot/child/handlers.py:18-41` su definisane i exportovane (`__init__.py`), ali ih **ništa u `src/` ne koristi** — routing ide preko `build_role_keyboard` → `registry.build_menu`. Koriste ih samo testovi (`tests/unit/test_menu.py`, `tests/unit/test_child.py`). Mrtav kod — ukloniti zajedno sa testovima koji ih referenciraju.

### 1.7 `/backup` u `_handle_owner_help_action`

Pored `show_owner_reports`, `/backup` se tvrdo navodi i u `_handle_owner_help_action["settings"]` (guidance.py:207). Ovaj tekst se menja pri uklanjanju backup komande.

### 1.8 Duplirani prikaz termina + `help_all` bez „Zatvori" dugmeta

- `show_owner_appointments` (reply) i `_handle_owner_help_action["appointments"]` (edit) dupliraju prikaz termina — konsolidovati na jedan prikaz.
- `handle_help_callback` za `help_all` koristi `edit_message_text(text)` **bez** InlineKeyboard-a, dok `cmd_help` dodaje „❌ Zatvori" (Minor #4). Pri redizajnu `HELP_MENUS` i ovo se rešava („Zatvori" dugme i nakon „Sve komande").

### 1.9 Kalendar postoji, ali samo za izuzetke rasporeda

`src/handlers/calendar.py` već implementira dva kalendara:
- **`start_calendar`** (`cal:` prefiks) — izbor datuma (zakazivanje, neradni dan, promo period; mode single/range, min/max dana).
- **`start_view_calendar`** (`calv:` prefiks) — **pregled** sa `marked` oznakama (`dict[date, str]`, prefiks na danu) i navigacijom po mesecima; klik na dan → `_handle_override_detail`, „📋 Tekst lista" → `_handle_override_text_list`.

Trenutno se **view kalendar koristi samo za izuzetke rasporeda** (`schedule_overrides.py`: `cmd_list_overrides` pravi `marked = {datum: 🔴/🟢}`). Zahtev: isti view mehanizam prikazati i za **zakazane termine** — dani sa terminima označeni (po statusu), klik na dan → lista termina (vreme, klijent, radnik). `route_view_calendar_callback` (calendar.py:314) je trenutno tvrdo vezan za override detalje i mora postati parametrizovan ili razgranat.

### 1.10 Komande bez opisa i bez preciznih poruka grešaka

- `CommandSpec.help: dict[str, str]` postoji, ali ga **nijedna child komanda nema popunjen** (0 u `spec_data_child.py`, 13 u `spec_data_godfather.py`). `/pomoc` zato prikazuje komande **bez opisa** (prazno iza `—`).
- Poruke grešaka na pogrešan unos su **neujednačene**: ~134 poruke „Koristite:/Koristi:/Neispravan/nije pronađen" raštrkane po handler-ima, bez standarda za obavezne argumente, primere i preduzlove (npr. „prvo dodaj radnika, pa mu poveži uslugu").

### 1.11 Template-i (father) vs vlasnički deo

- **Template = delatnost** koju vlasnik obavlja (11 fajlova u `templates/*.toml`: frizer, zubar, kozmeticki_salon, masaza, depilacija, sminka, tetovaza, piercing, manikir_pedikir, fitness_trener, profesor).
- Svaki template sadrži **samo**: `[bot]` postavke (timezone, language, cancel_deadline_min, booking_horizon_days) + `[[bot.services]]` (name, duration_minutes, price) + `[[bot.schedule]]` (day_of_week, start/end_time). **Nema** lokacija, zaposlenih, promo.
- `get_template_list`/`get_template_detail` (godfather) i `list_templates`/`load_template` (`src/templates.py`) su izvor template-ova; `/profil <naziv>` (profile_load) već učitava template u config.
- **Vlasnički meni/komande su fiksni (hardkodovani u registru), a ne zavise od template-a** — vlasnički deo ne sme da pretpostavlja da je template uzet ili da su usluge/raspored prisutni.

### 1.12 Nema komandi za lokacije

`Location` model postoji i koriste ga onboarding wizard, `/profil` i zakazivanje (`loc:` callback). Ali **nema komande u registru** za upravljanje lokacijama — vlasnik ih može dodati/izmeniti samo kroz onboarding wizard ili `/profil`. Posle setup-a nema načina da doda/lista/obriše lokaciju bez ponovnog učitavanja profila.

### 1.13 Recurring termini — neimplementirani (napomena)

`RecurringRule` model + `recurring_enabled` flag (config, default False) + delimično otkazivanje serije u `cancel.py` postoje. Ali **booking flow ne nudi recurring step** (plan `2026-07-27-recurring-appointments.md` nije implementiran) i **nema vlasničke komande** za pregled/upravljanje serijama. Ovo je zahtevan feature — zaseban plan, van ovog dizajna.

### 1.14 Mrtvi handleri i `/radno_vreme` (Minor #6)

`schedule_handler` (employee_schedule.py:240) i `unmet_demand_handler` (unmet_demand.py:112) su module-level `MessageHandler`-i koji se **ne registruju nigde** (mrtav kod). `/radno_vreme` tekst iz review-a — proveriti da li je aktivna komanda ili samo tekstualni ostatak. Ukloniti mrtvi kod.

---

## 2. Ciljno stanje (dizajn)

### 2.1 Meni vlasnika (ReplyKeyboard, `/start`)

Čisto vlasnički meni — bez klijentskih stavki (`services`, `book`, `cancel_apt`). Vlasnik ne zakazuje sebi kao klijent kroz meni; klijentima zakazuje kroz „Termini" podmeni.

```
MENU_LAYOUT["owner"] = [
    ["Termini", "Usluge", "Izveštaji", "Podešavanja"],
]
```

4 stavke, 1 red — odgovara odluci „4 podmenija (kao sada)". Svaka otvara podmeni u obliku **InlineKeyboard** dugmadi (pritisak → prikaz komandi te sekcije). `on_menu_text` se proširuje za podmeni routing.

### 2.2 Podmeniji — mapiranje svih komandi

| Podmeni | Kategorije | Komande (kanon ID) |
|---|---|---|
| **Termini** | klijenti | client, my_clients, mark_arrival, client_search, unmet_requests, calendar (novo: kalendar termina) |
| **Usluge** | usluge + promo | add_service, list_services, remove_service, promotion, remove_promotion, notify_clients |
| **Izveštaji** | izvestaji + profil(checklist) | daily_report, statistics (novo), profile_completeness |
| **Podešavanja** | zaposleni, raspored, uvoz, blacklist, sistem, profil(šablon) | add_employee, remove_employee, list_employees, add_employee_service, link_services, employee_schedule, working_day, non_working_day, non_working_period, modify_day, schedule_override, delete_override, import, export, import_log, cancel_import, template_csv, template_json, import_appointments, import_appointments_log, cancel_appointments_import, block, unblock, list_blocked, online_placanje, podesavanje, profile |

**Podešavanja** je veliko (27 komandi) — podmeni se otvara kao InlineKeyboard sa **5 podsekcija**, svaka vodi na komande te sekcije:

```
👤 Zaposleni | 🗓 Raspored | 📥 Uvoz/Izvoz
🚫 Blokade | ⚙️ Sistemsko
```

Pritisak na podsekciju → prikaz komandi te sekcije (InlineKeyboard ili tekst sa komandama iz registra). „profile" (biznis šablon) i „podesavanje" (setup wizard) idu u „⚙️ Sistemsko".

### 2.3 `/pomoc` (InlineKeyboard) — ujednačiti sa menijem

`HELP_MENUS["owner"]` menja strukturu da odgovara podmenijima iz 2.2:

```
Usluge | Termini | Izveštaji | Podešavanja
📋 Sve komande
```

Grupe idu na iste sekcije kao podmeniji (jedan izvor istine). Ukloniti zastarele stavke koje vode na hardkodovane tekstove.

### 2.4 Jedinstvena autorizacija

- **Jedini gate:** registar — `wiring.py` omota `require_owner` za svaki `owner_only` CommandSpec.
- Ukloniti direktnu proveru `user.id != cfg.bot.owner_id` iz `show_owner_appointments` (handlers.py:202).
- `resolve_role` ostaje za odluku o meniju (koji meni prikazati), to je druga svrha — ne menja se.

### 2.5 Meniji generisani iz registra

- `show_owner_*` i `HELP_MENUS` grade se iz registra po kategoriji (`registry.commands_for(role="owner", category=...)`), umesto hardkodovanih tekstova.
- Kanon imena (sr/en) se prikazuju; aliasi se ne prikazuju u meniju.
- i18n: sve stavke imaju sr **i en** (proširiti `MENU_LABELS` i `HELP_MENUS` na en gde nedostaje).

### 2.6 Uklanjanje ručne backup komande

- Ukloniti `CommandSpec(id="backup", ...)` iz `spec_data_child.py`.
- Ukloniti `src/handlers/backup_cmd.py` (i uvoz u spec_data).
- Ukloniti `/backup` iz `show_owner_reports` i iz `HELP_MENUS` (guidance.py).
- Ako postoji test za `cmd_backup` — ukloniti ga.

### 2.7 `/statistika` — nova komanda (analitika vlasnika)

- Dodati `CommandSpec(id="statistics", handler=cmd_statistics, names={"sr": "statistika", "en": "statistics"}, owner_only=True, category="izvestaji")`.
- `cmd_statistics` (novi, u `src/handlers/report.py` ili novi fajl) poziva postojeći `generate_daily_report(sm, owner_id, cfg)` i šalje `ReportData.text` vlasniku — ista analitika kao dnevni izveštaj, dostupna na komandu.
- Prikazuje se u „Izveštaji" podmeniju umesto fantomskog teksta.

### 2.8 Uklanjanje stale KEYBOARD konstanti (Minor #3)

- Ukloniti `OWNER_KEYBOARD`, `CLIENT_KEYBOARD`, `EMPLOYEE_KEYBOARD` iz `src/bot/child/handlers.py` (mrtav kod).
- Ukloniti iz `__init__.py` exporta.
- Ukloniti/zameniti testove koji ih koriste (testovi sada verifikuju `build_role_keyboard`/`registry.build_menu`).

### 2.9 Konsolidacija prikaza termina i „Zatvori" dugme u `/pomoc`

- Jedan prikaz termina za vlasnika: podmeni „Termini" poziva `show_owner_appointments`; `_handle_owner_help_action["appointments"]` poziva isto (bez duplirane logike).
- `help_all` (i sve akcije u `HELP_MENUS`) vraćaju „❌ Zatvori" dugme — rešava Minor #4.

### 2.10 Mesečni kalendar zakazanih termina (novo)

- **Ulaz:** nova stavka u podmeniju „Termini" — npr. „📅 Kalendar termina".
- **Označavanje dana (marks):** upit nad `Appointment` za tekući mesec (`owner_id`, `appointment_date` u mesecu); svaki dan sa terminima dobija oznaku po **statusu** — predlog: `🔴` confirmed (potvrđeni), `🟢` completed (završeni), `⚪`/bez oznake slobodan dan; otkazani/no-show po potrebi (odluka pri implementaciji). Više statusa istog dana → prioritetna oznaka.
- **Klik na dan → detalj dana:** lista termina tog datuma: `HH:MM–HH:MM — ime klijenta — radnik` (radnik = `Appointment.employee_id` → `Employee.name`, za `employee_id=None` „—").
- **Navigacija:** tekući mesec otvoren na startu, ◀ ▶ kroz mesece (bez gornje granice), „◀️ Nazad" i „❌ Zatvori" kao kod izuzetaka.
- **Razgranavanje `route_view_calendar_callback`:** trenutno vodi uvek na `_handle_override_detail`; parametrizovati (npr. `calv` state nosi `view_type`: `overrides` | `appointments`) ili dodati poseban rout za termine. Postojeći override tok ostaje netaknut.

### 2.11 Precizni opisi komandi i poruke grešaka

**Važi za SVE komande** — postojeće (46) i nove dodate u ovom dizajnu (`statistics`, `add_location`, `list_locations`, `remove_location`, kalendar ulaz). Svaka komanda mora imati:

**Opisi komandi (sve child komande, 46 + nove):**
- Svaki `CommandSpec` u `spec_data_child.py` dobija `help` polje (sr **i** en) sa: kratkim opisom (šta komanda radi), obaveznim argumentima u `<>`, i primerom poziva.
- Prikaz: u `/pomoc` (već koristi `registry.help_text`) i u podmenijima/`show_owner_*`.
- Format opisa (sr): `Kratak opis.\nUzima: <arg1> <arg2>\nPrimer: /komanda vrednost1 vrednost2`.
- Npr. `/dodaj_uslugu`: `Dodaje novu uslugu u ponudu.\nUzima: <naziv> <trajanje_min> <cena> [opis]\nPrimer: /dodaj_uslugu Šišanje 30 1500`.

**Poruke grešaka (standard za sve handler-e):**
- Svaki neispravan unos vraća poruku sa 4 dela: **greška** (šta nije u redu), **tačan format**, **primer**, i **preduzlov** (šta vlasnik mora prethodno da uradi da komanda bude funkcionalna).
- Npr. `/povezi_usluge` bez usluga: „Nema usluga za povezivanje. Prvo dodajte uslugu: /dodaj_uslugu <naziv> <min> <cena> (primer: /dodaj_uslugu Šišanje 30 1500), pa onda ponovo pokrenite ovu komandu."
- Greške validacije formata (npr. pogrešan broj argumenata, loš datum, loša cena): „Neispravan format. Koristite: /komanda <arg1> <arg2> (primer: /komanda vrednost1 vrednost2)."
- Greške preduzlova (npr. radnik ne postoji, nema usluga, nema termina): eksplicitno kažu šta nedostaje i kako to pripremiti.
- Tekst poruka: srpski (user-facing), konzistentan šablon svuda.

**Obaveza za nove komande:** svaka komanda dodata ovim dizajnom mora proći isti standard:
- `statistics`: opis „Prikazuje analitiku bota (termini, otkazivanja, prihod, klijenti)" + bez argumenata; poruka za nedostupnu bazu.
- `add_location` / `list_locations` / `remove_location`: opis + argumenti + primer; greške: pogrešan format, lokacija već postoji / ne postoji, preduzlov (npr. „nema lokacija — dodajte /dodaj_lokaciju <naziv>").
- Kalendar ulaz (podmeni): kratak opis u podmeniju šta otvara; bez argumenata.

### 2.12 Integracija postojećeg edit toka termina

Postoji ceo tok za izmenu termina: `✏️ Izmeni` dugme u `show_owner_appointments` (`callback_data="edit_sel:<id>"`) → `src/handlers/edit/` (`edit_select_handler`, `edit_select_callback` u `src/bot/child/main.py:91`). Dizajn to uključuje:

- „Termini" podmeni zadržava pristup postojećem `show_owner_appointments` (koji nudi „✏️ Izmeni") — ne menja se tok izmene.
- Novo „📅 Kalendar termina" takođe vodi na isti edit tok: klik na dan → detalj termina → „✏️ Izmeni" (isti `edit_sel:<id>`) — jedan put za izmenu, dva ulaza (lista i kalendar).
- Nema duplirane logike; oba ulaza koriste `show_owner_appointments` prikaz ili zajednički builder.

### 2.13 Onboarding wizard i `/setup`

- `_maybe_start_onboarding` (`handlers.py:85`) automatski pokreće `start_owner_wizard` kad vlasnik nema nijednu uslugu — prvi kontakt vodi kroz dodavanje usluga, zaposlenih, radnog vremena i lokacija.
- `/setup` (`cmd_setup` → isti wizard) dostupan i kasnije iz „⚙️ Sistemsko".
- Dizajn zadržava oba ulaza (automatika + komanda) kroz isti `start_owner_wizard`; pominje se radi potpunosti i da se ne slomi pri redizajnu menija (wizard pokreće `reply_text`, a meni se menja na podmenije — nema sukoba).

### 2.14 Usklađivanje sa template-ima (father)

- **Template = delatnost** (frizer, zubar…); **profil = vlasnikov biznis config**. Terminologija u dizajnu koristi „template" za predložak delatnosti.
- **Meniji i komande ostaju fiksni** (iz registra) i ne zavise od toga da li je template uzet — vlasnički deo mora raditi i sa praznim botom (sve komande dostupne, poruke grešaka kažu šta nedostaje).
- **Setup koristi template kao polaznu tačku:** `start_owner_wizard` prvo pita vlasnika da li želi da učita template delatnosti (lista iz `list_templates()`) — ako da, učitava services+schedule iz template-a, a vlasnik dodaje zaposlene/lokacije naknadno. Ako ne, postojeći ručni tok (usluge → zaposleni → radno vreme → lokacije).
- **Kategorije podmenija odgovaraju strukturi template-a:** services → „Usluge", schedule → „Raspored" (u Podešavanja), employees/locations → „Podešavanja" sekcije. Ovo je osnova mapiranja u 2.2 — nema promene postojećeg mapiranja, ali se potvrđuje usklađenost.
- **`/profil <naziv>` ostaje** kao način da vlasnik učita template u postojeći config (ne menja se semantika); ulazi u „⚙️ Sistemsko".

### 2.15 Komande za upravljanje lokacijama (novo)

Vlasnik dobija mogućnost upravljanja lokacijama **bez ponovnog wizarda/profila**:
- `CommandSpec(id="add_location")` — `/dodaj_lokaciju <naziv> [adresa]` → dodaje `Location` (owner_id, name, address).
- `CommandSpec(id="list_locations")` — `/lista_lokacija` → lista aktivnih lokacija vlasnika.
- `CommandSpec(id="remove_location")` — `/obrisi_lokaciju <naziv>` → deaktivira/uklanja lokaciju.
- Kategorija: „zaposleni" (ili nova „lokacije"); smeštaj: „Podešavanja" podmeni — u sekciju sa Zaposleni (obrada lokacija uz zaposlene) ili zasebna sekcija (odluka pri implementaciji).
- `Location` iz wizarda i `/profil` ostaje; nove komande su komplementarne.

### 2.16 Cleanup mrtvog koda (Minor #6)

- Ukloniti `schedule_handler` (employee_schedule.py) i `unmet_demand_handler` (unmet_demand.py) ako se nigde ne registruju.
- Proveriti `/radno_vreme`: ako je aktivna komanda u registru — zadržati; ako je samo tekst — ukloniti tekst ili registrovati pravu komandu.

---

## 3. Konkretne promene po fajlovima

| Fajl | Promena |
|---|---|
| `src/commands/spec_data_child.py` | Ukloniti `CommandSpec(id="backup")` i uvoz `cmd_backup`; dodati `CommandSpec(id="statistics")` |
| `src/handlers/backup_cmd.py` | Brisanje fajla |
| `src/handlers/report.py` | Dodati `cmd_statistics` (poziva `generate_daily_report`) |
| `src/commands/spec_data.py` | `MENU_LAYOUT["owner"]` → čisto vlasnički (4 stavke); `MENU_LABELS["sr"/"en"]` proširiti za nove stavke |
| `src/bot/child/handlers.py` | Ukloniti direktnu owner proveru u `show_owner_appointments`; `show_owner_*` graditi iz registra; ukloniti `/backup`; `/statistika` → registar (statistics); ukloniti stale `OWNER_KEYBOARD`/`CLIENT_KEYBOARD`/`EMPLOYEE_KEYBOARD`; `_menu_action`/`on_menu_text` → podmeni routing + InlineKeyboard podmeniji |
| `src/handlers/guidance_owner.py` | `start_owner_wizard`: opcija učitavanja template-a (lista iz `list_templates()`) kao polazna tačka; inače postojeći ručni tok |
| `src/handlers/guidance.py` | `HELP_MENUS["owner"]` uskladiti sa podmenijima; ukloniti `/backup` iz `_handle_owner_help_action`; konsolidovati prikaz termina; „Zatvori" dugme i za `help_all`; i18n |
| `src/handlers/calendar.py` | Parametrizovati view kalendar: `view_type` (overrides / appointments); podrška za marks po statusu termina |
| `src/handlers/schedule_overrides.py` | Postojeći override tok zadržati; (opciono) izdvojiti zajednički „detalj dana" |
| `src/bot/child/handlers.py` | Dodati ulaz „Kalendar termina" u podmeni „Termini" (poziva view kalendar sa appointment marks); kalendar detalj dana vodi na `edit_sel:<id>` izmenu |
| `src/commands/spec_data_child.py` | Dodati `help` (sr/en) za svih 46 komandi — opis + argumenti + primer |
| handler-i (svih ~20 fajlova u `src/handlers/`) | Unifikovati poruke grešaka po šablonu: greška + format + primer + preduzlov |
| `src/commands/spec_data_child.py` | Dodati `CommandSpec(id="add_location")`, `list_locations`, `remove_location` (sr/en, owner_only, sa `help` opisom); dodati `help` (sr/en) za svih 46 postojećih komandi — opis + argumenti + primer |
| novi handler fajl ili `src/handlers/locations.py` | `cmd_add_location`, `cmd_list_locations`, `cmd_remove_location` (rad sa `Location` modelom); poruke grešaka po šablonu (format + primer + preduzlov) |
| `src/handlers/report.py` | Dodati `cmd_statistics` (poziva `generate_daily_report`) + poruke grešaka po šablonu |
| `src/commands/spec_data_child.py` | (statistics) dodati `help` opis sr/en |
| `src/handlers/employee_schedule.py` / `src/handlers/unmet_demand.py` | Ukloniti mrtve module-level `schedule_handler`/`unmet_demand_handler` (Minor #6) |
| `src/bot/child/__init__.py` | Ukloniti stale KEYBOARD konstante iz exporta |
| `src/commands/registry.py` | (opciono) dodati `commands_for(role, category)` helper ili postojeći `help_text` pokriva |
| `tests/unit/test_menu.py` | Prilagoditi testove novoj `MENU_LAYOUT` i podmeni routing-u; ukloniti stale KEYBOARD testove |
| `tests/unit/test_child.py` | Zameniti reference na stale KEYBOARD konstante; prilagoditi `show_owner_appointments` testove (bez direktne owner provere) |
| `tests/` | Test za uklonjeni backup; test da `show_owner_*` ne sadrži `/backup`; test i18n menija; test `help_all` sa „Zatvori" dugmetom; test `cmd_statistics` |
| `docs/vlasnik-komande.md` | Ažurirati sekcije child bota: novi meni vlasnika, uklonjen `/backup` |

---

## 4. Odluke (potvrđene u brainstormingu)

1. Podmeniji se otvaraju kao **InlineKeyboard** dugmadi, svaka vodi na komande te sekcije.
2. **Podešavanja** → InlineKeyboard sa **5 podsekcija** (Zaposleni / Raspored / Uvoz-Izvoz / Blokade / Sistemsko), svaka vodi na komande.
3. `/statistika` — **zadržava se** i dobija implementaciju kao nova komanda `statistics` (koristi `generate_daily_report`), radi analitike vlasnika; uklanja se fantomski tekstualni unos.
4. `Termini` podmeni uključuje postojeće `show_owner_appointments` (prikaz termina) kao prvu opciju.
5. **Mesečni kalendar termina** — koristi postojeći view kalendar (`start_view_calendar`); dani sa terminima označeni po statusu; klik na dan → vreme, klijent, radnik; navigacija napred/nazad.
6. **Precizni opisi i greške** — sve child komande (46) dobijaju `help` (sr/en: opis + argumenti + primer); poruke grešaka unifikovane po šablonu greška + format + primer + preduzlov.
7. **`profile` (biznis šablon) → „⚙️ Sistemsko"; `profile_completeness` (checklist) → „Izveštaji"**.
8. **Edit tok termina** (`edit_sel:` → `src/handlers/edit/`) — zadržava se; i lista i kalendar vode na njega.
9. **Onboarding wizard** (`_maybe_start_onboarding` + `/setup`) — zadržava se, isti `start_owner_wizard` za oba ulaza.
10. **Usklađivanje sa template-ima** — template = delatnost, profil = biznis config; meniji/komande fiksni (ne zavise od template-a); setup nudi učitavanje template-a kao polaznu tačku; `/profil <naziv>` ostaje.
11. **Nove komande za lokacije** — `add_location`, `list_locations`, `remove_location` (owner, „Podešavanja"); vlasnik uredjuje lokacije bez wizarda/profila.
12. **Recurring termini** — napomena za zaseban plan (nije u ovom dizajnu); ovde se ne implementira.
13. **Minor #6** — uklanjanje mrtvih `schedule_handler`/`unmet_demand_handler` i provera `/radno_vreme`.

---

## 5. Test plan (za implementaciju)

- Registar: broj owner komandi = 40 (posle uklanjanja backup-a), backup više ne postoji u `COMMANDS`; `statistics` postoji sa `owner_only=True`.
- `MENU_LAYOUT["owner"]` sadrži samo 4 vlasničke stavke; klijentske (`services`, `book`, `cancel_apt`) odsutne.
- `on_menu_text` → svaka od 4 stavke otvara InlineKeyboard podmeni; `Podešavanja` otvara 5 podsekcija.
- `show_owner_*` sadrže samo kanon komande iz registra (ne sadrže `/backup`), i to i na sr i na en; `/statistika` u „Izveštaji" ide na registar (statistics).
- `cmd_statistics` poziva `generate_daily_report` i šalje `ReportData.text` (test sa mock session-om).
- `show_owner_appointments` nema direktnu owner proveru (nije potrebna — registar gate štiti).
- `HELP_MENUS["owner"]` struktura odgovara `MENU_LAYOUT["owner"]`.
- `help_all` (i sve `/pomoc` akcije) vraćaju „❌ Zatvori" dugme.
- `OWNER_KEYBOARD`/`CLIENT_KEYBOARD`/`EMPLOYEE_KEYBOARD` više ne postoje u `src/`.
- `_handle_owner_help_action["appointments"]` poziva isti prikaz kao „Termini" podmeni (nema duplirane logike).
- **Kalendar termina:** marks sadrže dane sa `Appointment`-ima tekućeg meseca; oznaka po statusu; klik na dan prikazuje vreme, klijenta i radnika; navigacija ◀ ▶ radi; override tok (`calv` za izuzetke) ostaje netaknut i oba režima koegzistiraju.
- **Opisi:** svaki `CommandSpec` u `spec_data_child.py` ima ne-prazan `help` na sr i en — **uključujući nove** (`statistics`, `add_location`, `list_locations`, `remove_location`); `/pomoc` prikazuje opis + argumente + primer.
- **Greške:** test da bar po jedan handler iz svake kategorije (usluge, zaposleni, raspored, uvoz, blacklist, klijenti) vraća poruku sa 4 dela (greška + format + primer + preduzlov) na pogrešan unos; **nove komande** (`statistics`, lokacije) takođe vraćaju poruke sa 4 dela.
- **Edit tok:** kalendar detalj dana i „Termini" podmeni oba vode na `edit_sel:<id>`; postojeći `edit_select_handler` testovi i dalje prolaze.
- **Onboarding:** `_maybe_start_onboarding` i `/setup` pokreću isti wizard; meni izmena ne lomi wizard (`reply_text` i podmeni koegzistiraju).
- **Template usklađenost:** setup wizard nudi listu template-a (`list_templates()`); učitavanje template-a puni services+schedule; meni i komande rade i bez template-a (prazan bot); `/profil <naziv>` test ostaje zelen.
- **Lokacije:** `add_location`/`list_locations`/`remove_location` postoje u registru sa `owner_only=True`; dodaju/čiste `Location` redove; greške prate šablon (npr. `/dodaj_lokaciju <naziv> [adresa]`).
- **Minor #6:** `schedule_handler`/`unmet_demand_handler` se ne registruju (test da su uklonjeni ili da se ne importuju u `main.py`); `/radno_vreme` status potvrđen.
- Ceo suite zelen, coverage ≥ 90, `ruff check src/ tests/` čisto.

---

## 6. Izvan opsega

- Godfather bot (vlasnikov globalni bot) — poseban tok, ne dirati u ovom planu.
- Klijentski i zaposleni deo child bota.
- `resolve_role` refaktoring.
- Implementacija — ovaj dokument je specifikacija; plan sa checkbox task-ovima se pravi kad vlasnik odobri početak.
