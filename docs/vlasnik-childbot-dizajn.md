# Vlasnički deo child bota — ekstrakcija i dizajn

> Radni dokument: izvlačenje svih komandi i funkcija koje pripadaju **vlasniku**
> na child botu, plus radni deo za dizajn pregled svake stavke.
> Tehnički izvor: `src/bot/child/handlers.py`, `src/handlers/*`, `src/bot/child/main.py`.

## 1. Vlasnički meni

Kada vlasnik pokrene `/start` dobija ReplyKeyboard sa 6 dugmića
(`src/bot/child/handlers.py:18`, `OWNER_KEYBOARD`):

| Dugme | Šta radi | Funkcija |
|-------|----------|----------|
| 📅 Zakaži termin | Tok zakazivanja (usluga → zaposleni → datum) | `show_services_for_booking` |
| ❌ Otkaži termin | Pregled i otkazivanje | `show_my_appointments` |
| 📋 Termini | Lista predstojećih termina + dugme ✏️ Izmeni | `show_owner_appointments` |
| 🛠 Usluge | Meni upravljanja uslugama | `show_owner_services_menu` |
| 📊 Izveštaji | Meni izveštaja | `show_owner_reports` |
| ⚙️ Podešavanja | Meni podešavanja | `show_owner_settings` |

## 2. Vlasničke komande — 30 sa owner proverom

Sve ove imaju proveru `user.id != owner_id` (vlasnik jedini).

| Grupa | Komande | Fajl |
|-------|---------|------|
| Usluge | `/dodaj_usluga`, `/lista_usluga`, `/obrisi_usluga` | services.py |
| Zaposleni | `/dodaj_zaposlenog`, `/ukloni_zaposlenog`, `/lista_zaposlenih` | employees.py |
| Zaposleni (usluge) | `/dodaj_uslugu_zaposlenom`, `/povezi_usluge` | employee_services.py |
| Zaposleni (raspored) | `/raspored_zaposlenog` | employee_schedule.py |
| Klijenti | `/klijent`, `/moji_klijenti`, `/oznaci_dolazak`, `/klijent_pretraga` | client_commands.py |
| Blokade | `/blokiraj`, `/odblokiraj`, `/lista_blokiranih` | blacklist.py |
| Import/Export | `/import`, `/export`, `/template_csv`, `/template_json`, `/import_log`, `/ponisti_import` | bulk_import/ |
| Import termina | `/import_termini`, `/import_termini_log`, `/ponisti_import_termina` | import_appointments.py |
| Promocije | `/promocija`, `/obrisi_promociju`, `/obavesti_klijente` | promotion.py, notify_clients.py |
| Profil | `/profil`, `/popunjenost` | profile_load.py, profile_completeness.py |

## 3. Nalaz — analiza (2026-08-08)

### Kako je nalaz nastao
Prilikom ekstrakcije vlasničkih komandi, grep za proveru uloge je tražio samo
inline obrazac `if not user or user.id != _get_owner_id(context): return`. Time su
preskočene komande koje zaštitu rešavaju **`@require_owner` decoratorom**, pa je
prvobitno pogrešno prijavljeno da 10 komandi nema zaštitu.

### Potvrđeno stanje (provereno u kodu)
- **Sve vlasničke komande su zaštićene** — nema sigurnosnog propusta.
- Zaštita ide kroz **dva mehanizma**:

| Mehanizam | Broj komandi | Primer |
|-----------|-------------|--------|
| `@require_owner` decorator (`src/decorators/owner_check.py`) | 10 | `/backup`, `/dnevni_izvestaj`, `/setup`, `/neradni_dan`, `/izmeni_dan`... |
| Inline provera `user.id != _get_owner_id(context)` | 30 | `/dodaj_usluga`, `/dodaj_zaposlenog`, `/blokiraj`... |

### Posledice nekonzistentnosti
1. `_get_owner_id` helper je **dupliran u 11 fajlova** (services, employees, blacklist,
   client_commands, promotion, bulk_import, import_appointments, profile_load,
   profile_completeness, notify_clients, employee_schedule, edit/select) — isti kod
   na više mesta, rizik od divergencije.
2. **Različit UX pri odbijanju:** decorator šalje poruku "Samo vlasnik može da koristi
   ovu komandu.", a inline provere **tiho vraćaju** bez ikakve poruke — korisnik ne
   zna zašto komanda ne reaguje.
3. Inline provere su **nijeme** (silent return); decorator ima bolje ponašanje.

### Odluka (C1)
Ujednačiti sve vlasničke komande na `@require_owner` decorator, ukloniti duplirane
`_get_owner_id` helper-e. Time se dobija jedna definicija zaštite i konzistentna
poruka pri odbijanju. Status: **uradio (2026-08-08)** — svih 30 komandi prebačeno na
`@require_owner`; `_get_owner_id` uklonjen iz 9 fajlova; zadržani samo tihi file
handleri (`handle_import_file`, `handle_import_appointment_file`) i callback meniji
(edit/select, employee_services callback), koji nemaju `update.message` — decorator
na njima bi tiho vratio, pa ostaju na inline proveri. Testovi ažurirani (autouse
fixture za decoratorov `load_config`), suite zelen: 1779 passed, 6 skipped,
pokrivenost 93.67%.



## 4. Vlasničke funkcije (pomoćne)

| Funkcija | Lokacija | Svrha |
|----------|----------|-------|
| `start_owner_wizard` + `cmd_setup` | guidance_owner.py | Čarobnjak podešavanja: usluge → zaposleni → radno vreme → lokacije |
| `_maybe_start_onboarding` | handlers.py:57 | Ako nema usluga, automatski pokreće wizard posle `/start` |
| `_activate_employee_invite` | handlers.py:72 | Aktivacija pozivnog linka `zaposleni_<kod>` (generiše `/dodaj_zaposlenog`) |
| `_auto_notify_interested` | services.py | Obaveštava zainteresovane klijente o novoj usluzi |
| `_notify_employees_cancelled` | cancel.py | Obaveštava zaposlene o otkazanim terminima |
| `_notify_clients_about_period` | schedule_override.py | Obaveštava klijente o neradnom periodu |
| `generate_daily_report` + `send_report_to_father` | report.py | Dnevni izveštaj + slanje father-u |
| `question_reply_handler`, `kb_caching_handler` | questions.py | Faza C: vlasnik odgovara na eskalirana pitanja klijenata |
| `edit_*` callback handleri | edit/ | Izmena termina (✏️ Izmeni u meniju Termini) |
| `handle_unmet_demand` | unmet_demand.py | Detekcija neostvarenog zahteva (posle `no` na zakazivanje) |

## 5. Radni deo — dizajn pregled

> Ovde prolazimo kroz svaku komandu/funkciju i odlučujemo:
> **Šta radi → Da li odgovara → Šta menjamo/nadograđujemo.**

### 5.1 Dizajn ciljevi (redosled)

- [x] **C1** — Ujednačiti mehanizam zaštite: sve na `@require_owner` decorator, ukloniti duplirane `_get_owner_id` helper-e (30 komandi u 11 fajlova) — urađeno 2026-08-08
- [ ] **C2** — Ujednačiti imena (srpski/engleski, imenica_glagol...)
- [ ] **C3** — Rešiti duplikat `/help` = `/pomoc`
- [ ] **C4** — `/raspored_zaposlenog` prebaciti sa regex na CommandHandler
- [ ] **C5** — Centralni rečnik komandi (umesto 53 add_handler u main.py)
- [ ] **C6** — Pregled menija: da li je svaka akcija dostupna i preko menija i preko komande?

### 5.2 Pregled po komandi (popunjavamo zajedno)

| Komanda | Trenutno ponašanje | Status | Odluka / napomena |
|---------|-------------------|--------|-------------------|
| | | | |
