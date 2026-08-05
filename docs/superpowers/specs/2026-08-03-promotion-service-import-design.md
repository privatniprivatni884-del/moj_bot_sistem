# Ujedinjen /import sa promocijama i uslugama — Design

Datum: 2026-08-03

## Problem

1. Postojeći `/import` sistem (`src/handlers/bulk_import/`) pokriva samo **zaposlene i raspored**.
   Vlasnik ne može masovno da unese promocije ni usluge.
2. Promocije se trenutno unose isključivo kroz wizard (`/promocija`), po jedna — ne postoji
   bulk unos niti export postojećih.
3. Usluge se unose kroz `/dodaj_usluga`, po jedna — nema bulk unosa ni exporta.

## Cilj

Ujediniti postojeći `/import` meni da nudi 3 tipa (zaposleni, promocije, usluge). Za svaki
tip: template (CSV) koji vlasnik skine, popuni, pošalje nazad; bot parsira, validira sa
jasnim greškama, prikaže sažetak, upiše u DB uz ImportLog i undo. Dodati i export
postojećih promocija/usluga (isti format kao template) da se zatvori ciklus.

## Odluke iz brainstorminga (odgovori korisnika)

1. **Obim:** promocije + usluge (ne samo jedno).
2. **Pristup:** Pristup A — generalizovati postojeći `bulk_import` sistem na više entiteta.
3. **Ulaz:** ujedinjen `/import` meni (zaposleni / promocije / usluge), kao što već postoji
   za zaposlene.
4. **Format template-a:** CSV sa jasnim zaglavljem + PRVI red kao primer (komentar). Nula
   novih zavisnosti (bez openpyxl/XLSX).
5. **Promocije — kolone:** `title, start_date, end_date, discount_type, discount_value,
   services`. Usluge po **imenu**, zarezom u jednoj ćeliji (navodnici u CSV).
6. **Promocije — unos tipova i datuma:** srpski tipovi `procenat`/`iznos`/`cena` (i engleski
   kodovi `percent`/`amount`/`fixed_price` — oba se prihvate); datumi `DD.MM.YYYY`
   (i `YYYY-MM-DD` prihvaćen).
7. **Promocije — nepoznata usluga:** striktno — greška, odbija se CE0 fajl dok se ne popravi.
8. **Import ponašanje:** SAMO dodaj nove (nema merge/replace za promocije i usluge).
9. **Usluge — kolone:** `name, duration_minutes, price`. Duplikat po imenu → greška.
10. **Export:** i promocije i usluge — postojeće iz DB u istom formatu kao template.

## Rešenje

### 1. `/import` meni (3 tipa)

- `/import` prikazuje meni sa 3 opcije (callback `import_type_*`):
  - `import_type_employees` — postojeći tok (zaposleni i raspored).
  - `import_type_promotions` — novi tok.
  - `import_type_services` — novi tok.
  - plus postojeće `import_template_csv/json`, `import_help`.
- `context.user_data["_import_type"]` (čita ga `_dispatch_document`, default `"employees"`)
  dobija vrednost `"employees"` | `"promotions"` | `"services"`.
  **Napomena (otkriveno pri istraživanju): `_import_type` se trenutno NIGDE ne setuje** —
  dugmad u `/import` meniju ne postoje. Ovo se menja: svako dugme tipa postavlja
  `_import_type` i ODMAH šalje odgovarajući template (korisnička odluka: „dugme šalje
  template i postavlja tip").
- `_dispatch_document` već grana po `_import_type` — dodati grane za `promotions` i
  `services` pored postojećeg `appointments`.

### 1b. CSV parser — generalizacija (otkriveno pri istraživanju)

`src/services/importer/parse.py` `parse_csv` je trenutno čvrsto vezan za šemu zaposlenih
(hardkodovane kolone `name/telegram_id/phone/day/start_time/end_time/services`). Ne može
parsirati kolone promocija ni usluga. Rešenje (korisnička odluka: „generički parser +
per-tip validator"):

- `parse_csv(content) -> list[dict]` postaje GENERIČAN: vraća sirove kolone
  (`{kolona: vrednost}`) iz `csv.DictReader`, bez mapiranja u šemu.
- Svaki tip dobija svoj validator koji mapira generičke kolone u svoj model:
  `validate_employee_rows` (postojeća logika), `validate_promotion_rows`,
  `validate_service_rows`.
- Postojeći zaposleni tok se prebacuje na generički parser + svoj validator, uz isti
  ponašanje (nema regresije).

### 2. Template promocija (CSV + primer red)

```
title,start_date,end_date,discount_type,discount_value,services
PRIMER Letnja akcija,01.08.2026,31.08.2026,procenat,10,"Šišanje,Farbanje"
```

- `discount_type`: `procenat`|`iznos`|`cena` ili `percent`|`amount`|`fixed_price`
  (case-insensitive, trim). Nevalidan → greška sa porukom koje su vrednosti dozvoljene.
- `discount_value`: broj; za `cena`/`fixed_price` = nova cena, za `procenat` 0–100,
  za `iznos`/`amount` >= 0. Nevalidan → greška.
- `services`: imena usluga zarezom, trim; prazno → greška (mora bar jedna).
  Nepoznata usluga kod vlasnika → **greška, odbija ceo fajl**.
- `start_date <= end_date`; `start_date >= danas` po istom pravilu kao wizard (nije u
  prošlosti). Datum u prošlosti ili obrnuti period → greška.

### 3. Template usluga (CSV + primer red)

```
name,duration_minutes,price
PRIMER Šišanje,30,15
```

- `name`: ne-prazan, trim; duplikat imena u fajlu → greška; već postoji kod vlasnika → greška.
- `duration_minutes`: ceo broj > 0.
- `price`: broj >= 0; zarez decimala (`15,50`) prihvaćen (`,` → `.`).

### 4. Tok importa (isti obrazac kao zaposleni)

1. Vlasnik bira tip u `/import` meniju → dobija template (CSV, `_send_template_csv` za taj tip).
2. Popuni fajl, pošalje botu → `_dispatch_document` → `handle_import_file` grana po `_import_type`.
3. Parse (`parse_csv` postoji) → validate (nova `validate_promotion_rows` / `validate_service_rows`)
   sa detaljnim greškama: `Red X: kolona "Y" = "Z" — poruka`.
4. Ako ima grešaka → lista grešaka, fajl se odbija.
5. Ako je validno → sažetak (`Promocija: N, Usluga: M`) + potvrda „Dodaj" / „Otkazi"
   (NEMA merge/replace za promocije/usluge).
6. Potvrda → upis u DB (Promotion + PromotionService / Service) → ImportLog → undo.

### 5. Export

- `/export` meni: postojeći `export_employees` + `export_promotions.csv` +
  `export_services.csv` (ili `export <tip>` argument kao sada). Isti format kao template.
- Promocije export: title, period (DD.MM.YYYY), discount_type (srpski naziv), value,
  services (imena zarezom, CSV-quoted).
- Usluge export: name, duration_minutes, price.

### 5b. `/obrisi_promociju` komanda (otkriveno: ne postoji brisanje promocija)

- `Promotion` model nema komandu za brisanje — postoji samo kreiranje (wizard/import).
  Dodati `/obrisi_promociju` (kao postojeće `/obrisi_usluga`):
  - Bez argumenta → lista aktivnih promocija sa ID-evima (inline dugmad ili tekst), vlasnik
    bira.
  - Sa ID-em → briše `Promotion` + `PromotionService` redove, potvrda poruka.
  - Owner-gated (`@require_owner` ili postojeći pattern).
- Pokriva i ručne greške i zaokružuje „Samo dodaj" import (nema merge/replace).
- Testovi: non-owner, bez ID-a (lista), sa ID-em (brisanje + kaskada usluga), nepostojeći ID.

### 6. Arhitektura

- `src/handlers/bulk_import/`:
  - `promotions.py` (novo): `validate_promotion_rows`, `import_promotion_rows` (upis +
    ImportLog), template/export builder za promocije.
  - `services.py` (novo): `validate_service_rows`, `import_service_rows`, template/export
    builder za usluge.
  - `__init__.py`: proširiti `/import` meni, `handle_import_file` (grane), `cmd_export`
    (grane), `handle_import_callback` (potvrda bez merge/replace za nove tipove).
  - `templates.py`: dodati template buildere za promocije/usluge.
- Modeli `Promotion`, `PromotionService`, `Service` već postoje — bez izmena modela.
- ImportLog (`src/models/child.py`) već ima `imported_services` (int) i `imported_employee_ids`,
  `imported_schedule_ids` (Text za undo). Za undo promocija i usluga DODATI kolone:
  - `imported_promotions` (Integer, default 0)
  - `imported_promotion_ids` (Text, default "")
  - `imported_service_ids` (Text, default "")
  Ovo zahteva Alembic migraciju (dodatna kolona na postojećoj tabeli `import_logs`).
  `imported_services` (int) se koristi i za broj usluga iz importa usluga (semantika
  ne menja — i dalje broji usluge; za zaposlene tok ostaje veza employee-service).

### 7. Testiranje

- Parse/validate promocija: tipovi (srpski/engleski, case), vrednost (procenat 0–100,
  iznos/cena), datumi (oba formata, prošlost, obrnuti period), usluge (zarez, navodnici,
  nepoznata → odbijanje).
- Parse/validate usluga: ime (prazno, duplikat, postoji), trajanje, cena (zarez decimala).
- E2E tok: template → fajl → sažetak → „Dodaj" → DB upis + ImportLog → undo.
- Export: format odgovara template-u; prazan skup → poruka.

## Napomene

- Postojeći tok zaposlenih NIJE menjan u ponašanju — samo je proširen meni, dispatch i
  parser (generički + per-tip validator, bez regresije).
- Zarez u `services` ćeliji CSV se piše u navodnicima (`"Šišanje,Farbanje"`) — `csv.DictReader`
  to već podržava; generički parser ga prosleđuje validatoru koji razbija po zarezu.
- Nema novih Python zavisnosti.
- `_import_type` se sada eksplicitno postavlja klikom na dugme tipa u `/import` meniju.
- `/obrisi_promociju` je dodata komanda (nije bila deo prvobitnog obima, dodata iz
  istraživanja).
