# Moj Bot Sistem — Plan realizacije

> **Jedan fajl — sve odluke.** Arhitektura, uloge, sprintovi, testovi, rizici, komunikacija.

---

## Poglavlje 1: Arhitektura

### Vizija
Svaki mali privrednik ima svoj Telegram chatbot. Klijenti zakazuju termine, privrednik dobija .ics kalendarski fajl za svaki zakazan termin. Ti imaš potpunu kontrolu i uvid preko trostepenog sistema.

### Tri nivoa

```
TI
  └── GODFATHER BOT (globalna analitika + template management + feature propagation)
       ├── Father Bot 1 (do 20 child botova — lokalna analitika + backup)
       │    ├── Child Bot 1
       │    ├── Child Bot 2
       │    └── ...
       ├── Father Bot 2 (do 20 child botova)
       └── Father Bot N
```

| Nivo | Zadužen | Aktivan kad | Komunikacija sa višim nivoom |
|------|---------|-------------|
| **Child Bot** | Sam vodi raspored, zakazuje, šalje .ics, čuva podatke | Od prvog dana | Jednom dnevno: HTTP → Father (dnevni izveštaj) |
| **Father Bot** | Analitika, backup, token takeover | Kad imaš 2+ child bota | HTTP → Godfather (agregirani izveštaji) |
| **Godfather Bot** | Globalni dashboard, template management, feature propagation | Kad imaš 2+ Father-a | Samo tvoj bot — ne komunicira direktno sa child-ovima |

### Ključna arhitektonska pravila

1. **Child bot je potpuno samostalan** — Father ne heartbeat-uje, ne restartuje, ne diše mu za vratom
2. **Father ne heartbeat-uje child-ove** — isti princip
3. **Godfather ne heartbeat-uje Father-e**
4. **Godfather ne čuva backup child baza** — to radi Father
5. **Godfather ne komunicira direktno sa child botovima** — uvek preko Father-a
6. **Ti si jedini korisnik Godfather bota**

### Tehnologije

| Sloj | Izbor |
|------|-------|
| **Jezik** | Python (python-telegram-bot v21+, asyncio) |
| **Baza (produkcija)** | PostgreSQL 16 preko SQLAlchemy 2.0 (asyncpg driver) — Docker Compose u Sprint 4.x |
| **Baza (razvoj/test)** | SQLite preko aiosqlite — dok ne dođe PostgreSQL |
| **Kalendar** | icalendar biblioteka |
| **Višejezičnost** | JSON fajlovi (sr.json, en.json) |
| **Komunikacija bot → bot** | HTTP REST API na localhost |
| **Telegram API** | Polling (ne webhook) — za start; webhook za 100+ botova |
| **VPN** | Tailscale (besplatan, bez otvaranja portova) |
| **Token storage** | AES256 enkripcija u config.toml. Master ključ u `BOT_MASTER_KEY` env. Token u RAM samo. |
| **Logovanje** | Python logging + RotatingFileHandler, 7 dana rotacija. Trostepeno: child (sve) → Father (anomalije) → Godfather (dashboard) |
| **Hardver za start** | Kućni računar (RPi 4 / stari laptop, 4GB+ RAM) |

### Database arhitektura

```
PostgreSQL server (localhost:5432, baza: moj_bot_sistem)
│
├── schema: child_bot_1    ← Child Bot 1 (Owner, Service, Schedule, Appointment...)
├── schema: child_bot_2    ← Child Bot 2
├── ...
├── schema: child_bot_N    ← Child Bot N
├── schema: father         ← Father (BotRegistry, DailyReport, Analytics)
└── schema: godfather      ← Godfather (SystemReport, FeatureRequestLog)
```

```python
DATABASE_URL = "postgresql+asyncpg://bot:{DB_PASSWORD}@localhost:5432/moj_bot_sistem"
```

### Data model — Child Bot (šema po botu)

| Tabela | Opis |
|--------|------|
| **Owner** | Vlasnik: telegram_id, business_name, timezone, language |
| **Service** | Usluga: name, duration_min, price, booking_type (fixed/open) |
| **Schedule** | Radno vreme: day_of_week, start_time, end_time |
| **ScheduleOverride** | Izuzetak: date, type (closed/working/shortened), start/end time |
| **Appointment** | Termin: service, client, start/end time, status, cancellation_code |
| **Employee** | Zaposleni: name, telegram_id, schedule |
| **ClientHistory** | Automatski izračunata istorija: broj poseta, ukupno potrošeno |
| **UnmetDemand** | Neponuđeni zahtev: client_message, detected_service |
| **FeatureRequest** | Samodetektovano ograničenje: request_type, description |
| **Blacklist** | Blokirani klijenti: client, reason, blocked_at |

### Data model — Father Bot (šema: father)

| Tabela | Opis |
|--------|------|
| **BotRegistry** | Registar child botova: token, status, last_report_at |
| **DailyReport** | Dnevni izveštaj child bota: appointments, clients, insights |
| **AnalyticsAggregate** | Agregirana analitika: po periodu (daily/weekly/monthly) |
| **ExtensionLog** | Istorija proširenja usluga |
| **MonthlyReport** | Mesečni izveštaj za vlasnike |
| **BotDeployment** | Istorija deploy-a |

### Data model — Godfather (šema: godfather)

| Tabela | Opis |
|--------|------|
| **SystemReport** | Sistemski izveštaj: total_bots, appointments, revenue, trends |
| **FeatureRequestLog** | Zahtevi za proširenje iz svih Father-a |

### Komunikacija između nivoa

```
Child Bot ──HTTP (localhost:8001)──→ Father Bot ──HTTP (localhost:8002)──→ Godfather
     │                                      │
     │ (Telegram API polling — jedina       │ (samo kad ima izveštaj)
     │  konekcija koja izlazi napolje)       │
     ▼                                      ▼
  Telegram users                      Ti (dashboard)
```

### Cross-platform .ics
- **Android:** .ics → Google Calendar — radi glatko
- **iOS:** .ics se često ne otvara direktno. **Rešenje:** .ics + tekstualni rezime + Google Calendar link fallback

---

## Poglavlje 2: Uloge i RACI

### Definicije uloga

| # | Uloga | Ko | Opis |
|---|-------|----|------|
| R1 | **Product Owner** | Ti | Vlasnik proizvoda. Donosi odluke šta se gradi, prioritizira, potvrđuje feature. Ima pravo veta. |
| R2 | **Arhitekta** | Ja | Dizajn sistema, tehnologije, struktura, garantuje da implementacija prati arhitekturu. |
| R3 | **Developer** | Ja | Kod, unit/integration testovi, dokumentacija. |
| R4 | **QA (automatski)** | Ja | pytest testovi, regression, coverage. |
| R5 | **QA (ručni)** | Ti | Testiranje na realnom Telegramu i realnom telefonu. Potvrđuje feature. |
| R6 | **DevOps** | Ja | Docker, PostgreSQL, systemd, Tailscale, backup. |
| R7 | **Tech Writer** | Ja | Dokumentacija, uputstva, onboarding guide. |
| R8 | **Security Reviewer** | Ja | Enkripcija tokena, input validacija, OWASP top 10. |
| R9 | **Data Designer** | Ja | Šema baze, indeksi, constraint-i, migracije (Alembic), optimizacija upita. |
| R10 | **Code Reviewer** | Ja | Pregled koda pre deploy-a. Odbija nespreman kod. |

### RACI matrica

R=Responsible, A=Accountable, C=Consulted, I=Informed

| Aktivnost | Ti (PO) | Ja (Arh) | Ja (Dev) | Ja (Data) | Ja (CR) | Ja (QA auto) | Ti (QA ručni) |
|-----------|---------|----------|----------|-----------|---------|-------------|---------------|
| Definisanje zahteva | **A** | C | I | I | I | I | C |
| Dizajn arhitekture | C | **A/R** | C | C | I | I | I |
| Dizajn baze | C | I | I | **A/R** | I | I | I |
| Migracije (Alembic) | I | I | I | **A/R** | I | I | I |
| Pisanje koda | I | C | **A/R** | I | I | I | I |
| Unit testovi (pišem ih) | **A** | I | **R** | I | C | C | I |
| Integracioni testovi (pišem ih) | **A** | C | **R** | C | C | C | I |
| Ručno testiranje (ti testiraš) | **A** | I | I | I | I | I | **R** |
| Prijava baga | C | I | I | I | I | I | **A/R** |
| Popravka baga | I | C | **A/R** | I | C | C | I |
| Potvrda da bag više ne postoji | **A** | I | I | I | I | I | **R** |
| Potvrda sprinta / feature-a | **A** | C | R | C | C | R | R |
| Code review | I | I | C | I | **A/R** | I | I |
| Infrastruktura (Docker, systemd) | I | C | **A/R** | I | I | I | I |
| Security review | I | **A/R** | C | I | C | I | I |
| Dokumentacija | I | C | **A/R** | I | I | I | I |
| Odluka "idemo u produkciju" | **A** | C | C | C | C | C | C |
| Deploy | I | C | **A/R** | I | I | I | I |

---

## Poglavlje 3: Faze i sprintovi

Svaki sprint = **1 nedelja**. Izuzeci samo uz tvoje odobrenje.

### Pregled

| Faza | Naziv | Sprintovi | Trajanje | Zavisnost |
|------|-------|-----------|----------|-----------|
| 0 | Infrastruktura | 0.1 | 1 nedelja | — |
| 1 | Child Bot — MVP | 1.1, 1.2, 1.3 | 3 nedelje | Faza 0 |
| 2 | Child Bot — Inteligencija | 2.1, 2.2 | 2 nedelje | Faza 1 |
| 3 | Father Bot | 3.1, 3.2 | 2 nedelje | Faza 2 |
| 4 | Template + Multi-user | 4.1, 4.2 | 2 nedelje | Faza 1 (može paralelno) |
| 5 | Godfather Bot | 5.1, 5.2 | 2 nedelje | Faza 3 |

**Prvi deploy (MVP):** Nakon sprinta 1.3.

### Ko piše testove

| Vrsta testa | Ko piše | Ko izvršava | Ko potvrđuje |
|-------------|---------|-------------|--------------|
| Unit test (pytest) | Ja (Developer) | Ja | Ti (PO) — kroz code review |
| Integration test (pytest) | Ja (Developer) | Ja | Ti (PO) — kroz code review |
| E2E test (mock Telegram) | Ja (Developer) | Ja | Ti (PO) — kroz code review |
| Ručno testiranje (realan Telegram) | — | Ti (QA ručni) | Ti (PO) |
| Testiranje skill-ova | Ja | Ja | Ti (PO) — kroz code review |

**Pravilo:** Ja pišem sve automatizovane testove. Ti ih ne moraš čitati — potvrđuješ kroz code review da su napisani i da prolaze. Tvoje ručno testiranje je na realnom Telegramu, ono što automatizacija ne može da pokrije.

### Sprint 0.1 — Infrastruktura (core)

Cilj: Python okruženje spremno, AES256 enkripcija radi, create_bot.sh kreira bota koji odgovara "Živ sam".

> **Napomena:** Docker, PostgreSQL, SQLAlchemy modeli odloženi za kasnije (Sprint 4.x / nakon Sprint 0.1). `docker-compose.yml` ostaje u repou ali se ne koristi dok ne dođe vreme.

| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Python venv + pyproject.toml + zavisnosti | Ja (Dev) | — (setup) | Ti (PO) |
| 3-4 | AES256 token enkripcija + config modul | Ja (Dev) | Ja (test_security.py) | Ti (PO) |
| 4-5 | Minimalan bot engine (polling + /start → "Živ sam") | Ja (Dev) | Ja (test_engine.py) | Ti (PO) |
| 5-6 | create_bot.sh skripta (kreira config, startuje bota) | Ja (Dev) | Ja (test_create_bot.py) | Ti (PO) |
| 6-7 | Tailscale + systemd template | Ja (DevOps) | — (manual check) | Ti — potvrdiš da radi |

**Exit kriterijum:** `create_bot.sh --template frizer --owner-id <id>` → bot odgovara "Živ sam".

### Sprint 1.1 — Bot engine + modeli

| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Bot engine: polling loop, graceful shutdown, auto-restart | Ja (Dev) | Ja (test_engine.py) | Ti (PO) |
| 2-3 | Owner prepoznavanje po Telegram ID + meni po scope-u | Ja (Dev) | Ja (test_auth.py) | Ti (PO) |
| 3-4 | Učitavanje usluga + radnog vremena iz config-a | Ja (Dev, + subagent za review prethodnog taska) | Ja (test_config.py) | Ti (PO) |
| 4-5 | Scheduler modul: izračunavanje slobodnih termina | Ja (Dev, + subagent za review) | Ja (test_scheduler.py) | Ti (PO) |
| 5-6 | ScheduleOverride: praznici i izuzeci | Ja (Dev, + subagent za review) | Ja (test_scheduler.py) | Ti (PO) |
| 6-7 | Ručni test: meni, komande, prepoznavanje | Ti (QA) | — | Ti — potvrđuješ |

### Sprint 1.2 — Booking flow + .ics

| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Prikaz usluga + biranje (inline dugmad) | Ja (Dev) | Ja (test_booking.py) | Ti (PO) |
| 2-3 | Prikaz slobodnih termina (datum → vreme) | Ja (Dev, + subagent za review) | Ja (test_booking.py) | Ti (PO) |
| 3-4 | Potvrda termina + cancellation_code | Ja (Dev, + subagent za review) | Ja (test_booking.py) | Ti (PO) |
| 4-5 | .ics generisanje (icalendar) | Ja (Dev, + subagent za review) | Ja (test_ics.py) | Ti (PO) |
| 5-6 | Slanje .ics klijentu + vlasniku | Ja (Dev, + subagent za review) | Ja (test_ics.py) | Ti (PO) |
| 6-7 | Ručni test: zakazivanje, .ics na telefonu | Ti (QA) | — | Ti — potvrđuješ |

### Sprint 1.3 — Cancel + Blacklist + Polish

| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | /otkazi preko koda | Ja (Dev) | Ja (test_cancel.py) | Ti (PO) |
| 2-3 | /otkazi preko Telegram ID (pregled termina) | Ja (Dev, + subagent za review) | Ja (test_cancel.py) | Ti (PO) |
| 3-4 | Provera cancel_deadline_min | Ja (Dev, + subagent za review) | Ja (test_cancel.py) | Ti (PO) |
| 4-5 | Blacklist: /blokiraj, /odblokiraj, /lista_blokiranih | Ja (Dev, + subagent za review) | Ja (test_blacklist.py) | Ti (PO) |
| 5-6 | iOS/Android cross-platform .ics final | Ja (Dev) | — (manual test na telefonu) | Ti (PO) |
| 6-7 | Ručni test: ceo flow od A do Š | Ti (QA) | — | Ti — potvrđuješ |
| 7 | **ODLUKA: idemo u produkciju?** | — | — | **Ti odlučuješ** |

**MVP exit kriterijum:** Bot koji: (1) prikazuje usluge, (2) zakazuje termine, (3) šalje .ics (iOS+Android), (4) dozvoljava /otkazi, (5) ima blacklist.

### Sprint 2.1 — UnmetDemand + FeatureRequest + Reminders
| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | UnmetDemand: logovanje poruka van ponude | Ja (Dev) | Ja (test_unmet_demand.py) | Ti (PO) |
| 2-3 | FeatureRequest: samodetekcija ograničenja | Ja (Dev, + subagent za security review) | Ja (test_features.py) | Ti (PO) |
| 3-5 | Automatski podsetnici (24h + 2h) | Ja (Dev, + subagent za review) | Ja (test_reminders.py) | Ti (PO) |
| 5-6 | Komande: /dodaj_usluga, /obrisi_usluga | Ja (Dev, + subagent za review) | Ja (test_commands.py) | Ti (PO) |
| 6-7 | Ručni test | Ti (QA) | — | Ti — potvrđuješ |

### Sprint 2.2 — ClientHistory + Daily report + Backup
| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | ClientHistory: automatsko izračunavanje | Ja (Dev) | Ja (test_client_history.py) | Ti (PO) |
| 2-3 | Komande: /klijent, /moji_klijenti, /oznaci_dolazak | Ja (Dev, + subagent za review) | Ja (test_commands.py) | Ti (PO) |
| 3-4 | Praćenje no-show | Ja (Dev, + subagent za review) | Ja (test_client_history.py) | Ti (PO) |
| 4-5 | Dnevni izveštaj (child → tebi) | Ja (Dev, + subagent za security review) | Ja (test_reports.py) | Ti (PO) |
| 5-6 | Backup baze (za Father-a) | Ja (Dev, + subagent za database review) | Ja (test_backup.py) | Ti (PO) |
| 6-7 | Ručni test | Ti (QA) | — | Ti — potvrđuješ |

### Sprint 3.1 — Father engine + report reception
| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Father Bot engine (HTTP REST API, port 8001) | Ja (Dev) | Ja (test_father_engine.py) | Ti (PO) |
| 2-3 | BotRegistry: child botovi se registruju | Ja (Dev, + subagent za database review) | Ja (test_father_engine.py) | Ti (PO) |
| 3-4 | Prijem dnevnih izveštaja | Ja (Dev, + subagent za security review) | Ja (test_father_engine.py) | Ti (PO) |
| 4-5 | Agregirana analitika | Ja (Dev, + subagent za review) | Ja (test_analytics.py) | Ti (PO) |
| 5-6 | Notifikacija ako child "ćuti" 24h | Ja (Dev, + subagent za review) | Ja (test_father_engine.py) | Ti (PO) |
| 6-7 | Ručni test | Ti (QA) | — | Ti — potvrđuješ |

### Sprint 3.2 — Dashboard + Backup + Takeover
| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Dashboard: pregled svih child botova | Ja (Dev) | Ja (test_dashboard.py) | Ti (PO) |
| 2-3 | Backup child baza | Ja (Dev, + subagent za database review) | Ja (test_backup.py) | Ti (PO) |
| 3-5 | Token takeover | Ja (Dev, + subagent za security review) | Ja (test_security.py) | Ti (PO) |
| 5-6 | Mesečni izveštaj za vlasnike | Ja (Dev, + subagent za review) | Ja (test_reports.py) | Ti (PO) |
| 6-7 | Ručni test | Ti (QA) | — | Ti — potvrđuješ |

### Sprint 4.1 — Template sistem + Employee
| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Template fajlovi (9 delatnosti) | Ja (Dev) | Ja (test_templates.py) | Ti (PO) |
| 2-3 | Employee model + EmployeeSchedule | Ja (Dev, + subagent za database review) | Ja (test_models.py) | Ti (PO) |
| 3-4 | Komande za zaposlene | Ja (Dev, + subagent za review) | Ja (test_commands.py) | Ti (PO) |
| 4-5 | Klijent bira zaposlenog | Ja (Dev, + subagent za review) | Ja (test_booking.py) | Ti (PO) |
| 5-6 | Template se koristi pri kreiranju | Ja (Dev, + subagent za review) | Ja (test_templates.py) | Ti (PO) |
| 6-7 | Ručni test | Ti (QA) | — | Ti — potvrđuješ |

### Sprint 4.2 — Lokacije + Horizon + Onboarding
| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Više lokacija | Ja (Dev) | Ja (test_locations.py) | Ti (PO) |
| 2-3 | Booking horizon | Ja (Dev, + subagent za review) | Ja (test_scheduler.py) | Ti (PO) |
| 3-4 | Onboarding flow | Ja (Dev, + subagent za security review) | Ja (test_onboarding.py) | Ti (PO) |
| 4-5 | ~~Online plaćanje (placeholder)~~ | ~~Skipped~~ | ~~—~~ | ~~PO odobrio preskakanje~~ |
| 5-6 | Izmena termina (opciono) | Ja (Dev, + subagent za review) | Ja (test_booking.py) | Ti (PO) |
| 6-7 | Ručni test | Ti (QA) | — | Ti — potvrđuješ |

### Sprint 5.1 — Godfather engine + global dashboard
| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Godfather Bot engine (HTTP REST API, port 8002) | Ja (Dev) | Ja (test_godfather_engine.py) | Ti (PO) |
| 2-3 | Registracija Father-a | Ja (Dev, + subagent za security review) | Ja (test_godfather_engine.py) | Ti (PO) |
| 3-4 | Globalni dashboard | Ja (Dev, + subagent za review) | Ja (test_dashboard.py) | Ti (PO) |
| 4-5 | Godfather modeli | Ja (Dev, + subagent za database review) | Ja (test_models.py) | Ti (PO) |
| 5-6 | Cross-Father analitika | Ja (Dev, + subagent za review) | Ja (test_analytics.py) | Ti (PO) |
| 6-7 | Ručni test | Ti (QA) | — | Ti — potvrđuješ |

> **Deployment backlog:** Godfather i child bot rade lokalno kao procesi (`python src/bot/godfather.py`). Kasnije opcija: oba bota + baza u jedan docker-compose, ili systemd servisi za produkciju.

### Sprint 5.2 — Feature propagation + System reports
| Dan | Aktivnost | Radi | Testove piše | Odobrava |
|-----|-----------|------|-------------|----------|
| 1-2 | Template management + propagacija | Ja (Dev) | Ja (test_templates.py) | Ti (PO) |
| 2-3 | Feature propagation | Ja (Dev, + subagent za review) | Ja (test_features.py) | Ti (PO) |
| 3-4 | Father orkestracija | Ja (Dev, + subagent za review) | Ja (test_father_engine.py) | Ti (PO) |
| 4-5 | Sistemski izveštaji | Ja (Dev, + subagent za review) | Ja (test_reports.py) | Ti (PO) |
| 5-6 | Security review + poliranje | Ja (Dev, + subagent za security review) | — (code review) | Ti (PO) |
| 6-7 | Ručni test + konačna potvrda | Ti (QA) | — | **Ti — konačna potvrda** |

---

## Poglavlje 4: Automatizovani testovi

### Struktura

```
tests/
├── unit/                       # Pojedinačne funkcije
│   ├── test_scheduler.py       # Slobodni termini, override, konflikti
│   ├── test_config.py          # Učitavanje config-a, validacija
│   ├── test_security.py        # AES256 enkripcija/dekripcija
│   └── test_ics.py             # Generisanje .ics fajla
├── integration/                # Interakcija modula + baza
│   ├── test_booking.py         # Ceo booking flow
│   ├── test_cancel.py          # Otkazivanje + cancel_deadline
│   ├── test_blacklist.py       # Blokada + provera pri zakazivanju
│   ├── test_reminders.py       # Podsetnici 24h + 2h
│   ├── test_unmet_demand.py    # Logovanje neponuđenih usluga
│   └── test_client_history.py  # Automatsko izračunavanje
├── e2e/                        # End-to-end (mock Telegram API)
│   └── test_full_flow.py       # Kompletan korisnički put
└── conftest.py                 # Zajednička podešavanja
```

### Komande

| Komanda | Kad se koristi |
|---------|---------------|
| `pytest tests/unit/test_scheduler.py` | Tokom razvoja scheduler-a |
| `pytest tests/unit/` | Pre nego što obeležim feature kao gotov |
| `pytest tests/` | Pre svakog commit-a, pre svakog deploy-a |
| `pytest --cov=src tests/` | Pred deploy (cilj: >80% pokrivenosti) |
| `pytest -x tests/` | Staje na prvom padu (brza provera) |
| `pytest -k "test_booking" tests/` | Ciljano testiranje |

### Pravila

1. **Novi feature = novi test.** Bez testa → feature nije gotov.
2. **Pre "gotovo" → `pytest tests/` prolazi 100%.**
3. **Bag koji ti prijaviš = novi test.** Prvo test koji reprodukuje bag, tek onda popravka.
4. **Pre deploy-a → cela suita.** Ako i jedan test padne, deploy se odlaže.
5. **Pojedinačno i grupno.** Tokom razvoja samo relevantni testovi. Pre commit-a svi.
6. **Ti testiraš samo ručno.** Tvoje vreme je preskupo za automatizaciju.

---

## Poglavlje 5: Definicija "DONE"

### Task "done"

- [ ] Kod napisan i commit-ovan na feature branch
- [ ] Unit test napisan i prolazi
- [ ] Integration test napisan i prolazi
- [ ] `pytest tests/` prolazi (ništa ne sme da padne)
- [ ] Code review prošao (koristi `code-review` skill — Standards + Spec)
- [ ] Security review prošao
- [ ] Dokumentacija napisana (ako feature menja ponašanje)

### Sprint "done"

- [ ] Svi taskovi su "done"
- [ ] `pytest tests/` prolazi
- [ ] Ti si odradio manual QA na realnom Telegramu
- [ ] **Ti si potvrdio "sprint je gotov, idemo dalje"**

Bez tvoje potvrde → sprint nije gotov.

### Faza "done"
Svi sprintovi "done" + exit kriterijum faze ispunjen.

---

## Poglavlje 6: Git branching strategija

```
main                  # Stabilna, deploy-ovana verzija
  └── dev             # Integraciona grana — spremno za test
       ├── feat/booking-flow    # Feature branch (briše se posle merge-a)
       ├── fix/ics-timezone
       └── chore/test-setup
```

| Grana | Ko commit-uje | Merge u |
|-------|---------------|---------|
| `main` | Samo kroz merge iz `dev` | — |
| `dev` | Ja (direktno ili merge feature-a) | `main` |
| `feat/*` | Ja | `dev` |

**Workflow:**
1. krenem feature → `feat/booking-flow`
2. radim, commit-ujem
3. feature gotov → merge u `dev`
4. ti testiraš na `dev`-u
5. potvrdiš → merge u `main`

**Tagovi:** `v0.1.0` (MVP), `v0.2.0` (Faza 2), `v1.0.0` (Faza 3), ...

---

## Poglavlje 7: Backup + Disaster Recovery

| Šta | Koliko često | Gde | Ko |
|-----|-------------|-----|----|
| PostgreSQL dump | Dnevno u 03:00 | Lokalni disk + druga mašina (Tailscale) | DevOps |
| Config fajlovi | Posle svake izmene | Git (`dev`) | Dev |
| Logovi | 7 dana rotacija | Lokalno | — |
| Test baza | Ne backup-ujemo | Ponovo iz Alembic migracija | — |

### Disaster Recovery

**SD kartica crkla (< 1h oporavak):**
1. Novi RPi (ili laptop)
2. `docker compose up -d postgres`
3. Poslednji pg_dump → psql restore
4. `git clone` + `pip install -e .`
5. `systemctl start child-bot@...`

**Token procuri:**
1. Novi token kod @BotFather
2. Ažuriran config (enkriptovan)
3. Restart bota

---

## Poglavlje 8: Monitoring

| Nivo | Šta prati | Kako |
|------|-----------|------|
| **Systemd** | Da li proces radi | `Restart=always`, auto-restart na crash |
| **Health check** | Da li bot odgovara | `/health` endpoint na localhost:808X |
| **Daily report** | Da li bot obrađuje podatke | Ako nema report-a 24h → Father javlja |
| **Father Bot** | Anomalije | 0 termina 3 dana → Father javlja |

| Simptom | Akcija |
|---------|--------|
| Bot ne odgovara 5 min | Wait (polling timeout 1s) |
| Bot ne odgovara 15 min | Proveri systemd |
| 3 restarta u 5 min | Systemd staje → Father javlja |
| Baza ne odgovara | `docker restart postgres` |

### Logovi (7 dana rotacija)
```
logs/
├── child_bot_frizer.log       # Sve
├── child_bot_frizer_error.log # Samo errori
└── child_bot_frizer_access.log # Ko je pisao i šta tražio
```

---

## Poglavlje 9: Risk register

| # | Rizik | Ver. | Uticaj | Prevencija | Reakcija |
|---|-------|------|--------|------------|----------|
| R01 | Telegram API promeni polling | Mala | Katastrofalan | Prati @BotNews, webhook spreman | Prelazak na webhook |
| R02 | Server crkne (RPi/SD kartica) | Srednja | Visok | Dnevni backup na drugu mašinu | DR procedura < 1h |
| R03 | Baza se ošteti | Mala | Visok | Daily pg_dump + test restore | Restore dump-a (max 24h gubitka) |
| R04 | Token procuri | Mala | Katastrofalan | AES256, master key u env, ne u git | Novi token + restart |
| R05 | Bot ne pošalje podsetnik | Srednja | Nizak | Logging, retry mehanizam | Retry posle 5 min |
| R06 | Klijent no-show | Visoka | Nizak | Automatsko označavanje, blacklist | Vlasnik odlučuje |
| R07 | Vlasnik izgubi Telegram | Mala | Srednji | Ti imaš admin prava | Prebacivanje na novog bota |
| R08 | Struja nestane 6+h | Srednja | Visok | UPS | Auto-restart, Father proverava |
| R09 | PostgreSQL container crkne | Mala | Visok | `restart: always` | Docker restartuje automatski |
| R10 | Nema mesta na disku | Srednja | Srednji | Log rotacija, monitoring diska | Obriši stare logove/backup-ove |

---

## Poglavlje 10: Skill roadmap

| Skill | Piše se u sprintu | Razlog |
|-------|-------------------|--------|
| `code-review` | **Pre Sprint 0.1** | Dvosna provera (Standards + Spec), koristi se od prvog PR-a |
| `test-bot` | Sprint 0.1 | Checklista za tvoje testiranje infrastrukture |
| `deploy-bot` | Sprint 0.1 | Prvi deploy |
| `backup-restore` | Sprint 0.1 | PostgreSQL od starta, backup mora odmah |
| `add-feature` | Sprint 1.1 | Prvi feature (booking flow) |
| `create-bot` | Sprint 4.2 | Onboarding |
| `father-report` | Sprint 3.1 | Prvi Father izveštaj |

---

## Poglavlje 11: Subagenti i paralelni rad

### Zašto subagenti

Subagenti (OpenCode `task` tool, `subagent_type: "general"`) omogućavaju paralelan rad bez blokiranja. Dok ja implementiram jedan task, subagent može da review-a prethodni, piše testove za nezavisan modul, ili proverava security.

### Kada se koriste (oznaka u sprint tabelama)

| Oznaka u "Radi" | Značenje |
|-----------------|----------|
| `Ja` | Radim sam, sekvencijalno (TDD test→kod→test prolazi) |
| `Ja (+ subagent)` | Ja implementiram, subagent paralelno radi pregled/testove za drugi task |

### Principi

1. **Subagent ne donosi odluke** — samo izvršava instrukcije (review, test, provera)
2. **Subagent ne dobija ceo chat** — samo fajl + spec + instrukciju
3. **Rezultat subagenta uvek proverim** pre nego što ga prihvatim
4. **Ako subagent pogreši** — popravljam sam
5. **Subagenti se ne koriste za infrastrukturne taskove** (Sprint 0.1) — sve je sekvencijalno
6. **Subagenti ne pisu testove za isti modul koji ja pisem u tom trenutku** — to krsi TDD
7. **Ništa ne prepustam subagentu bez tvog znanja** — ako nisam siguran, pitam

### Mapiranje po sprintovima

| Sprint | Subagenti | Zašto |
|--------|-----------|-------|
| 0.1 | Ne | Infrastruktura — sekvencijalno (Docker→Python→Modeli→Encryption) |
| 1.1 | Da | Code review prethodnog taska dok radim sledeći |
| 1.2 | Da | Testiranje scheduler modula dok radim booking flow |
| 1.3 | Da | Review cancel flow dok radim blacklist |
| 2.1-2.2 | Da | Security review + testovi paralelno sa implementacijom |
| 3.1+ | Da | Više modula — Father i Godfather zahtevaju pregled |

---

## Poglavlje 12: Custom skillovi (OpenCode)

Lokacija: `moj_bot_sistem/.opencode/skills/{name}/SKILL.md`

### Filozofija

Svaki custom skill kombinuje:
- **Superpowers workflow** (writing-skills metodologija, SDO frontmatter)
- **Matt Pocock tehnike** (tamo gde su korisne — dvosna provera, domain modeling)
- **Projektna specifičnost** (Telegram bot arhitektura, PostgreSQL, .ics)

### Prioritet

Project skills > Personal skills > Superpowers plugin skills

### Lista

| Skill | Od koga | Šta radi |
|-------|---------|----------|
| `code-review` | Superpowers + Matt Pocock | Dvosna provera (Standards + Spec). Pre svakog merge-a u dev/main |
| `test-bot` | Superpowers | Kako testirati Telegram bot (pytest, integracioni, mock Telegram API) |
| `deploy-bot` | Superpowers | systemd + Tailscale + Docker deploy flow |
| `backup-restore` | Superpowers | pg_dump + restore + disaster recovery |
| `add-feature` | Matt Pocock | Feature flow: brainstorm → plan → implement → review → merge |
| `create-bot` | Matt Pocock | create_bot.sh flow za onboarding |
| `father-report` | Superpowers | Father Bot analitika i izveštaji |

### Integracija: ECC pravila i agenti

Adaptirani fajlovi iz ECC (affaan-m/ECC) za potrebe projekta:

| Tip | Izvor | Lokacija u projektu |
|-----|-------|-------------------|
| Common rules | `rules/common/` | `.opencode/rules/ecc/` (5 fajlova) |
| Python rules | `rules/python/` | `.opencode/rules/ecc-python/` (2 fajla) |
| Agent definitions | `agents/` | `.opencode/agents/` (2 fajla) |

**Ne koristimo:** ECC skills (imamo Superpowers), ECC hooks (nije potrebno), ECC commands (radimo kroz skill-ove).

---

### Kanali
- **OpenCode (ovde)** — primarna komunikacija
- **Telegram** — ako hitno (ali ne očekujem instant odgovor)

### Kako komuniciramo

```
TI:
  "Treba mi X"          → novi zahtev
  "Kad uradim Y, desi se Z"  → prijava baga
  "Status"              → gledam todo
  "Pitanje"             → pitaj

JA:
  → Potvrdim da sam razumeo
  → Ako treba plan: napišem, pitam da odobriš
  → Ako je manja stvar: napravim, testiram, pitam da potvrdiš
  → Ako bag: test → popravka → test prolazi → pitam da potvrdiš
```

### Backlog (otkriveno tokom razvoja, van plana)

| Stavka | Opis | Prioritet |
|--------|------|-----------|
| Vlasnički meni | Povezati postojeće komande na dugmiće u OWNER_KEYBOARD — nedostaju handleri za 📅 Termini, 🛠 Usluge, 📊 Izveštaji, ⚙️ Podešavanja | Srednji |
| Upravljanje satnicama | Vlasnik dodaje radno vreme kroz meni (ne samo config fajl) | Srednji |
| Zaposleni + satnice | Kreiranje naloga za zaposlene, podela satnica, prihvatanje | Srednji |
| Prikaz termina za vlasnika | 📅 Termini dugme — lista svih termina | Nizak |
| PTB handler shadowing (grupna dispeča) | `handle_schedule_time_input` (grupa 0, `src/bot/child/main.py`) hvata SVE text poruke i gasi handle-re registrovane posle njega u istoj grupi: `guidance_text_handler`, `fallback_handler`, `edit_reason_text`. Posledica: klijenti ne dobijaju AI odgovor/fallback na slobodan tekst, vlasnik ne dobija guidance. `edit_reason_text` je POPRAVLJEN (grupa -2 + ApplicationHandlerStop, 2026-08-15); preostali handleri i dalje pogođeni. Situacije: (1) klijent pošalje poruku koja nije komanda ni meni dugme → proguta je schedule_time_input, fallback se ne poziva; (2) vlasnik piše slobodan tekst dok je guidance aktivan → guidance se ne poziva; (3) bilo koji budući text handler registrovan posle reda 104 u grupi 0 biće tiho ignorisan. Fix: isti pattern kao wizard/edit_reason — svaki stateful text handler u svoju grupu (niži broj) + `ApplicationHandlerStop`. | Visok |

### Pravila

1. **Pitanje nije smetnja.** Nisi siguran — pitaj. Ja nisam siguran — pitam te.
2. **"Ne razumem" je validan odgovor.** Ne nastavljam dok ne razjasnimo.
3. **Sve pišemo ovde.** Ako nije napisano, nije se desilo.
4. **Blokere javljam odmah.** Ne čekam kraj sprinta.
