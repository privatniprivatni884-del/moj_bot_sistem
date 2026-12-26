# Operativni prirucnik — Moj Bot Sistem

## Arhitektura

Sistem ima 3 nivoa:

| Nivo | Servis | Port | Uloga |
|------|--------|------|-------|
| 1    | child-bot@<bot_id> | — (Telegram polling) | Per-bot main handler; svaki bot ima svoju DB schemу |
| 2    | father-bot | 8001 | AI supervisor, agregacija, feature request pull |
| 3    | godfather-bot | 8002 (nginx 8443) | Web UI + cross-analytics |

Svi servisi su systemd user servisi (ili system servisi na proizvodnom serveru).
Logovi: `journalctl --user -u <service> -f` ili `journalctl -u <service> -f`.
Log rotacija: journald rotira automatski; fajl logovi se ne pisu (samo stdout).

## Deploy

Svaki deploy koristi `scripts/deploy.sh`:

```bash
scripts/deploy.sh father
scripts/deploy.sh godfather
scripts/deploy.sh child <bot-id>
```

Pre deploy-a: obavezno prolazi `bash scripts/ci.sh` lokalno.

## Novi bot (bilo koji template)

1. Generiši bot: `create_bot.sh --template <template> --owner-id <telegram_id> --token <BOT_TOKEN>` (ili `create_bot.py`).
2. Upiši config u `father.bot_registry` (create_bot to radi).
3. Podigni servis: `systemctl enable --now child-bot@<bot-id>`.
4. Proveri: `scripts/check_system.sh` pokazuje child-bot@* kao OK.

Templates: depilacija, fitness_trener, frizer, kozmeticki_salon, manikir_pedikir, masaza, piercing, profesor, sminka, tetovaza, zubar. Nema hardkodovanja na bilo koji template.

## Backup

`scripts/backup.sh` izvršava kompletno backup:

1. PostgreSQL dump (PG container).
2. `config/*.toml` + `.env` (tokeni + tajne) u `*.config.tgz`.
Rotacija: 14 dana. Bez `.env`/`config` restore nije moguć (BOT_MASTER_KEY).

**⚠️ Backup-i su OSETLJIVI (GR-2)**: `*.sql.gz` sadrži šifrovane tokene,
`*.config.tgz` sadrži `.env` u plaintext-u. Nikad u git (kućni red provera
#9: `git ls-files` ne sme sadržati `*.tgz`/`*.sql.gz`), ne deliti bez
potrebe, `backups/` dir pod chmod 700. Restore zahteva `BOT_MASTER_KEY`
(iz `.env`).

Restore baze:
```bash
podman exec -i <container> psql -U bot <db> < <backup>.sql.gz
```
Restore config-a:
```bash
tar xzf <backup>.config.tgz -C /  # pa prepisivanje u /opt/moj_bot_sistem
```

## Troubleshooting

| Simptom | Provera |
|---------|---------|
| Bot ne odgovara | `systemctl status child-bot@<id>`; `journalctl -u child-bot@<id> -n 50` |
| Father down | `curl http://127.0.0.1:8001/health` — status i db |
| Godfather down | `curl http://127.0.0.1:8002/health` ili `https://localhost:8443` |
| DB problemi | `pg_isready -h 127.0.0.1 -p 5432`; `scripts/check_system.sh` |
| Struktura šeme | `scripts/cleanup_orphan_schemas.py --dry-run` |

## Disaster recovery

1. Instaliraj osnovno: `scripts/setup-system.sh` (uključuje `systemctl enable --now monitor-alerts.timer`).
2. Obnovi `.env` + `config/*.toml` iz poslednjeg `*.config.tgz`.
3. Obnovi DB iz poslednjeg `*.sql.gz`.
4. Podigni servise; izvrši `scripts/check_system.sh`.

## Child Bot Operations

## Start Child Bot
```bash
python -m src.bot.child.main <bot_id>
```

Example:
```bash
python -m src.bot.child.main frizer-novi
```

## Schemе i migracije

- Izvor istine: SQLAlchemy modeli (`src/models/`).
- `father`+`godfather` statične šeme: Alembic (`alembic upgrade head`).
- Per-bot child šeme: runtime `create_all` + guarded ALTER (dinamične).
- Drift-test: `tests/unit/test_schema_alignment.py`; fresh-install: `tests/unit/test_fresh_install.py`.

## [father] api_url / [godfather] port — ručno ažuriranje (GR-3, F3.1)

`scripts/create_bot.py` **ne piše više** u `config/config.toml` u runtime-u
(F3.1/GR-3 — runtime pisanje u config je ukinuto). Nakon kreiranja father/godfather
instance, potrošači koji čitaju main config ažuriraju se RUČNO:

1. Otvori `config/config.toml`.
2. `[father]` sekcija: `api_url = "http://127.0.0.1:<port>"` (port iz create_bot
   izlaza; default `8001` — ako je na defaultu, sekcija nije ni potrebna).
3. `[godfather]` sekcija: `port = <port>` (default `8002`).
4. Restartuj potrošače (child bot-ovi čitaju config pri startu).

Alternativa za godfather URL bez diranja config-a: env `GODFATHER_API_URL`
(full URL, ima prednost nad config port-om).

## GR-6 — Godfather TG token → .env (F3.2)

> Komande u sekciji koriste `$REPO` — postaviti jednom po terminalu:
> `REPO=/home/dju/moj_bot_sistem` (debt-sweep Task 8).

Migracioni postupak (owner koraci **bold**):

1. **@BotFather → provera @GRFthrBot / revoke starog tokena + izdaj novi.**
2. **Upis u `.env`: `GODFATHER_BOT_TOKEN=<novi token>`** (`.env` se nikad ne
   commit-uje; ključ je dokumentovan u `.env.example`).
3. **Restart godfather-a** (setsid postupak):
   `REPO=/home/dju/moj_bot_sistem setsid nohup bash -c 'cd "$REPO" && set -a && . ./.env && set +a && exec python3 -m src.bot.godfather' > /tmp/godfather.log 2>&1 < /dev/null &`
4. Verifikacija: log `Application started` (bez token grešaka) + godfather TG
   `/start` odgovara.
5. Posle verifikacije: mrtvi 62-znak artefakt u `config/godfather.toml` →
   `token_encrypted = ""` (GR-6 k5) + restart po potrebi.

Napomena (GR-10/F3.4): **father NEMA TG token** — father je HTTP-only servis;
TG bot postoji samo na godfather-u. `create_bot.py` više nema `--father`/
`--godfather` modove (flagovi vraćaju error poruku: koristite godfather Web UI
/ REST); kreiranje father/godfather instance je jedinstveno preko godfather-a.

## Token rotacija (DB era) — GR-9 (F3.3)

> Komande u sekciji koriste `$REPO` — postaviti jednom po terminalu:
> `REPO=/home/dju/moj_bot_sistem` (debt-sweep Task 8).

Izvor istine za token = `father.bot_registry` (DB); config toml više nije dom
tokena (F1–F3). Postupak (spec §9):

1. **@BotFather**: revoke starog + izdaj novi token (stari = kompromitovan).
2. **DB update**: `python3 scripts/update_bot_token.py <bot_id> <novi_token>`
   (DB upis; toml se dodiruje SAMO ako još postoji — transition grana, ukida
   je F3.5) ili godfather REST (`POST /api/bot`).
3. **Restart bota** — DB update NE putuje u živi bot (token živi u RAM-u).
   Ova mašina NEMA systemd: `update_bot_token.py --restart` detektuje
   odsustvo i ispisuje ručni postupak. Izvođenje:
   - interaktivni terminal (job control → golo `nohup` je OK):
     `pkill -f 'python3 -m src.bot.child.main <bot_id>'` pa
     `cd "$REPO" && set -a && . ./.env && set +a && unset BOT_TOKEN && nohup python3 -m src.bot.child.main <bot_id> > /tmp/child-<bot_id>.log 2>&1 &`
   - neinteraktivno (agent/CI — golo `nohup` biva reap-ovano): `setsid nohup
     bash -c '...' &` (tačan postupak: ROLLBACK dokument DOPUNA 7).
4. **Verifikacija**: getMe (novi token) + log "Application started" +
   health :81XX (child) / :8001/:8002 (father/godfather).
5. **Detekcija**: monitor/silent-check mora flag-ovati Unauthorized/crash-ovane
   botove (child error_handler → father signal) — inače se 21–22.12 scenario
   ponavlja.

## SI-3 v2 — Proactive KB Quality Gates

Env varijable za kontrolu feature flagova (default `false`):

- `KB_DIGEST_ENABLED=true` — omogući dnevni digest review queue-a na 06:00 UTC (šalje se Owner-u po botu i Godfather-u globalno preko Telegrama).
- `KB_STALENESS_ENABLED=true` — omogući mesečnu proveru KB staleness-a (1. u mesecu 04:00 UTC) — označava zastarele KB unose i re-queue-uje ih za regeneraciju.
