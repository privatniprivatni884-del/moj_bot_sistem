# Godfather Dashboard — Design Spec

> Datum: 2026-07-27
> Status: Design — čeka odobrenje pre implementacije

---

## 1. Arhitektura

```
┌──────────────────────────────────────┐
│         Godfather Server (8002)       │
│                                       │
│  aiohttp ──┬── REST API (/api/*)      │
│            ├── Web UI (/dashboard,    │
│            │    /fathers, /login...)  │
│            │    (Jinja2 + Chart.js)   │
│            │                          │
│  Telegram Bot (isti process)          │
│  │  Application.run_polling()         │
│  │  Deli db_cfg sa aiohttp            │
│  │  Bez HTTP poziva — direktan DB     │
│                                       │
│  PostgreSQL (godfather schema)        │
└──────────────────────────────────────┘
```

### Principi
- Telegram bot i aiohttp dele isti `web.Application` (`app["db_cfg"]`, `app["db_engine"]`)
- Telegram bot handlers importuju Python funkcije direktno — nema HTTP round-trip-a
- Web UI koristi Jinja2 template + Chart.js za grafove
- Nema build koraka, nema CORS, nema dodatnih procesa
- Ako token nije konfigurisan → Telegram bot se ne startuje (graceful skip)

---

## 2. Konfiguracija

Novo u `config/config.toml`:

```toml
[godfather]
token_encrypted = ""
owner_telegram_id = 5718409587
```

- `token_encrypted`: prazno = Telegram bot se ne pokreće
- `owner_telegram_id`: samo ovaj ID sme da koristi Telegram komande
- API key (BOT_MASTER_KEY) se i dalje čita iz env var-a

---

## 3. Autentifikacija

### API (postojeće) — `@require_auth`
- `X-API-Key` header
- HMAC comparison sa `BOT_MASTER_KEY`

### Web UI — `@require_web_session`
- `GET /login` → forma (polje za `BOT_MASTER_KEY`)
- `POST /login` → proverava ključ, setuje signed cookie (30 dana od kreiranja)
- `GET /logout` → briše cookie, redirect na `/login`
- Custom signed HMAC cookie (bez `aiohttp_session` biblioteke)
- Ako cookie nedostaje ili nevalidan → redirect na `/login`

### Telegram bot — `require_owner`
- Proverava `update.effective_user.id == owner_id` iz config-a
- Ako nije owner → ignorisanje (ili "/start" za help)

---

## 4. Web UI — Rute

| Ruta | Metod | Auth | Opis |
|------|-------|------|------|
| `/login` | GET | - | Login forma |
| `/login` | POST | - | Proverava ključ, setuje cookie |
| `/logout` | GET | Web session | Briše cookie |
| `/dashboard` | GET | Web session | Glavna dashboard stranica |
| `/fathers` | GET | Web session | Tabela svih father-ova |
| `/father/{father_id}` | GET | Web session | Detalji father-a + poslednji report |
| `/templates` | GET | Web session | Spisak template-ova sa "Propagiraj" dugmetom |
| `/features` | GET | Web session | Feature request-ovi sa "Implementiraj" dugmetom |
| `/api/system-report` | POST | API key | Postoji (nepromenjeno) |
| sve `/api/*` rute | * | API key | Postoje (nepromenjeno) |

### Flow
```
Browser → /dashboard ──(nema cookie)──→ redirect /login
        → /login → unese BOT_MASTER_KEY → POST /login → cookie → redirect /dashboard
        → /dashboard → prikazuje podatke
```

### Fajlovi

```
src/godfather/routes/web_ui.py          → rute za /dashboard, /login, /fathers, /templates, /features
src/godfather/auth.py                   ── modifikovati: dodati @require_web_session
src/godfather/services.py               ── modifikovati: dodati funkcije za web (ako fale)

src/godfather/templates/
├── base.html                           → layout (CSS inline u <style>, Chart.js sa CDN, nema build koraka)
├── login.html                          → login forma
├── dashboard.html                      → glavna stranica
├── fathers.html                        → tabela father-ova
├── father_detail.html                  → detalji father-a
├── templates.html                      → template kartice
└── features.html                       → feature request tabela
```

### Web UI — Sekcije

#### Dashboard page (`/dashboard`)

Header kartice (veliki brojevi):
- Total Fathers / Active / Silent
- Total Child Bots
- Total Appointments
- Total Revenue
- Pending Feature Requests

Grafovi (Chart.js):
- **Line chart:** Termini po danima (iz `SystemReport.report_date`)
- **Bar chart:** Prihod po Father-u
- **Doughnut chart:** Feature request status (pending vs implemented)
- **Horizontal bar:** Silent father-ovi (koliko od ukupnih)

Tabele:
- **Recent reports** — poslednjih 10 system report-ova
- **Silent alert** — crvena kartica ako ima father-a bez report-a 24h

#### Fathers page (`/fathers`)

Tabela sa kolonama: father_id, name, status, is_active, child_bot_count, last_report_at
- Klik na red → `/father/{id}` detalji
- Dugme "Toggle status" (active/inactive/suspended) uz potvrdu

#### Father detail page (`/father/{father_id}`)

- Osnovni podaci (father_id, name, status, registered_at)
- Poslednji report (datum, bots, appointments, revenue, trends)
- Feature request-ovi sa ovog father-a
- Dugme "Toggle status"

#### Templates page (`/templates`)

- Kartice sa template-ovima (name, services_count, schedule_days)
- Klik → detalji template-a (full TOML prikaz)
- Dugme "Propagiraj" uz potvrdu

#### Features page (`/features`)

- Tabela: id, father_id, child_id, request_type, description, created_at
- Filter: implemented / not implemented / all
- Dugme "Označi implementirano" (AJAX poziv na API)
- Bulk: "Označi sve kao implementirano"

---

## 5. Telegram Bot

### Struktura

```
src/godfather/telegram/
├── __init__.py           → register_handlers(app, application)
├── handlers.py           → command handleri
├── formatters.py         → lepo formatiranje poruka
├── alerts.py             → auto-alert funkcije
└── auth.py               → owner_id provera
```

### Setup

```python
# U _start_background_tasks(app)
if app.get("_telegram_token"):
    task = asyncio.create_task(_telegram_bot_task(app))
    tasks.append(task)
```

```python
async def _telegram_bot_task(app):
    application = Application.builder().token(token).build()
    application.bot_data["db_cfg"] = app["db_cfg"]
    application.bot_data["owner_id"] = app["_owner_id"]
    register_handlers(application)
    await application.initialize()
    await application.start()
    await application.updater.start_polling()
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        await application.updater.stop()
        await application.stop()
        await application.shutdown()
```

### Komande

| Handler | Komanda | Auth | Pagination | Opis |
|---------|---------|------|------------|------|
| `cmd_start` | `/start` | - | - | Dobrodošlica + spisak komandi |
| `cmd_dashboard` | `/dashboard` | Owner | - | Globalna statistika (fathers, botovi, termini, prihod, feature requests, silent) |
| `cmd_fathers` | `/fathers` | Owner | ✅ (dugme "Sledeća strana") | Spisak sa statusom i brojem botova |
| `cmd_father` | `/father <id>` | Owner | - | Detalji father-a + poslednji report |
| `cmd_reports` | `/reports [dana]` | Owner | ✅ | Poslednjih 10 report-ova, opcioni filter po danima |
| `cmd_analytics` | `/analytics [dana]` | Owner | - | Cross-father suma (7/14/30/90 dana) |
| `cmd_features` | `/features` | Owner | ✅ | Neimplementirani zahtevi |
| `cmd_templates` | `/templates` | Owner | - | Spisak template-ova |
| `cmd_template` | `/template <ime>` | Owner | - | Detalji template-a |
| `cmd_toggle_father` | `/toggle_father <id>` | Owner | - | Menja status (active/inactive), traži potvrdu pre izvršenja |
| `cmd_propagiraj` | `/propagiraj <template>` | Owner | - | Propagira template, traži potvrdu pre izvršenja |
| `cmd_alert` | `/alert` | Owner | - | Lista silent father-a |

### Poruke — Primeri formata

```
📊 *GODFATHER DASHBOARD*

👨‍👦‍👦 Father-ova: *5* (3 aktivna, 2 silent ⚠)
🤖 Child botova: *47*
📅 Termina (ukupno): *1,234*
💰 Prihod (ukupno): *2,847,500 RSD*
🆕 Feature request-a: *8 pending*

🕐 Poslednji report: pre 2h (Father-1)
```

```
👨‍👦‍👦 *FATHER-OVI (strana 1/2)*

Father-1  ✅ active    12 botova  🕐 pre 2h
Father-2  ✅ active     8 botova  🕐 pre 5h
Father-3  ⚠️ silent     0 botova  🕐 pre 26h ⚠️
Father-4  ✅ active    15 botova  🕐 pre 1h
Father-5  ❌ inactive   0 botova  -

Strana 1/2 → /fathers 2
```

### Potvrda pre akcije (ConversationHandler)

```
Korisnik: /toggle_father Father-3
Bot: ⚠️ Želiš da menjaš status Father-3 u "inactive"? (da/ne)
Korisnik: da
Bot: ✅ Status Father-3 promenjen u "inactive"
```

---

## 6. Auto-alerts

Postojeći `_check_silent_fathers` loop (vidi da li father nije poslao report 24h) se proširuje:

```python
async def _check_silent_fathers(app):
    while True:
        await asyncio.sleep(3600)
        db_cfg = app.get("db_cfg")
        if not db_cfg:
            continue
        
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
            result = await session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.is_active.is_(True),
                    FatherRegistry.last_report_at < cutoff,
                )
            )
            silent = result.scalars().all()
        
        if silent and app.get("_telegram_bot"):
            msg = "⚠️ *SILENT FATHER-OVI* ⚠️\n\n"
            for f in silent:
                msg += f"• {f.father_id} — bez report-a >24h\n"
            await app["_telegram_bot"].send_message(
                chat_id=owner_id, text=msg
            )
```

Novi alert: **Feature request obaveštenje** — kad stigne novi feature request, pošalje Telegram poruku sa detaljima.

---

## 7. Izmene postojećih fajlova

### `src/bot/godfather.py`
- Dodati import za `register_handlers` iz telegram modula
- Dodati učitavanje `[godfather]` sekcije iz config-a (token, owner_id)
- Dodati `_telegram_bot_task` asyncio funkciju
- Dodati u `_start_background_tasks`: ako ima token, pokreni telegram task
- Proslediti `app["_telegram_token"]` i `app["_owner_id"]` u bot_data

### `src/godfather/auth.py`
- Dodati `require_web_session` dekorator
- Dodati `create_session_cookie(response, master_key)` i `verify_session_cookie(request)` helpere

### `src/godfather/routes/__init__.py`
- Dodati import za `web_ui` modul

### `src/godfather/services.py`
- Dodati helper funkcije koje fale za web UI (npr. `get_father_detail`, `get_recent_reports_formatted`, itd.)

### `config/config.toml`
- Dodati `[godfather]` sekciju

---

## 8. Testiranje

### Novi testovi

| Test file | Šta testira |
|-----------|-------------|
| `tests/unit/test_godfather_web_ui.py` | Web UI rute (login, dashboard, fathers, features), @require_web_session, template renderovanje |
| `tests/unit/test_godfather_telegram.py` | Telegram handleri (svaka komanda), formateri, owner auth, potvrda pre akcije |
| `tests/unit/test_godfather_telegram_alerts.py` | Silent father alert, feature request alert |

### Postojeći testovi — ažuriranje

| Test | Promena |
|------|---------|
| `test_godfather_engine.py::TestGodfatherAppFactory::test_background_tasks_start_and_stop` | Očekivani broj taskova: 1 → 2 (ako ima telegram tokena) ili 1 → 1 (ako nema) |
| `test_godfather_engine.py::TestGodfatherAppFactory` | Dodati test da se telegram task ne startuje ako nema tokena |
| `test_godfather_engine.py` | Dodati mock za telegram module |

---

## 9. Ograničenja

- Telegram poruke max 4096 karaktera — paginacija rešava duže liste
- Web UI nema real-time push (osvežavanje stranice ili ručni refresh)
- Session cookie nije enkriptovan već HMAC-potpisan — ne sadrži osetljive podatke
- Samo jedan owner za Telegram komande (ne podržava multi-user)
- Web UI nema CSRF zaštitu za prvu verziju (dodaje se po potrebi)

---

## 10. Buduća proširenja (van scope-a)

- Multi-user Telegram (više admina)
- WebSocket za real-time monitoring
- OAuth 2.0 integracija
- CSRF zaštita za forme
- Export dashboard-a kao PDF
- Email/Slack integracija za alert-e
- Grafana integracija (umesto ugrađenih grafova)
