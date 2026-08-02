# Master Fix — Šta važi za SVE botove

> Ovo je spisak svih problema koji su rešeni i moraju biti primenjeni na **svaki novi bot** koji se kreira. Ako se ne primene, isti problemi će se ponoviti.

---

## 1. 🔧 search_path na pool konekcijama

**Fajl:** `src/database.py`

**Problem:** SQLAlchemy connection pool kreira nove konekcije koje nemaju `search_path` podešen. Iako je `search_path` postavljen u URL-u, pool konekcije ga ignorišu.

**Rešenje:** Event listener na `sync_engine.connect` koji pokreće `SET search_path TO <schema>` na svakoj novoj konekciji.

**Primenjuje se na:** ✅ Automatski — svi botovi koji koriste `get_engine(cfg)`  
**Provera:** U `database.py` postoji `_set_search_path()` sa `@event.listens_for(sync_engine, "connect")`

---

## 2. 🗄️ Database DDL — tabele koje moraju postojati

**Fajl:** `templates/database_ddl.sql` (ili odgovarajući template)

**Problem:** Kada se kreira novi child bot, neke tabele nisu automatski kreirane jer ili fale u modelima ili `create_all` ne radi kako treba.

**Tabele koje MORAJU biti kreirane za svaki child bot:**

| Tabela | Status |
|--------|--------|
| `owners` | ✅ U modelu |
| `services` | ✅ U modelu |
| `employees` | ✅ U modelu |
| `appointments` | ✅ U modelu |
| `client_history` | ⚠️ Bila problem — sada postoji |
| `employee_services` | ⚠️ Bila problem — sada postoji |
| `employee_schedules` | ⚠️ Bila problem — sada postoji |
| `locations` | ⚠️ Bila problem — sada postoji |
| `child_bot_questions` | ⚠️ Bila problem — sada postoji |
| `child_bot_answers` | ⚠️ Bila problem — sada postoji |
| `recurring_rules` | ⚠️ Bila problem — sada postoji |
| `schedule_overrides` | ✅ U modelu |
| `blacklist` | ✅ U modelu |
| `feature_requests` | ✅ U modelu |
| `unmet_demands` | ✅ U modelu |

**Root cause:** `Base.metadata.create_all` u `startup.py` kreira tabele na osnovu modela. Ako model ne postoji ili nije učitan, tabela se ne kreira.

**Za nove botove:** Dovoljno je da `startup.py` radi `create_all` sa svim modelima — to će kreirati sve tabele automatski.

**Za postojeće botove:** Ručno kreirati tabele koje fale preko `database_ddl.sql`.

---

## 3. 👨‍👦 Father registracija kod Godfather-a

**Fajl:** `src/services/godfather_forwarder.py` — funkcija `_insert_system_report_db()`

**Problem:** Father bot šalje izveštaje Godfather-u, ali se ne registruje u `FatherRegistry` tabelu. Zato se ne pojavljuje u Godfather web UI.

**Rešenje:** Upsert u `FatherRegistry` tabelu sa poljima `child_bot_count` i `last_report_at` prilikom svakog slanja izveštaja.

**Primenjuje se na:** ✅ Automatski — svi father botovi koji koriste `godfather_forwarder.py`

---

## 4. 🇷🇸 Komanda `/pomoc`

**Fajl:** `src/bot/child/main.py` — funkcija `build_app()` (linija 128)

**Problem:** `/pomoc` (srpski prevod za `/help`) nije bio registrovan kao handler. Samo `/help` je radio.

**Rešenje:** Dodat `CommandHandler("pomoc", cmd_help)` u `build_app()` pored `help_handler`.

**Primenjuje se na:** ✅ Automatski — svi child botovi. `build_app()` je zajednička funkcija koju koriste svi child botovi, tako da će svaki novi bot automatski imati `/pomoc`.

**Napomena:** NIJE potrebno dodavati u pojedinačne `main()` funkcije. `build_app()` je jedino mesto gde se registruju handleri za sve botove.

---

## 5. ⏱️ Godfather forward interval

**Fajl:** `src/bot/father.py` — konstanta `GODFATHER_FORWARD_INTERVAL`

**Promena:** `3600` (1h) → `900` (15min)

**Razlog:** Previše retko slanje izveštaja otežava testiranje i debugging.

**Primenjuje se na:** ✅ Automatski — svi father botovi (jedan je u sistemu)

---

## 6. 🌐 Telegram API blokada

**Problem:** Server ne može da se poveže na `api.telegram.org` (povremeni prekidi ili DPI blokada).

**Trenutni status:** Povermeno radi, povermeno padne. Nije firewall — ping i DNS rade.

**Rešenje (opcije):**
1. Proxy (SOCKS5/HTTP) u `Application.builder()` za PTB
2. Pokretanje na VPS-u gde Telegram nije blokiran
3. Retry mehanizam u kodu sa dužim timeout-om

---

## Kako osigurati da novi bot nema ove probleme?

1. **Prilikom kreiranja novog bota:**
   - `create_all` u `startup.py` će kreirati sve tabele (ako su modeli učitani)
   - `search_path` se automatski postavlja preko `connect_args` u `database.py`
   - Father registracija radi automatski

2. **Ručno proveriti:**
   - Da li `main.py` ima `CommandHandler("pomoc", cmd_help)`? ✅ već u `build_app()`
   - Da li su sve tabele kreirane u šemi bota?
   - Da li bot može da se poveže na Telegram API?

---

## Paralelni agenti — procedura

> Ovo je obavezan deo procesa za testiranje i development. Koristimo **4 agenta u paraleli** za efikasniji rad.

### Tokom testiranja

| Agent | Uloga | Output |
|-------|-------|--------|
| **Scribe** 📝 | Posmatra i beleži sve testove, probleme, rešenja | Ažurira `TestPlan_za_usluge/test-log.md` |
| **Bot Tester** 🤖 | Prati Telegram flow (korisnikove komande, bot odgovori, greške) | Spisak šta radi/ne radi |
| **API Monitor** 🔍 | Proverava father (8001) i godfather (8002) zdravlje i reportove | Status izveštaj |
| **DB Inspector** 🗄️ | Gleda bazu — upisi, tabele, search_path, greške | DB status izveštaj |

### Tokom developmenta

| Agent | Uloga | Output |
|-------|-------|--------|
| **Scribe** 📝 | Beleži izmene, odluke, ažurira checkliste | Ažurira dokumentaciju |
| **Implementer A** 🛠️ | Feature/popravka 1 | Kod + testovi |
| **Implementer B** 🛠️ | Feature/popravka 2 | Kod + testovi |
| **Implementer C** 🛠️ | Feature/popravka 3 (ako su nezavisne) | Kod + testovi |

### Pravila

1. **Scribe je uvek uključen** — bez njega nema dokumentacije
2. **Agenti ne smeju dirati iste fajlove** — inače rade sekvencijalno
3. **Svi agenti su nezavisni** — svaki ima svoj kontekst, ne nasleđuju moj
4. **Na kraju spojim nalaze** — Scribe dobija izveštaje od ostalih i ažurira log
