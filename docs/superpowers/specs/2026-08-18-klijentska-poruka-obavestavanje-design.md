# Dizajn: Dostava neprepoznatih klijentskih poruka vlasniku

Datum: 2026-08-18

## Problem

Klijent je poslao poruku „Dobar dan, zeleo bih farbanje kose”. Bot je poruku
snimio u `unmet_demands` (brojač u dnevnom izveštaju pod zavaravajućim
naslovom „⚠️ Nepročitano”), ali vlasnik poruku **nikada nije dobio**.

Lanac uzroka:

1. **Groq model `llama-3.3-70b-versatile` više ne postoji** na nalogu (HTTP 404).
   Model je tvrdo zakucan na 5 mesta u kodu.
2. Father-ov `/api/fallback` na `APIError` vraća `{"type":"unknown", ...}`
   **bez `escalate` ključa**, pa child nikad ne pozove `escalate_question`.
3. Kao rezultat — nijedna neprepoznata poruka ne stigne do vlasnika;
   ostane samo red u `unmet_demands` + broj u dnevnom izveštaju.
4. Naslov „⚠️ Nepročitano” u izveštaju je netačan/zavaravajuć —
   ne radi se o nepročitanim porukama vlasnika već o neprepoznatim
   klijentskim porukama.

## Cilj

Kada klijent pošalje poruku koju bot ne prepozna (fallback tok), vlasnik
**dobjе poruku sa sadržajem** — odmah ili kroz postojeći tok pitanja sa
dugmadima — **bez duplih obaveštenja**. Klijent ne sme ostati bez odgovora.

## Postojeći tok (dizajn koji treba da radi)

1. Klijent pošalje neprepoznatu poruku → `src/handlers/fallback.py`
   `handle_fallback` → `log_unmet_demand` + POST na father `/api/fallback`.
2. Father odluči: `answer` | `unknown` | `out_of_domain` (+ `escalate` bool).
3. Ako `escalate` → child pozove `escalate_question`
   (`src/handlers/questions.py`) → kreira `BotQuestion(status=pending)`
   → klijentu odgovara „Prosleđujem vaše pitanje vlasniku, javićemo se. 🙌”.
4. `questions_loop` (`src/bot/child/startup.py`, svakih 60s) nađe
   `pending` pitanje i pošalje VLASNIKU poruku sa dugmadima
   „Odgovori klijentu” / „Odgovori svima”.

Trenutni propust: korak 2 → 3 prekida se na `APIError` (nema `escalate`) i
zbog mrtvog modela (404) svaka poruka padne u `APIError`.

## Rešenje

### S1 — Zamena mrtvog modela

- Nova konstanta `DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"` u
  `src/father/groq_client.py`.
- Sledeća mesta koriste `DEFAULT_GROQ_MODEL` umesto stringa:
  - `src/father/groq_client.py` — default arg `chat_completion`
  - `src/father/routes/fallback.py` — `FALLBACK_MODEL`
  - `src/crews/father/config.py` — default za `father_get_llm()`
  - `src/crews/godfather/config.py` — default za `godfather_get_llm()`
  - `src/handlers/guidance.py` — hardkod poziva Groq
- Env override-i ostaju: `FATHER_AI_MODEL`, `GODFATHER_AI_MODEL`.
- `estimate_cost` (nepoznat model → default cenovnik) već tretira novi model;
  opcioni unos u `GROQ_MODEL_PRICING`.
- Model izabran: `openai/gpt-oss-120b` (najkvalitetniji dostupan na nalogu).
  Alternativa: `qwen/qwen3.6-27b`.

### S2 — Escalation gap u father fallback-u

U `src/father/routes/fallback.py`, svaka putanja „ne mogu da odgovorim”
mora vratiti `"escalate": true` (uz `"context"` gde je dostupan):

| Putanja | Trenutno | Posle |
|---|---|---|
| `APIError` | nema `escalate` | `escalate: true`, `context: context` |
| circuit breaker open | nema `escalate` | `escalate: true`, `context: ""` |
| budget exhausted (LLM budget) | nema `escalate` | `escalate: true`, `context: context` |
| rate limit (429) / nevalidan zahtev | 429/400 (protokol) | bez eskalacije (nepromenjeno) |

### S3 — Trenutna notifikacija vlasnika u child-u (bez duplikata)

U `src/handlers/fallback.py` `handle_fallback`, odluka se svodi na ishod
eskalacije:

- **escalate=true i `escalate_question()` vrati True** → ne šaljemo ništa
  sami; `questions_loop` isporuči pitanje vlasniku sa dugmadima (≤60s).
- **`escalate_question()` vrati False** (throttle 3/dan/klijent, cap 5
  otvorenih po botu, DB greška) **ili** father nije vratio escalate
  (bot je odgovorio / error put) → child AUTOMATSKI šalje vlasniku:

  ```
  👤 Nova poruka klijenta:
  Od: <ime> (#<telegram_id>)
  💬 <tekst poruke>
  [🤖 Odgovor: <šta je bot odgovorio>]   (opciono, kad postoji)
  ```

- Ista poruka NIJE slata kad je `escalate` uspeo → nema duplikata.
- Zaštite:
  - Ne šalje se za sopstvene (owner) poruke (`user.id == owner_id`).
  - Nakon slanja, odgovarajući `UnmetDemand` dobije `is_notified=True`
    (pronađen po `client_telegram_id` + `client_message`).
  - Ako nema `_owner_id` / `bot` → preskoči (ne ruši tok).
- Klijent i dalje dobije odgovor:
  - escalate → „Prosleđujem vaše pitanje vlasniku, javićemo se. 🙌”
    (postojeće),
  - error/unavailable → postojeći `_UNAVAILABLE_TEXT`.

### S4 — Ispravka dnevnog izveštaja

U `src/services/reporter.py`:
- Naslov sekcije `"⚠️  Nepročitano:"` → `"📥 Neprepoznate poruke:"`.
- Brojke ostaju: `neprepoznatih poruka`, `detektovanih ograničenja`.
  (Naslov sada tačan — sa S3 svaka poruka već stigne vlasniku, izveštaj
  broji poruke koje sistem nije prepoznao.)

### S5 — Testovi

Failing testovi pre implementacije (TDD):

1. Father fallback: na `APIError` odgovor sadrži `escalate: true`
   (patch `chat_completion` da baci `APIError`).
2. Father fallback: circuit breaker open → `escalate: true`.
3. Father fallback: LLM budget exhausted → `escalate: true`.
4. Child `handle_fallback`: father vrati `answer` (bez escalate) →
   vlasnik dobije poruku sa sadržajem klij. poruke (mock father POST +
   `bot.send_message` na `_owner_id`).
5. Child `handle_fallback`: escalate uspe → nema direktnog slanja vlasniku
   (slanje ide kroz `questions_loop`).
6. Child `handle_fallback`: escalate vrati False → vlasnik dobije poruku.
7. Model: `FATHER_AI_MODEL`/`GODFATHER_AI_MODEL` default-i i
   `FALLBACK_MODEL` == `DEFAULT_GROQ_MODEL`; `groq_client.chat_completion`
   zadani model == `DEFAULT_GROQ_MODEL`.
8. Reporter: izveštaj sadrži `📥 Neprepoznate poruke:` umesto starog naslova.

Posle implementacije: cela suita (pytest), ruff čist, coverage ≥90%.

## Edge slučajevi

- **LLM i dalje nedostupan** (budget/circuit/APIError) → poruka stigne
  vlasniku (S2+S3) umesto da se samo šteka u `unmet_demands`.
- **Klijent šalje više poruka** → svaka ide vlasniku; eskalacija ima
  throttle (3/dan/klijent), ali S3 nema dodatni limiter u ovoj verziji
  (moguća buduća dopuna; YAGNI za sada).
- **`escalate_question` throttle** — propuštena pitanja ne nestaju, B
  ih isporuči vlasniku.

## Van opsega

- Nema novih komandi.
- Nema promene `questions_loop` (zadržava postojeći tok sa dugmadima).
- Nema promene `log_unmet_demand` / schemе baze (koristi se postojeći
  `is_notified`).