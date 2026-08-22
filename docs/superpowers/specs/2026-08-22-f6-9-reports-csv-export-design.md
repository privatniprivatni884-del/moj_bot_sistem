# Dizajn: F6-9 — Izvoz izveštaja kao fajl (CSV)

**Datum:** 2026-08-22
**Status:** Realizovano (2026-08-22, grana `feat/f6-9-reports-csv`)
**Povezano:** backlog F6-9; chunking `fd01954`; `/reports` handler `src/godfather/telegram/handlers.py:129`

## 1. Problem

`/reports` ispisuje do 100 SystemReport redova u chat poruci; kod većeg broja redova poruka
se seče na više delova (chunking 3900 znakova). Za pregled većih količina podataka bolje je
preuzeti fajl nego listati u četu.

## 2. Rešenje

### 2.1 Sintaksa i tok

- `/reports` / `/reports <dana>` — tekstualni prikaz kao do sada (limit 100 redova)
- `/reports <dana> csv` i `/reports csv` — direktno šalje CSV fajl (`send_document`);
  bez broja dana važi podrazumevano 30 (isto kao tekstualni režim)
- **Parsiranje argumenata:** iz args se izdvoji reč `csv` (bilo koja pozicija); preostali
  argumenti — **tačno 0 ili 1**, i mora biti ceo broj; više argumenata ili ne-broj →
  postojeća poruka "Neispravan broj dana. Koristi: /reports <broj>"
- Tekstualni prikaz sa **više od 20 redova** → ispod poruke inline dugme
  `📄 Preuzmi CSV` (callback_data `rep_csv:<dana>`); callback ponovo izvršava isti upit
  (read-only, idempotentno, bez keširanja stanja) i šalje fajl

### 2.2 CSV sadržaj

- Kolone: `report_date, father_id, total_bots, active_bots, total_appointments, total_revenue, total_clients`
- Limit upita za CSV: **1000** redova (tekstualni prikaz ostaje na 100)
- Ime fajla: `reports_<dana>d_<YYYYMMDD>.csv`
- Enkodiranje: `build_reports_csv` vraća string koji **počinje `\ufeff`** (BOM); sender ga
  šalje kao `.encode("utf-8")` (precedent: `booking_notifications.py:81`) — BOM bajtovi
  `b"\xef\xbb\xbf"` na početku fajla (Excel kompatibilnost bez dvostrukog enkodiranja)
- CSV pisanje standardnim `csv` modulom (`csv.writer` — escaping zareza/navodnika u vrednostima)

### 2.3 Komponente

- **Novi modul `src/godfather/telegram/reports_csv.py`:**
  - `build_reports_csv(reports: list[dict]) -> str` — čista funkcija (zaglavlje + redovi + BOM)
  - `async send_reports_csv(update, db_cfg, days)` — upit (limit 1000) + `send_document` sa InputFile
- **`handlers.py`:**
  - `cmd_reports`: parsira opcionu reč `csv` (bilo koja pozicija argumenta), grananje tekst vs fajl;
    kod >20 redova dodaje `reply_markup` sa dugmetom
  - novi callback handler `cb_reports_csv` (pattern `^rep_csv:(\d+)$`) — poziva `send_reports_csv`
  - help tekst: `/reports [dana] [csv]`
- Registracija novog callback handlera: `src/godfather/telegram/__init__.py::register_handlers`
  (pored postojećih `CallbackQueryHandler`-a za pagination i gap_*)

### 2.4 Podaci

Izvor: tabela `system_reports` (model `SystemReport`, `src/models/godfather.py:24`) — polja
`report_date, father_id, total_bots, active_bots, total_appointments, total_revenue, total_clients`.
Polje `trends` (slobodan tekst) NE ide u CSV (nije tabelarno).

## 3. Testiranje

- `build_reports_csv`: zaglavlja tačna; escaping vrednosti sa zapetom/navodnikom; BOM na početku;
  prazan set → samo zaglavlje
- `cmd_reports`: csv flag šalje dokument; bez flaga šalje tekst; >20 redova → `reply_markup`
  sadrži callback dugme; ≤20 redova → bez dugmeta; neispravan dan → ista greška kao do sada
- `cb_reports_csv`: šalje dokument sa očekivanim imenom
- Obrazac: postojeći `tests/unit/test_godfather_telegram_handlers.py` (mock update/context,
  async testovi, `asyncio_mode=auto`)

## 4. Van opsega

- PDF export; download endpoint na web UI; auto-email slanje
- Export drugih izveštaja (`/analytics`, `/features`) — može kasnije istim obrascem ako zatreba
