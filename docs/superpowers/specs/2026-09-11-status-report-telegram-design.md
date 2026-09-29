# Dizajn: Dnevni/Nedeljni status izveštaj na Telegram (@Privatni84_bot, chat "privatni")

Datum: 2026-09-11

**Status:** Predlog (čeka potvrdu)

## Problem / zaostatak

Vlasnik nema automatizovan prikaz stanja projekta. Želi:

1. **Dnevno u 08:00** — kratak status: šta je urađeno (od prošlog izveštaja),
   šta nije urađeno, šta treba uraditi, status servisa.
2. **Nedeljno (ponedeljak 08:05)** — dugačak status: sve iz dnevnog + rezultati
   punog test suite-a, ruff, promene u backlogu tokom nedelje, sažetak grana.
3. **Samo tekst** u Telegram poruci (bez fajl-priloga), na chat `5718409587`
   preko bota **@Privatni84_bot**.

Ovo je **nova funkcionalnost** — dodaje se stavka u backlog (odobrenje korisnika
zatraženo u Sekciji 11).

## Postojeći stanje (verifikovano u kodu)

- Telegram slanje: `src/services/telegram_sender.py::send_telegram(token,
  owner_id, text)` — sync-friendly POST `sendMessage`, `parse_mode=Markdown`.
  Koristi admin side za DailyReport/MonthlyReport slanje.
- Scheduled skripti po kućnom obrascu: `scripts/monitor_alerts.py` (async `main`
  → exit code) + `scripts/systemd/monitor-alerts.{service,timer}`.
- User systemd jedinice u `~/.config/systemd/user/` (stvarno aktivne na dev
  mašini): `godfather-bot.service` (Type=simple, User=dju,
  WorkingDirectory=dev putanja, `EnvironmentFile=.../.env`, exec
  `.venv/bin/python -m src.bot.godfather`), `father-bot.service`,
  `child-bot@.service`. Repo `scripts/systemd/` šabloni su starija /opt varijanta
  (User=bot) — **stvarna instalacija je user-level**.
- Bot @Privatni84_bot: radi pod `opencode-telegram.service` (framework
  `@grinev/opencode-telegram-bot`, `start --mode sources`); token
  `TELEGRAM_BOT_TOKEN` u `/home/dju/ai-workspace/development/opencode-telegram-bot/.env`;
  dozvoljeni chat `TELEGRAM_ALLOWED_USER_ID=5718409587`.
- test suite: `scripts/ci.sh` (ruff + pytest sa `--cov=src --cov-fail-under=90`),
  staje na ruff (`set -euo pipefail`); trenutno 873 ruff greške i pre-existing
  test padovi (vidi `reports/2026-09-10-test-report.md`).
- `reports/` dir već postoji i koristi se za izveštaje (npr.
  `reports/2026-09-10-test-report.md`).
- Sekreti kućno pravilo (F6-10): živi token isključivo u `.env` (git-ignorisan),
  učitava se kroz `EnvironmentFile`; `.env.example` dokumentuje ključeve.

## Dizajn

### Arhitektura

```
┌────────────────────────── systemd user ──────────────────────────┐
│  status-report-daily.timer    ──► status-report-daily.service     │
│     OnCalendar=*-*-* 08:00:00       ExecStart: .venv/bin/python    │
│  status-report-weekly.timer   ──► status-report-weekly.service     │
│     OnCalendar=Mon *-*-* 08:05:00    scripts/status_report.py      │
│                                        --daily | --weekly          │
└────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
        scripts/status_report.py  (sync, stdlib + projektni imports)
          ├─ git log --since=<last>  →  ✅ Urađeno
          ├─ backlog.md parser       →  ❌ Nije urađeno / 🧭 Treba
          ├─ systemctl svc provera   →  💓 Servisi
          └─ (--weekly) pytest + ruff →  test/ruff sekcija
                              │
                    send_telegram(TELEGRAM_BOT_TOKEN, 5718409587, text)
                              ▼
                        Telegram Bot API sendMessage
```

### Odluke (potvrđene od korisnika 2026-09-11)

**D1 — Pristup A: Python skript + systemd user timer** (ne opencode
scheduledTasks ni LLM generisanje).
- (a) Kućni obrazac: `monitor_alerts.py` + `monitor-alerts.timer`;
  `godfather-bot.service` šablon (dev putanja, `.venv/bin/python`).
- (b) `scripts/monitor_alerts.py`, `scripts/systemd/*.timer`.
- (c) Pouzdano i nezavisno od LLM/opencode-server dostupnosti (viđeni 502
  error-i); deterministički sadržaj; brzo.

**D2 — Pošiljalac @Privatni84_bot, odredište chat `5718409587`.**
- (a) Korisnik eksplicitno odabrao (@Privatni84_bot "koji ima kanal sa
  opencode-om"); postojeće: `telegram_sender.send_telegram(token, owner_id, text)`.
- (b) `sendMessage` je običan HTTP POST — ne konfliktuje sa long-polling
  (`getUpdates`) bot framework-a; isti token može da ga koristi drugi proces.
- (c) Željeni pošiljalac je privatni bot korisnika.

**D3 — Token se čita iz `opencode-telegram-bot/.env` (`TELEGRAM_BOT_TOKEN`) preko
druge `EnvironmentFile=` linije u servisu (bez duplikacije sekreta).** *(AMENDMAN /
proširenje F6-10)*
- (a) F6-10 linije 23-24: sekreti samo u `.env` + učitavanje `EnvironmentFile`;
  `godfather-bot.service` koristi `EnvironmentFile=.../.env`.
- (b) Servis dobija `EnvironmentFile=.../opencode-telegram-bot/.env` pored
  postojećeg.
- (c) AMENDMAN obrazloženje: koristimo RELEKTRIJANSKI token drugog projekta na
  istom host-u kako bismo izbegli sekundarnu kopiju (DRY za sekrete);
  `moj_bot_sistem/.env` nema TELEGRAM_BOT_TOKEN. Kućno pravilo "sekreti samo u
  .env" ostaje netaknuto. Bez okidača/uticaja na F6-10.

**D4 — Raspored: svakodnevno 08:00; ponedeljak 08:05, lokalno
(`Europe/Budapest`, +0200); `Persistent=true`.**
- (a) `monitor-alerts.timer` (OnCalendар образ); korisnik je odabrao vremena.
- (b) `OnCalendar=*-*-* 08:00:00`, `OnCalendar=Mon *-*-* 08:05:00`;
  `Persistent=true` nadoknađuje propuštene run-ove (npr. nakon reboot/shutdown).
- (c) Raspored u lokalnoj zoni (mašina je Europe/Budapest); jutarnji izveštaj
  bez quiet-hours kapije (nije client-facing poruka).

**D5 — Dnevni sadržaj: `✅ Urađeno` (git log od prošlog izveštaja), `❌ Nije
urađeno`/`🧭 Treba uraditi` (otvorene backlog stavke), `💓 Servisi`
(systemctl is-active).**
- (a) `docs/superpowers/backlog.md` je izvor istine za stanje;
  F5-11/faza-D dnevni pregled su postojeći "dnevni izveštaji".
- (b) `systemctl --user is-active` (kućni health pattern `check_system.sh`).
- (c) Korisnik odabrao "Git + backlog + health (Recommended)" — bez svakodnevnog
  test run-a (CPU, ~7 min).

**D6 — Nedeljni sadržaj: sve iz dnevnog + pun pytest (prošlo/palo/greške) + ruff
broj + porkeđenje otvorenih/zatvorenih stavki u nedelji + sažetak grana.**
- (a) `scripts/ci.sh` (ruff + pytest) je postojeći klasik; `reports/` za čuvanje.
- (b) `.venv/bin/pytest tests/unit tests/scripts -o addopts=''` (bez cov gata za
  izveštaj; gate ostaje u ci.sh), `ruff check --statistics`.
- (c) Korisnik odabrao "Pun status + test suite (Recommended)". Rezultati se
  snapshot-uju; nedeljni diff backloga poredeći snapshot stanja.

**D7 — Format: isključivo tekst (Markdown) u poruci, bez fajl-priloga.**
- (a) `telegram_sender.py` već koristi `parse_mode=Markdown`.
- (b) `text=...` u `sendMessage` payloadu.
- (c) Korisnik eksplicitno: "ne treba mi fajl, samo tekstualni deo".

**D8 — State + rezultati u `reports/`: `reports/status_report_state.json`
(prošli datum izveštaja), `reports/last_test_status.json` (snapshot testova).**
- (a) `reports/` postojeći dir za izveštaje (2026-09-10-*.md).
- (b) JSON fajlovi na disku, git-ignorisan runtime (dodati u `.gitignore`).
- (c) Precizan `git log --since` i nedeljni diff backloga bez ručnog pamćenja.

**D9 — Greške: log u stderr (journald), exit code ≠ 0 da timer zabeleži fail;
bez retry logike (sledeći run je sutra).**
- (a) `monitor_alerts.py` async main → int exit code (isti obrazac).
- (b) `logging` na stderr; systemd user journald.
- (c) Robusnost dovoljna za daily job; bez složenog retry-a (YAGNI).

**D10 — Novi modul `scripts/status_report.py`, kućni limit ≤400 linija;
čiste funkcije (parse/build) odvojene od IO da budu testabilne.**
- (a) Kućno pravilo fajl-limit (faza-D dizajn: ≤400).
- (b) `scripts/monitor_alerts.py` struktura (`from __future__ import annotations`,
  `sys.path.insert`, `async main`).
- (c) Testabilnost: unit testuju build funkcije sa fixture tekstom.

### Pristup: async vs sync

`status_report.py` koristi **sync** stdlib (`urllib.request` za send) — nema
potrebe za aiohttp u oneshot skriptu; import src modula samo za deljene funkcije
ako je potrebno (funkcija `send_telegram` je async pa se poziva kroz `asyncio`
kao u `monitor_alerts.py`; ostalo sync). Odluka ni oproba/noi kućni presedan —
pragmatično.

### Fajlovi

| Fajl | Promena |
|------|---------|
| `scripts/status_report.py` | **Novo** — daily/weekly report builder + sender (≤400 linija) |
| `scripts/systemd/status-report-daily.service` | Novo — oneshot, `--daily` |
| `scripts/systemd/status-report-daily.timer` | Novo — `OnCalendar=*-*-* 08:00:00`, `Persistent=true` |
| `scripts/systemd/status-report-weekly.service` | Novo — oneshot, `--weekly` |
| `scripts/systemd/status-report-weekly.timer` | Novo — `OnCalendar=Mon *-*-* 08:05:00`, `Persistent=true` |
| `reports/status_report_state.json` | Runtime, git-ignorisan |
| `reports/last_test_status.json` | Runtime, git-ignorisan (weekly snapshot) |
| `tests/unit/test_status_report.py` | **Novo** — unit testovi build funkcija |
| `.gitignore` | Dodati `reports/status_report_state.json`, `reports/last_test_status.json` |

Instalacija jedinica: kopiranje u `~/.config/systemd/user/` +
`systemctl --user daemon-reload` + `enable --now`. (Instalacija u ~/.config je
korisnički config — radi se tek po odobrenju Sekcije 12.)

### Komande skripta

```
scripts/status_report.py --daily [--dry-run]
scripts/status_report.py --weekly [--dry-run]
```

- `--dry-run`: štampa poruku na stdout, NE šalje. (za proveru / smoke)
- `--now`: params za ručno pokretanje (bezbedno, idempotentno).

### Format poruke

**Dnevni:**
```
📋 STATUS — 11.09.2026, 08:00

✅ Urađeno (od juče):
  • feats: dodata analiza X
  • fix: ispravljen Y

❌ Nije urađeno / 🧭 Treba uraditi:
  • 📋 RPT-1 Dnevni izveštaj — posete + conversion (Srednji)
  • 📋 F6-4 ...

💓 Servisi: godfather ✅ · father ✅ · child (2 aktivna) ✅
```

**Nedeljni:**
```
📆 STATUS NEDELJE — 08.09–11.09.2026

✅ Urađeno (7 dana):
  • ...

🐄 Backlog u nedelji: zatvoreno 2 · otvoreno 1

🧪 Testovi: 2554 passed · 38 failed · 201 errors
🩶 Ruff: 873 grešaka (752 auto-fixable)
🌿 Grane: feat/f6-... (3 dana) · main

💓 Servisi: ...
```

### Testiranje

- **Unit** (`tests/unit/test_status_report.py`): `parse_git_log`, `parse_backlog`,
  `build_daily_text`, `build_weekly_text`, `tv_servisi` — sa fixture-ima tekst;
  `send` je mock-ovan (nema pravog slanja u testovima).
- **Ruff clean** za novi modul i test fajl.
- **Smoke manual**: `--dry-run --daily` i `--dry-run --weekly`.

## Success Criteria

1. `status_report_states.json` se klikne posle svakog uspešnog izveštaja; posle
   reboot-a `Persistent=true` nadoknadi propušteni run.
2. `--dry-run --daily` ispisuje kompletan dnevni tekst bez slanja.
3. `--dry-run --weekly` pokreće pytest/ruff i ispisuje nedeljni tekst bez slanja.
4. Nakon enable, `systemctl --user list-timers` prikazuje oba timera sa tačnim
   sledećim run-om (08:00 dnevno, pon 08:05).
5. Poruka stiže na chat 5718409587 od @Privatni84_bot, samo tekst (Markdown).
6. Unit testovi prolaze, novi modul ruff čist (ugradbeno stanje ne menjamo).

## Otvorena pitanja (razrešava se na planu)

- Tačne granice fajlova reporta u skriptu? — na planu.
- Da li health uključuje `opencode-telegram` servis? — default: ne (izveštaj je o
  moj_bot_sistem servisima godfather/father/child).
- Format datuma u poruci (sr-RS kratki)? — u planu.

## Backlog stavka (predlog — ne dodaje se dok me ne potvrdiš)

Dodati u `docs/superpowers/backlog.md`:

| ID | Naslov | Prioritet | Status |
|----|--------|-----------|--------|
| F7-x | Dnevni (08:00) i nedeljni (pon 08:05) status izveštaj na Telegram @Privatni84_bot | Srednji | 📋 Planirano |

(dekompozicija: status_report.py + unit testovi | systemd timers + instalacija)

## Odobreni AMANDMANI

- **D3**: proširenje F6-10 načina učitavanja tokena — drugi `EnvironmentFile`
  (sekundarni token bez kopije). Razlog: korišćenje postojećeg tokena
  @Privatni84_bot.

## Pripremio

opencode (sesija 2026-09-11). Čeka potvrdu korisnika (Sekcija 12).