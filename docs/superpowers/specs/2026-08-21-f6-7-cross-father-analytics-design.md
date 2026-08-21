# Dizajn: F6-7 Cross-Father analitika po kategoriji + predlozi

Datum: 2026-08-21
Status: Odobren (brainstorming sesija sa vlasnikom)

## Cilj

Vlasnik na jednom mestu vidi šta traže child botovi **po kategoriji (template-u)** preko
svih father-a — npr. "3 od 4 frizer-bota traži masažu" — i dobija konkretne predloge
tipa "Dodaj masažu u template frizer". Bez LLM-a (B2 i dalje isključen).

## Postojeće stanje (šta je već urađeno, ~40%)

- Godfather već centralno poseduje sve feature zahteve: tabela
  `feature_request_logs` (GODFATHER_SCHEMA) — `father_bot_id`, `child_bot_id`,
  `request_type`, `description`, `is_implemented`.
- Forward putanja radi: father `forward_pending_feature_requests()`
  (`src/services/godfather_forwarder.py`) → POST `/api/feature-request`
  (`src/godfather/routes/settings.py:24`) → insert u `FeatureRequestLog`;
  fallback direktni DB insert (`_insert_feature_request_db`).
- Prikaz postojećih zahteva: `/features` stranica (`web_ui.py:110`,
  `features.html`) + `get_all_features()` / `get_pending_feature_requests()`.
- Kategorija danas postoji samo implicitno: prefiks `child_bot_id`
  (`frizer-e276ed25` → `frizer`) i `BotRegistry.template` na father strani.

## Odluke (potvrđene sa vlasnikom)

1. **Izvor kategorije:** nova kolona `template` u `feature_request_logs`;
   puni se pri forward-u iz `BotRegistry.template`; stari redovi se backfill-uju
   iz prefiksa `child_bot_id`.
2. **Predlozi:** heuristika sa pragom — ako **≥50%** botova istog template-a
   traži isti `request_type` (među neimplementovanim), generiše se kartica
   "Dodaj X u template Y". Računa se u letu, bez nove tabele i bez cron-a.
3. **Prikaz:** nova sekcija **"Po kategorijama"** na postojećoj `/features`
   stranici. Bez novih menija ili ruta.

## Arhitektura

### 1. Migracija (alembic, jedna revizija)

- Dodati kolonu `template String(255) NOT NULL DEFAULT ''` u
  `feature_request_logs` (GODFATHER_SCHEMA).
- Backfill u istoj migraciji (PostgreSQL):
  `UPDATE godfather.feature_request_logs SET template = split_part(child_bot_id, '-', 1)`
  (SQLite varijanta za dev/test: `substr(child_bot_id, 1, instr(child_bot_id, '-') - 1)`
  uz čuvanje redova bez '-').
- Downgrade: `DROP COLUMN template` — gubitak podataka je prihvatljiv jer je
  vrednost izvodljiva iz prefiksa `child_bot_id`.
- Model `FeatureRequestLog` (`src/models/godfather.py`) dobija polje
  `template: Mapped[str] = mapped_column(String(255), default="")`.

### 2. Forward putanja (father strana)

- `forward_pending_feature_requests()` dopuniti payload sa
  `"template": <BotRegistry.template za fr.child_bot_id>` (jedan batch lookup
  nad `BotRegistry` na početku petlje; fallback `""` ako bot nije u registru).
- `_insert_feature_request_db` (fallback direktan DB insert) prosleđuje isto polje.
- Napomena: poznati dead-code bug u `results.append(...)` bloku (analiza 5.1)
  NIJE deo ovog opsega — ne dira se.

### 3. Receive ruta (godfather strana)

- `receive_feature_request()`: očitati opciono `template` iz payload-a
  (`data.get("template", "").strip()`); ako prazno → fallback prefiks
  `child_bot_id` pre prvog `-`; snimiti u novi red.

### 4. Agregacija (`src/godfather/services.py`)

Nova funkcija `get_cross_category_analytics(db_cfg) -> dict`:

```sql
-- numerator (po template+request_type, neimplementovano):
SELECT template, request_type,
       COUNT(DISTINCT child_bot_id) AS bots_requesting,
       MAX(description) AS sample_description
FROM feature_request_logs
WHERE is_implemented = false AND template <> ''
GROUP BY template, request_type;

-- denominator (po template, svi redovi — "bot koji je ikad tražio"):
SELECT template, COUNT(DISTINCT child_bot_id) AS bots_total
FROM feature_request_logs
WHERE template <> ''
GROUP BY template;
```

- Poređenje: `bots_requesting / bots_total >= 0.5` → predlog.
- Prazan `template` grupiše se kao "Nepoznata kategorija" u prikazu, ali se
  **isključuje** iz predloga i procentenata.
- **Pretpostavka (proveriti u planu):** `request_type` vrednosti su
  kod-generisane konstante (npr. `content_gap`), normalizovane na izvoru —
  ne slobodan tekst. GROUP BY dakle ne traži dodatnu normalizaciju u V1.
  Plan mora grep-om potvrditi da su producenti `request_type` konstante.
- **Vremenski prozor: sve (svesna odluka).** Bez filtera po datumu — zahtev
  ostaje "važeći" dok se ne označi `is_implemented = true` (tada ispada iz
  numeratora i predlog automatski nestaje). Za trenutne volumene podataka
  filter nije potreban.
- Rezultat: `{"categories": [{template, requests: [{request_type, bots, total, pct}],
  total_bots}], "suggestions": [{template, request_type, bots, total}]}`.

### 5. UI (`features.html` + `web_ui.py`)

- `features_list` handler poziva i `get_cross_category_analytics()` i šalje
  rezultat u kontekst.
- Sekcija "Po kategorijama" iznad postojeće liste:
  - kartice predloga ("➕ Dodaj *masažu* u template *frizer*" — 3/4 bota),
  - zatim po template-u blok sa top zahtevima sortiranom po broju botova,
    prikaz "X od Y botova (Z%)".
- **Prazan state:** ako nema ni jedne kategorije sa podacima, sekcija se
  potpuno sakriva (bez praznog okvira).
- **House-rules / check_labels:** novi UI elementi (naslov sekcije, tekst
  kartica) moraju proći `scripts/check_labels.py` i house-rules suite — ako
  novi interaktivni elementi uvode labele, registruju se u house-rules
  fajlovima u istom commit-u.

### Svesno ograničenje V1

Denominator su samo botovi koji su ikad poslali bar jedan feature zahtev
(godfather nema evidenciju SVIH botova po template-u). Procenti mogu biti
preterani ako veliki deo botova nikad ništa nije tražio. Zato UI prikazuje
apsolutne brojeve uz procenat. Tačni denominatori (per-template ukupnosti preko
SystemReport v2) idu u backlog kao zasebna buduća stavka.

## Testiranje

- Unit: agregacija + prag (granica tačno 50% okida predlog), isključenje praznog
  template-a, sortiranje.
- Migracija: backfill uporediti na fixture redovima (sa '-' i bez '-' u ID-ju).
- Forwarder: payload sadrži `template` (mock `post_feature_request`).
- Receive ruta: čuva `template` iz payload-a; fallback na prefiks kad fali.
- UI smoke: render `features.html` sa fixture kategorijama (uključujući prazan
  template → "Nepoznata kategorija") i prazan state (sekcija sakrivena).
- Verifikacija: `scripts/check_labels.py` exit 0 i house-rules suite zeleno
  (usklađeno sa novim CI step-om iz f3f5988).

## Van opsega

- LLM bilo koje vrste (B2 odluka kasnije).
- SystemReport promene / tačni denominatori (backlog stavka).
- Content-gap pipeline (radi nezavisno, ne dira se).
- Dead-code fix u `godfather_forwarder.py` results bloku (poseban cleanup).
- Raspodela po father-ima unutar kategorije (YAGNI odluka, 2026-08-21:
  samo ukupno po kategoriji; raspad kasnije ako zatreba).
- Normalizacija `request_type` vrednosti (van opsega ako se potvrdi da su
  konstante na izvoru).
