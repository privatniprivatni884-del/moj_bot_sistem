# Bulk Import / Export — Design Spec

## Motivation

Vlasnik treba da može masovno da uveze zaposlene, njihov raspored i usluge,
kao i da izveze postojeće podatke. Dosad je svaki zaposleni morao da se
dodaje ručno putem `/dodaj_zaposlenog`, a raspored kroz `/raspored_zaposlenog`.

Ovaj spec dodaje kompletan import/export sistem.

## Komande

| Komanda | Opis |
|---------|------|
| `/import` | Započinje import — bot šalje uputstvo i dugmad za template |
| `/export [csv\|json]` | Export svih zaposlenih + rasporeda (podrazumevani format: csv) |
| `/template_csv` | Šalje `.csv` template fajl sa zaglavljima i primerom |
| `/template_json` | Šalje `.json` template fajl sa strukturom i primerom |
| `/import_log` | Pregled istorije importa |

## Arhitektura

```
src/handlers/bulk_import.py      → command handleri + file handler
src/services/importer.py         → parsiranje, validacija, import u DB
src/models/child.py              → ImportLog model
```

### Import flow

```
/import
  │
  ├─ Bot odgovara:
  │   "📥 Import zaposlenih i rasporeda
  │
  │   Pošalji mi CSV ili JSON fajl sa podacima.
  │   Ako nemaš fajl, klikni dugme ispod da dobiješ template."
  │
  │   [📋 CSV Template] [📋 JSON Template] [📖 Uputstvo]
  │
  ├─ Vlasnik šalje fajl → bot parsira
  │   ├─ Ako CSV → csv_parser
  │   └─ Ako JSON → json_parser
  │
  ├─ Validacija → sakupi SVE greške odjednom
  │   ├─ Ako grešaka → prikaži tabelu grešaka, kraj
  │   └─ Ako OK → prikaži preview:
  │       "✅ Spremno za import:
  │        • Zaposlenih: 3
  │        • Radnih dana: 12
  │        • Veza sa uslugama: 5
  │
  │        Način: [Merge / Replace]
  │        Režim: [Strict / Lenient]
  │
  │        [✅ Potvrdi] [❌ Otkaži]"
  │
  └─ Vlasnik potvrdi → commit u DB → zapis u ImportLog
```

### Merge vs Replace

- **Merge** (default) — dodaje nove zaposlene, preskače postojeće
  - Duplikat detekcija redom: prvo po `telegram_id` (ako match → preskoči), onda po `name` (ako match i nema telegram_id → preskoči)
  - Ako postoji po imenu ali ima drugačiji `telegram_id` → smatra se novim zaposlenim
- **Replace** — briše **sve** postojeće zaposlene (soft delete: `is_active = False`) pre importa

Pitanje se postavlja na preview ekranu pre potvrde.

### Strict vs Lenient

- **Strict** (default) — ako i jedna greška → ništa se ne importuje, vlasnik mora da popravi fajl
- **Lenient** — dobri redovi se importuju, loši preskaču; na kraju:
  "Uvezeno 3 od 5 zaposlenih. Preskočeno 2 (vidi log)."

Režim se bira na preview ekranu pre potvrde.

### Undo / Poništi import

Ako je import prošao, vlasnik može da ga poništi:
`/ponisti_import <id>`

- Vraća tačno ono što je taj import doneo:
  - Merge: briše dodate zaposlene, rasporede, veze
  - Replace: vraća obrisane zaposlene iz arhive (soft delete)
- ImportLog se označava kao `reverted`

## Podržani entiteti

Import fajl može da sadrži:
1. **Zaposlene** (obavezno) — name, telegram_id, phone
2. **Raspored** (opciono) — day, start_time, end_time
3. **Usluge koje zaposleni pruža** (opciono) — services lista

### CSV format

```
name,telegram_id,phone,day,start_time,end_time,services
Marko,,,0,09:00,17:00,šišanje,farbanje
Marko,,,1,09:00,17:00,šišanje,farbanje
Jelena,123456789,,2,10:00,18:00,šišanje
```

- Jedan red = jedan dan za jednog zaposlenog
- `day`: 0=ponedeljak … 6=nedelja
- `services`: opciono, comma-separated, prazno = sve usluge
- `telegram_id` i `phone`: opcioni, prazno = nema
- Isti `name` u više redova = isti zaposleni, više dana

### JSON format

```json
[
  {
    "name": "Marko",
    "telegram_id": null,
    "phone": "",
    "services": ["šišanje", "farbanje"],
    "schedule": [
      { "day": 0, "start_time": "09:00", "end_time": "17:00" },
      { "day": 1, "start_time": "09:00", "end_time": "17:00" }
    ]
  }
]
```

- `services`: opciono, null ili prazno = sve usluge
- `schedule`: opciono, null ili prazno = samo zaposleni bez rasporeda

## Validacija

Svaka greška sadrži:
- `row` / `index` — broj reda (CSV) ili indeks (JSON)
- `field` — naziv polja
- `value` — vrednost koja je problematična
- `message` — opis na srpskom
- `hint` — predlog za ispravku (opciono)

### Pravila validacije

| Polje | Pravilo | Greška |
|-------|---------|--------|
| `name` | Obavezno, 1-255 karaktera | "Ime je obavezno" |
| `telegram_id` | Ako nije prazno, mora biti broj | "Telegram ID mora biti broj" |
| `day` | Integer 0-6 | "Dan mora biti broj 0-6 (0=ponedeljak)" |
| `start_time` | Format HH:MM, 00:00-23:59 | "Početno vreme mora biti HH:MM (00:00-23:59)" |
| `end_time` | Format HH:MM, > start_time | "Krajnje vreme mora biti posle početnog" |
| `services` | Ako nije prazno, moraju postojati u Service tabeli | "Usluga 'masaza' ne postoji u ponudi" |

## Export format

```
/export csv
/export json
```

- Exportuje sve **aktivne** zaposlene sa rasporedom i uslugama
- Isti format kao template (da vlasnik može da uredi pa importuje nazad)
- CSV: jedan red po danu
- JSON: jedan objekat po zaposlenom

## Data model

```python
class ImportLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "import_logs"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), default="")
    format: Mapped[str] = mapped_column(String(10), default="csv")
    mode: Mapped[str] = mapped_column(String(20), default="merge")    # merge / replace
    strict_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="pending") # pending / completed / failed / reverted
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported_employees: Mapped[int] = mapped_column(Integer, default=0)
    imported_schedules: Mapped[int] = mapped_column(Integer, default=0)
    imported_services: Mapped[int] = mapped_column(Integer, default=0)
    imported_employee_ids: Mapped[str] = mapped_column(Text, default="")  # JSON niz employee_id za pouzdan undo
    imported_schedule_ids: Mapped[str] = mapped_column(Text, default="")  # JSON niz schedule_id za pouzdan undo
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    errors_json: Mapped[str] = mapped_column(Text, default="")
    reverted_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
```

## Template dugmad na `/import`

Pored poruke sa uputstvom, bot šalje inline keyboard:

```
[📋 CSV Template] [📋 JSON Template] [📖 Uputstvo]
```

- **CSV Template** → šalje `.csv` fajl sa zaglavljima i 2 primera reda
- **JSON Template** → šalje `.json` fajl sa 2 primera objekta
- **Uputstvo** → kratka poruka:
  "1. Otvorite template u Excel-u / editoru
   2. Popunite podatke (jedan red po danu po zaposlenom)
   3. Pošaljite fajl nazad botu"

## Undo / Poništi import

```
/ponisti_import <id>
```

- Prvo prikaže detalje: "Import #3 — 5 zaposlenih, 12 radnih dana (Merge, 2026-07-22)"
- Traži potvrdu: "Želiš li da poništiš ovaj import?"
  [✅ Da, poništi] [❌ Ne]
- Merge: briše zaposlene čiji su ID u `imported_employee_ids` (i njihove schedule/employee_service)
- Replace: setuje `is_active = True` nazad za obrisane zaposlene iz `imported_employee_ids`
- ImportLog.status → `reverted`, upisuje `reverted_at`
- Poruka: "Import #3 poništen. Vraćeno 5 zaposlenih i 12 radnih dana."

## Ograničenja

- Import radi samo za vlasnika
- Maksimalna veličina fajla: 10MB (Telegram limit)
- CSV delimiter: `,` (zarez), pod navodnicima ako vrednost sadrži zarez
- UTF-8 encoding
- ImportLog se čuva zauvek (ne briše se)
- Undo radi samo za poslednji import po tipu (ako je bilo više importa posle, undo jednog može da bude nedosledan)
- Undo koristi `imported_employee_ids` i `imported_schedule_ids` iz ImportLog za pouzdano brisanje/vraćanje

## Testiranje

### test_importer.py

| Test | Opis |
|------|------|
| `test_parse_csv_valid` | Parsira validan CSV i vraća listu zaposlenih |
| `test_parse_csv_missing_name` | Detektuje red bez imena |
| `test_parse_csv_invalid_day` | Dan van opsega 0-6 |
| `test_parse_csv_invalid_time` | Nevalidan HH:MM format |
| `test_parse_csv_end_before_start` | Krajnje vreme pre početnog |
| `test_parse_csv_unknown_service` | Usluga koja ne postoji |
| `test_parse_csv_mixed_errors` | Više grešaka u istom fajlu — vrati sve |
| `test_parse_json_valid` | Parsira validan JSON |
| `test_parse_json_invalid_structure` | JSON nije niz |
| `test_parse_json_missing_required` | JSON objekat bez imena |
| `test_merge_preserves_existing` | Merge ne dira postojeće zaposlene |
| `test_merge_skips_duplicate_telegram_id` | Ne dodaje duplikat po telegram_id |
| `test_replace_removes_all_before_import` | Replace briše sve pa uvozi |
| `test_import_strict_aborts_on_any_error` | Strict — ništa se ne importuje |
| `test_import_lenient_skips_bad_rows` | Lenient — uvozi dobre, preskače loše |
| `test_undo_merge_removes_added` | Undo merge briše samo dodate |
| `test_undo_replace_restores_deleted` | Undo replace vraća obrisane |

### test_bulk_import.py

| Test | Opis |
|------|------|
| `test_import_command_rejects_non_owner` | Samo vlasnik |
| `test_import_shows_instructions` | `/import` šalje uputstvo |
| `test_import_template_csv_sends_file` | `/template_csv` šalje fajl |
| `test_import_template_json_sends_file` | `/template_json` šalje fajl |
| `test_import_export_csv` | `/export csv` šalje CSV fajl |
| `test_import_export_json` | `/export json` šalje JSON fajl |
| `test_import_file_handler_parses_csv` | File handler parsira CSV fajl |
| `test_import_file_handler_parses_json` | File handler parsira JSON fajl |
| `test_import_file_rejects_bad_format` | Odbija nepodržan format |
| `test_import_undo_command` | `/ponisti_import` flow |
| `test_import_log_shows_history` | `/import_log` prikazuje listu |
