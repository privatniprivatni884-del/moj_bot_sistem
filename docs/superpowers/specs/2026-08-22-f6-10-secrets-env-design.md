# Dizajn: F6-10 — Sekrete van git-a (godfather token)

**Datum:** 2026-08-22
**Status:** Odobreno (vlasnik), u realizaciji
**Povezano:** backlog F6-10; obrazac `BOT_TOKEN_ENCRYPTED` u `src/config.py`

## 1. Problem

`[godfather].token_encrypted` u `config/config.toml` (git-praćen) nosi živi Telegram token
@GRFthrBot u čistom tekstu. Hook skenira samo `src/*.py`, pa fajl ništa ne štiti od
slučajnog commita — a sekret jednom u istoriji ostaje trajno (brisanje zahteva
`git filter-repo` + rotaciju). Fajl je trenutno namerno nekomitovan, što ostavlja
trajno prljavo radno stablo.

## 2. Rešenje (4 koraka)

1. **`src/config.py`, `load_config()`** — env fallback po postojećem obrascu:
   - `GODFATHER_BOT_TOKEN` prepisuje `cfg.godfather.token_encrypted`
   - `GODFATHER_OWNER_ID` prepisuje `cfg.godfather.owner_telegram_id`
2. **`.env`** (git-ignorisan; systemd jedinica `godfather-bot.service` već ima
   `EnvironmentFile=.env`) — upisuje se živi token. Owner ID **ostaje u TOML-u**
   (nije sekret); `GODFATHER_OWNER_ID` fallback postoji za okruženja bez TOML-a (npr. CI),
   ali se lokalno ne mora setovati.
3. **`config/config.toml`** — `[godfather].token_encrypted = ""`,
   `owner_telegram_id` ostaje broj (nije sekret) → fajl se komituje, stablo postaje čisto.
4. Restart `godfather-bot` + verifikacija (health OK, bot odgovara, testovi zeleni).

## 3. Pravila koja važe nakon realizacije

- Sekreti NIKAD ne idu u git-praćene fajlove — mesto im je isključivo `.env`
  (ili systemd env); `.env.example` dobija nove ključeve kao dokumentacija šablona.
- Novi env fallback-ovi se dodaju po ovom obrascu (jedan red po polju u `load_config`).
- Ako ikad sekret dospe u git: smatra se kompromitovanim → rotacija preko @BotFather
  je obavezna, bez izuzetka.

## 4. Testiranje

- Jedinicni testovi za `load_config`: env varijable imaju prednost nad TOML vrednostima;
  bez env varijabli ponašanje neizmenjeno.
- Live provera: restart servisa, `getMe` radi, health endpoint OK.

## 5. Van opsega

- Rotacija tokena (opciona, vlasnik je radi sam preko @BotFather; menja se samo `.env`)
- Child-bot konfigi (već koriste šifrovani tok kroz `encrypt_token`/decrypt obrazac)
- Generalizovani secret-manager (YAGNI dok ne bude potrebe)
