# Dizajn: F6-10 — Sekrete van git-a (godfather token)

**Datum:** 2026-08-22
**Status:** Realizovano (2026-08-22, `feat/f6-10-token-env`)
**Povezano:** backlog F6-10; obrazac `BOT_TOKEN_ENCRYPTED` u `src/config.py`

## 1. Problem

`[godfather].token_encrypted` u `config/config.toml` (git-praćen) nosi živi Telegram token
@GRFthrBot u čistom tekstu. Hook skenira samo `src/*.py`, pa fajl ništa ne štiti od
slučajnog commita — a sekret jednom u istoriji ostaje trajno (brisanje zahteva
`git filter-repo` + rotaciju). Fajl je trenutno namerno nekomitovan, što ostavlja
trajno prljavo radno stablo.

## 2. Rešenje (4 koraka)

1. **`src/config.py`, `load_config()`** — env fallback po postojećem obrascu:
   `GODFATHER_BOT_TOKEN` prepisuje `cfg.godfather.token_encrypted`.
   Napomena: `[godfather]` već ima jedan env fallback (`api_key` ← `BOT_MASTER_KEY`,
   `src/config.py:100`) — ovaj fix nastavlja isti obrazac.
   Owner ID **ostaje isključivo u TOML-u** (nije sekret; CI nikad ne poziva
   `load_config`, pa nema razloga za dodatnu env varijablu).
2. **`.env`** (git-ignorisan; systemd jedinica `godfather-bot.service` već ima
   `EnvironmentFile=.env`) — upisuje se živi token; `.env.example` dobija novi ključ.
3. **`config/config.toml`** — `[godfather].token_encrypted = ""`,
   `owner_telegram_id` ostaje broj (nije sekret) → fajl se komituje, stablo postaje čisto.
4. Restart `godfather-bot` + verifikacija: log "Application started", `/start`
   odgovara u Telegramu, testovi zeleni.

## 3. Pravila koja važe nakon realizacije

- Sekreti NIKAD ne idu u git-praćene fajlove — mesto im je isključivo `.env`
  (ili systemd env); `.env.example` dobija nove ključeve kao dokumentacija šablona.
- Novi env fallback-ovi se dodaju po ovom obrascu (jedan red po polju u `load_config`).
- Ako ikad sekret dospe u git: smatra se kompromitovanim → rotacija preko @BotFather
  je obavezna, bez izuzetka.

## 4. Testiranje

- Jedinicni testovi za `load_config`: env varijable imaju prednost nad TOML vrednostima;
  bez env varijabli ponašanje neizmenjeno. Obrazac za kopiranje:
  `tests/unit/test_config.py::test_uses_env_token_over_file`.
- Live provera: restart servisa, log "Application started", `/start` odgovara.

## 5. Van opsega

- Rotacija tokena (opciona, vlasnik je radi sam preko @BotFather; menja se samo `.env`)
- Child-bot konfigi (već koriste šifrovani tok kroz `encrypt_token`/decrypt obrazac)
- Generalizovani secret-manager (YAGNI dok ne bude potrebe)
- Runtime upisi u `config/config.toml` (`guidance_owner.py:124-130`,
  `atomic_toml_write`) — bezbedni su: pišu samo profil-polja iz postojećeg raw
  dict-a i ne diraju `token_encrypted`; ovde dokumentovano da naslednici ne
  pretpostave rizik.
