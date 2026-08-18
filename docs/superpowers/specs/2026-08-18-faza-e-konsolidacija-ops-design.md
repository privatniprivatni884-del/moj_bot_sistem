# Dizajn: Faza E — konsolidacija šeme i ops spremnost

Datum: 2026-08-18

## Problem / zaostatak

Sledeće stavke iz backlog-a (`docs/superpowers/backlog.md`), verifikovane analizom
koda i live sistema 2026-08-18:

- **P1-1** — Schema migracije: dva konkurentna mehanizma (Alembic vs
  `create_all` + guarded ALTER) sa stvarnim drift-om; nema drift testa;
  nema "sveža instalacija" testa.
- **P1-3** — Nema CI.
- **P2-4 / stavka 11** — Monitoring/alerting: health endpoint-i statični,
  nema obaveštavanja, log rotacija nije konfigurisana.
- **P2-5** — TLS/reverse proxy za godfather web UI (8002).
- **P2-6** — Ops dokumentacija (runbook).
- **Stavka 9** — Deployment skripte za Father i Godfather; systemd unit fajlovi
  van repoa.
- **Stavka 15** — pre-commit hook blokira commit kad `ruff` nije na PATH.

Analiza je takođe otkrila ozbiljnije stanje od opisanog u backlog-u:

- **Live DB ima 4 šeme**: `frizer_e276ed25` (pravi child bot, ispravan),
  `father` (sadrži i 21 zasirenu/duplu child tabelu — artefakt starog Alembic
  toka pre uvođenja per-bot šema), `config` (stara/dupla šema sa 23 tabele,
  legacy default test bot), `godfather` (ispravan).
- **`check_system.sh` koristi pogrešne nazive servisa** (`child-frizer`,
  `godfather`) umesto stvarnih (`child-bot@<bot_id>`, `father-bot`,
  `godfather-bot`) → daje lažne FAIL (2/8) iako je sistem 100% zdrav.
- **Alembic placement bug**: `SET search_path TO father` u `alembic/env.py`
  znači da bi ne-kvalifikovane unqualified child tabele u novim migracijama
  završile u `father` šemi.
- **`.venv-py314-backup/` (160MB) u radnom stablu** — legacy venv copy; NE
  uključuje se u git zbog internog `.gitignore` (`*`), ali je 160MB mrtvog
  prostora na disku i lako ga zapaziti kao "još jedan venv". Treba ga ukloniti
  iz radnog stabla (nije potreban — aktivni je `.venv/`).
- **`monitors/` je legacy dead code**: skripte (`monitor_code.sh`,
  `monitor_father.sh`, `monitor_db.py`, `summary.py`) su git-tracked ali ih
  NIŠTA ne poziva (bez crontab/timer/reference) — zamengta ih ali treba ih
  ukloniti ili označiti deprecated (44MB `.log` izlaza je već ignorisano).
- **`tests/e2e/test_frizer_smoke.py` hardkodira `BOT_ID = "frizer-e276ed25"`**
  — krši princip "bez hardkodovanja bota"; e2e treba da čita `BOT_ID` iz env
  (default po potrebi) da bi CI mogao da testira bilo koji bot/template.
- **Backup pokriva samo PostgreSQL** — `.env` (BOT_MASTER_KEY, DB_PASSWORD) i
  `config/*.toml` (tokeni) se NE backup-uju; restore na novu mašinu bez njih
  ne može da dešifruje tokene.

## Cilj

Jedan plan (Faza E) koji zatvara sve gore navedeno, tako da sistem može da:

1. **Deploy na novu mašinu** — fresh install: baza se kreira iz jednog izvora
   istine, bez ručnog self-heal-a.
2. **Radi sa bilo kojim brojem botova** — svaki template (11 trenutno) i svaki
   bot se kreira/opslužuje istim generičnim mehanizmom; ništa nije
   hardkodirano na `frizer`.
3. **Bude proveren automatski** — CI (GitHub Actions) + drift-test + fresh
   install test + ispravan monitoring.
4. **Bude operativno održiv** — runbook, deployment skripte, systemd unit fajlovi
   u repou, backup config/token-a, TLS za web UI.
5. **Ne blokira commit-e** — pre-commit hook pronalazi ruff iz venv-a.

## Ključna načela (svuda)

- **Jedan izvor istine za šemu: SQLAlchemy modeli.**
- **Izvor istine za botove: `father.bot_registry`** (bot_id, template,
  owner_telegram_id, is_active). NIJEDAN upit, skript ili konfig ne sme da
  hardkodira `frizer` ili konkretan bot id.
- **Trenutno 11 template-ova** u `templates/*.toml`:
  depilacija, fitness_trener, frizer, kozmeticki_salon, manikir_pedikir, masaza,
  piercing, profesor, sminka, tetovaza, zubar. Sistem ne pravi razliku među
  njima; "frizer je test" je samo operativna činjenica, ne kod.
- **Bot identifikacija:** `bot_id = "{template}-{hex}"`
  (`scripts/create_bot.py:15-16`); **DB šema = `bot_id.replace("-", "_")`**
  (`src/config.py:97`, `src/database.py:70`).
- Svaka nova funkcija: TDD, ruff čist, coverage ≥90, house-rules PASS, commit.

## Dizajn

### E1 — Migracije i konsolidacija šeme (P1-1)

**Princip:** SQLAlchemy modeli = jedini izvor istine. Alembic je autoritet za
`father` + `godfather` šeme (statične). Runtime `create_all` + guarded ALTER
ostaje za per-bot child šeme (dinamične — svaki bot ima sopstvenu šemu pa
je migracija po botu neizvodljiva).

**Koraci:**

1. **Nova Alembic head migracija** koja usaglašava sa modelima:
   - `child_bot_questions`: +9 kolona (client_telegram_id, client_name,
     normalized_text, context_text, member_json, reply_mode, reply_expires_at,
     answered_to_client_at, reminded_at).
   - `import_logs`: +3 kolone (imported_promotions, imported_promotion_ids,
     imported_service_ids).
   - `father`: +10 kolona (bot_registry.last_event_at/last_analyzed_at,
     bot_events.event_key/processed,
     monthly_reports.questions_total/questions_answered/clients_with_bookings/
     clients_with_cancellations/cancellation_rate/visited_not_booked) +
     UNIQUE(bot_events.bot_id, event_key).
   - Migracija mora biti idempotentna (guarded: proveri postojanje kolone pre
     ADD COLUMN) jer iste kolone runtime već dodaje.
2. **Cleanup šema** (kao korak E1, sa backup point-om pre) — **generično, bez
   hardkodovanja**: skripta enumeriše sve šeme iz `information_schema.schemata`
   i briše one koje (a) nisu `father`, `godfather`, `public`, `pg_*`, i
   (b) ne odgovaraju nijednom `bot_id` iz `father.bot_registry`
   (konvertovanog preko `bot_id.replace("-", "_")`). To pokriva i `config` i
   bilo koju buduću sirotu šemu. Briše i sirote child tabele unutar `father`
   šeme (lista child model tabulacija koje nisu deo father šeme — definisana
   iz model metadate, ne ručno). Backup + dry-run mod.
3. **Fix `alembic/env.py`:** `compare_type=True`, autogenerate scoped na
   `father` + `godfather`; child tabele se izostavljaju iz alembic target-a
   (sve što nije schema u {father, godfather}).
4. **Drift-test** `tests/unit/test_schema_alignment.py`: za svaki model
   (child + father + godfather), poredi model kolone/tabele sa izlazom
   migracije (ili sa `create_all` metadatom) — svaka model kolona mora postojati.
   Hvata budući zaborav pri novim model kolonama.
5. **Fresh-install test**: prazna baza (SQLite u testu) → `alembic upgrade head`
   → formira kompletna šema → pokreni ključne upite. U CI: isto protiv praznog
   PostgreSQL service containera.
6. **Fix `scripts/check_system.sh`:** servisi se enumerišu iz
   `systemctl --user list-units` za `child-bot@*` + `father-bot` +
   `godfather-bot`; health provera čita poruku iz `/health` (sadrži DB status).
7. **Repo hygiene:** ukloniti `.venv-py314-backup/` iz radnog stabla (160MB,
   legacy, aktivni je `.venv/`); ukloniti legacy `monitors/` skripte (ili
   označiti deprecated i ukloniti u sledećoj fazi) jer ih ništa ne poziva.

### E2 — CI (P1-3) GitHub Actions

- `.github/workflows/ci.yml`: na push + PR:
  setup-python 3.12 → `pip install -e ".[dev]"` (uv ako dostupan) →
  `ruff check src/ tests/` → `pytest --cov` (fail-under=90) →
  `bash scripts/check_house_rules.sh merge` → `python scripts/verify_commands.py`.
  PostgreSQL service container (16-alpine) za e2e/fresh-install.
- Lokalni `scripts/ci.sh` koji poziva iste komande (single source of truth).
- **Generalizovati e2e:** `tests/e2e/test_frizer_smoke.py` čita `BOT_ID` iz env
  (umesto hardkodovanog `frizer-e276ed25`); CI postavlja `BOT_ID` sa test
  template-a. Na taj način e2e radi za bilo koji template i ne zavisi od
  postojećeg razvojnog bota.

### E3 — Monitoring / alerting (P2-4, stavka 11)

- **Health endpoint-i** (`src/father/routes/health.py`,
  `src/godfather/routes/health.py`): proširiti na
  `{status: "ok", db: true/false, uptime_s, version}` (DB provera = `SELECT 1`).
- **Novi `scripts/monitor_alerts.py`** (ili `src/monitoring/alerts.py`): periodično
  (npr. svaki 5 min, dedup — max 1 poruka/30 min po incidentu) proverava:
  systemd servise (iz `systemctl --user`), DB (`pg_isready`/`SELECT 1`),
  health endpoint-e. Na pad/restart šalje **Telegram poruku vlasniku** preko
  postojeće `send_telegram`/`telegram_sender`-a sa `bot_id` + template.
- **Log rotacija:** systemd journal (journald već rotira) + izričit dokument u
  runbook-u; opciono RotatingFileHandler u `src/logging_config.py` ako se
  odlučimo za fajl logove.
- **Fix `check_system.sh`** (videti E1.6) — popravlja lažne FAIL.

### E4 — TLS / reverse proxy (P2-5)

- **nginx** konfig u repou (`config/nginx/godfather.conf`): sluša
  `127.0.0.1:8443` (Tailscale se montira preko) → reverse proxy na
  `127.0.0.1:8002`, HTTP→HTTPS redirect, self-signed cert za sada
  (generisan kroz setup-skriptu) + uputstvo za Let's Encrypt kad se pojavi
  javni domen.
- Instalacija kroz `scripts/setup-system.sh` (nginx install + cert + symlink).

### E5 — Ops runbook + deploy (P2-6, stavka 9)

- **`docs/ops/runbook.md`:** arhitektura servisa (3 nivoa), deploy procedura
  (svi nivoi), checklist za novi bot (bilo koji template), restore procedura,
  backup, troubleshooting (health, logovi, systemd), disaster recovery.
- **Systemd unit fajlovi u repou:** `scripts/systemd/father-bot.service`,
  `scripts/systemd/godfather-bot.service`, popravljen
  `scripts/systemd/child-bot@.service` (koristi parametrizovani `%i` i venv
  putanju; nema hardkodovan `/opt` prema dev runtime). `setup-system.sh`
  instalira sva tri.
- **`scripts/deploy.sh`:** podrška za child (`<bot-id>`),
  father, godfather (argument ili interaktivno), restart servisa.
- **Backup:** uz postojeći PG (`scripts/backup.sh`) dodati i config/token backup
  (`config/*.toml` + `.env` gzip + rotacija 14) — jer tokeni su u config, a
  `BOT_MASTER_KEY`/`DB_PASSWORD` u `.env`; bez njih restore na novu mašinu ne
  može da dešifruje tokene. Dokumentovati restore proceduru koja uključuje oba.

### E6 — Pre-commit hook / ruff (stavka 15)

- **`scripts/check_house_rules.sh`:** ruff se traži redom: `ruff` na PATH →
  `.venv/bin/ruff` → `.venv/bin/python -m ruff` → `python -m ruff`. Time commit
  prolazi bez ručnog `PATH="$PWD/.venv/bin:$PATH"`.
- Verifikacija testom: `git commit` radi bez PATH override-a.

## Redosled implementacije

1. **E6** (najmanji, odmah) — ruff hook.
2. **E1** (najveći rizik, dug) — migracije + cleanup + drift/fresh test.
3. **E3** — monitoring/alerting (oslanja se na ispravan check_system).
4. **E2** — CI (oslanja se na E1 stabilnost).
5. **E4 + E5** — TLS + ops runbook/deploy.

Svaki korak: zaseban plan sa TDD, ruff, coverage, house-rules, commit.

## Otvorena pitanja (razrešava se na planu, ne menjaju dizajn)

- Da li cleanup šema ide kao Alembic migracija (opcionalno, dev-friendly) ili
  kao zaseban skript sa dry-run (`scripts/cleanup_orphan_schemas.py`)?
- Da li health-alert da se pokreće kao systemd timer ili unutar father loop-a?
- Da li je `config` šema ikad korišćena od strane stvarnog bota (potvrđeno da
  je legacy, ali provera da `config/config.toml` nije u upotrebi pre drop-a).
- `monitors/` legacy skripte: ukloniti odmah ili deprecate pa ukloniti u sledećoj
  fazi?