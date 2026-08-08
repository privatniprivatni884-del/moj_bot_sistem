# Dizajn sistema — vlasnički pregled

> Dokument za vlasnika: kako sistem funkcioniše, koje su ključne odluke donete
> i šta je trenutno urađeno. Tehnički detalji i specifikacije su u
> `docs/plans/` i `docs/superpowers/`. Komande i meniji su zasebno u
> `docs/vlasnik-komande.md`.

## 1. Vizija

Jedan sistem koji vodi **mnogo Telegram botova** za male biznise (frizeri,
zubari, masaže...). Svaki biznis ima svoj child bot sa uslugama, zaposlenima,
rasporedom, terminima i klijentima — a ti sve botove vidiš iz jednog globalnog
bota (godfather) i jednog pozadinskog servisa (father).

## 2. Tri nivoa

| Nivo | Uloga | Komunikacija |
|------|-------|--------------|
| **Child** | Bot jednog biznisa — komuniciraju vlasnik, zaposleni i klijenti | Telegram + događaji ka father-u |
| **Father** | Centar: registruje botove, prima događaje, pravi izveštaje, odgovara na pitanja koja bot ne zna, prati "tihe" botove | Web API (port 8001) |
| **Godfather** | Globalni bot + dashboard: statistika svih botova, feature request-ovi, šabloni, upravljanje father-ima | Web API (8002) + Telegram bot |

**Father i godfather** rade stalno na računaru (systemd servisi). **Child bot** se
pokreće po biznisu (`create_bot.sh` + systemd template).

## 3. Ključne dizajn odluke

### 3.1 Jedna baza, šema po botu
Svaki child bot ima **svoju šemu** u PostgreSQL-u (usluge, zaposleni, termini
biznisa A se ne mešaju sa biznisom B). Father i godfather imaju svoje šeme
(`father`, `godfather`). Uz 1000 botova svako skalira nezavisno.

### 3.2 Hibridna komunikacija child ↔ father (ne ide sve kroz LLM)
- **Strukturirani događaji** (termin zakazan, otkazan, zaposleni aktiviran...) idu
  kao event-ovi ka father-u — pouzdano, redosledno, **bez LLM-a**.
- **LLM se koristi samo kad treba** — kad klijent postavi pitanje koje bot ne
  zna (fallback). Sve ostalo je deterministički kod.

### 3.3 Q&A loop za vlasnika (Faza C)
Kad klijent pita nešto što bot ne zna, father **eskalira pitanje tebi** (grupiše
ista pitanja, ne zasipa). Odgovoriš jednim klikom (reply sesija 10 min). Pitanja
se uče i bot sledeći put odgovara sam iz "znanja" (KB) — bez tvog učešća.
- **Quiet hours** (22–9 UTC): pitanja ti se ne šalju noću, stižu ujutro.
- **Anti-spam**: max 3 eskalacije po klijentu dnevno, max 5 otvorenih pitanja po botu.

### 3.4 Izveštaji
- **Dnevni** — child šalje father-u (termini, novi klijenti, prihod, no-shows).
- **Mesečni** — father agregira i šalje vlasniku biznisa na Telegram.
- **Per-bot klijentske metrike** — `/api/client-metrics`: koliko klijenata je
  imalo zakazane usluge i koliko je otkazalo, po botu, uniformno za sve delatnosti.

### 3.5 Bezbednost
- **Tokeni se šifruju** (BOT_MASTER_KEY); u config-u nema čistih tokena.
- **Auth na svim API rutama** (X-API-Key / HMAC), zaštita od neovlašćenog pristupa.
- **Per-bot circuit breaker i rate limit** na fallback-u — jedan problematičan bot
  ne ruši sistem.

### 3.6 Pouzdanost
- Event-ovi se **ne gube**: child čuva red + ponavlja slanje; father deduplikuje
  (UNIQUE bot_id + event_key).
- **Backup**: noćni dump baze, rotacija 14 dana, skripta za restauraciju.
- **Health check**: father/godfather imaju `/health`, `scripts/check_system.sh`
  proverava sve (baza, botovi, UI).

## 4. Stanje faza (spec `docs/plans/2026-08-06-hibrid-komunikacija-child-father.md`)

| Faza | Sadržaj | Status |
|------|---------|--------|
| A | Hibridna detekcija: event log, vodostaji, red + retry | ✅ |
| B | Fallback hardening: auth, circuit breaker, rate limit, LLM budžet, razrešenje duplog odgovora | ✅ |
| C | Q&A loop: eskalacija, reply sesija, KB, quiet hours, podsetnik | ✅ |
| D | Izveštaji: dnevni/mesečni pregled, client metrics | ⏳ delom (client-metrics urađen; dnevni pregled pitanja, metrike u mesečnom izveštaju, client_visit — u backlog-u) |
| E | Konsolidacija: uklanjanje starog koda, verifikacija auth na svim rutama | ⬜ u backlog-u |

## 5. Trenutno urađeno (pregled)

- Kompletno zakazivanje (usluge, zaposleni, lokacije, raspored, termini, promocije).
- Import/export podataka (CSV/JSON), istorija i poništavanje importa.
- Klijenti (istorija, pretraga, blokade), obaveštavanje klijenata.
- Izveštaji (dnevni, mesečni, klijentske metrike po botu).
- Q&A eskalacija vlasniku (Faza C).
- Godfather: dashboard, father-i, feature request-ovi, šabloni, propagacija.
- Testovi: ~1700, pokrivenost ~93%, kućni red (house rules) + health-score gate.

## 6. Šta je u backlog-u (na čekanju)

- **Faza D nastavak:** dnevni pregled pitanja klijenata, client metrics u mesečni
  izveštaj, `client_visit` metrika.
- **Faza E:** uklanjanje starog/mrtvog koda, auth verifikacija.
- **Produkcijska spremnost:** jedinstvene migracije baze, systemd za sve nivoe,
  CI, monitoring/alerting, TLS, ops dokumentacija.
