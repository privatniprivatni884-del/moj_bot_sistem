# Settings Wizard + Import Termina — Design Spec

> Datum: 2026-07-24
> Status: Draft
> Zavisnosti: AICrew (postoji), Guidance sistem (postoji), Onboarding wizard (delimično)
> Dizajnirano kroz: brainstorming sesiju

---

## 1. Arhitektura i tok podataka

### High-level flow

```
Vlasnik piše Child bot-u
  │
  ├─ guidance_text_handler (postoji)
  │
  ├─ Ako guidance nije aktivan i poruka nije komanda
  │   └─ Pošalji Father AICrew-u na analizu
  │
  ├─ Father AICrew prima:
  │   ├─ Poruka vlasnika
  │   ├─ Child bot ID
  │   ├─ Live query child-ove PostgreSQL šeme
  │   │   ├─ Usluge (Service)
  │   │   ├─ Zaposleni (Employee + EmployeeSchedule)
  │   │   ├─ Termini (Appointment)
  │   │   ├─ Radno vreme (Schedule)
  │   │   ├─ Lokacije (Location)
  │   │   ├─ Neponuđeni zahtevi (UnmetDemand)
  │   │   └─ Blokirani (Blacklist)
  │   └─ Context sesije (delta)
  │
  ├─ AICrew analizira i vraća:
  │   { action: str, message: str, suggested_step: str|None }
  │
  └─ Child izvršava:
      ├─ "odgovor" / "answer" → samo pošalji message
      ├─ "vodič" / "guidance" → pokreni suggested_step (wizard)
      ├─ "izvrši" / "execute" → pokreni sistemsku komandu (dodaj/izmeni/obriši)
      └─ "meni" / "menu" → prikaži meni sa opcijama
```

### Ključna pravila

1. **AICrew nikad ne dira DB direktno** — samo vrati akciju, Child izvršava
2. **Delta context** — u okviru iste sesije šaljemo samo promene, ne ceo state
3. **Cache invalidacija** — posle svake izvršene akcije osvežava se context
4. **Rate limiting** — max 5 LLM poziva po sesiji, onda predefinisani odgovori
5. **Fallback** — kad Groq API ne radi, child koristi predefinisani guidance meni
6. **Asinhrono izvršavanje** — "izvrši" akciju obrađuje Child handler, ne AICrew

### Mehanizam pristupa child šemi

Father koristi isti PostgreSQL server, menja `search_path` na child-ovu šemu:

```python
async with get_sessionmaker_for_schema(cfg, f"child_{child_bot_id}")() as session:
    services = await session.execute(select(Service).where(Service.is_active))
    # ... ostali upiti
```

Ovaj mehanizam već postoji u `database.py` (`get_sessionmaker_for_schema`).

### Context koji AICrew dobija (dinamički generisan)

```
Bot: "frizer-e276ed25"
Vlasnik: "Salon Ana" (telegram_id: 5718409587)
Usluge: Šišanje (30min, 800rsd), Farbanje (90min, 2500rsd), Pranje (20min, 500rsd)
Zaposleni: Marko (pon-sub), Jelena (pon-pet)
Radno vreme: pon-pet 09-17, sub 09-14
Lokacije: Centar (Kneza Miloša 10)
Današnji termini: 3 (2 slobodna)
Neponuđeni zahtevi: masaža (3 puta), subota (2 puta)
```

---

## 2. Guidance sesije — proširenje

### Postojeće stanje

- `src/services/guidance.py` — `GuidanceSession(role, flow, step, data)`
- `src/handlers/guidance_owner.py` — vlasnički wizard: `add_service` → `ask_employees` → `add_employee` → `set_hours` → `ask_locations` → `done`
- `guidance_text_handler` — hvata sav non-command text
- Menu handleri su pre guidance handlera (već rešeno)

### Novi guidance flow: `"help"`

Za razliku od `"wizard"` (striktan korak-po-korak), `"help"` je LLM-pokrenut slobodan dijalog.

| Flow | Namena | Vodi |
|------|--------|------|
| `wizard` | Striktno podešavanje | Predefinisani koraci |
| `help` | Slobodna pomoć | AICrew odlučuje sledeći korak |

### Podržane akcije

| Ključ (en) | Srpski | Značenje | Parametri |
|-----------|--------|----------|-----------|
| `answer` | `odgovor` | Samo pošalji tekst | `message` |
| `guidance` | `vodič` | Pokreni wizard korak | `suggested_step`, `message` |
| `execute` | `izvrši` | Izvrši sistemsku komandu | `command`, `params`, `message` |
| `menu` | `meni` | Prikaži meni | `options`, `message` |

### Guidance session životni ciklus

```
[IDLE] → vlasnik pošalje poruku
  → start_guidance(context, "owner", "help", "listening")
  → AICrew obradi → vrati akciju
  → Child izvrši
  → Ako akcija = "guidance" → prelazi u "wizard" flow
  → Ako akcija = "answer" → ostaje u "help" flow
  → Ako vlasnik pošalje "gotovo" ili "zatvori" → end_guidance()
  → Vraća se u [IDLE]
```

---

## 3. Settings wizard — koraci

### Ulazna tačka

```
Vlasnik: "podešavanja" / ⚙️ Podešavanja / /setup
  → start_guidance(context, "owner", "wizard", "settings_menu")
```

### Settings meni

```
📋 Podešavanja — Salon Ana

Trenutno stanje:
🟢 Usluge: 3 (Šišanje, Farbanje, Pranje)
🟢 Zaposleni: 2 (Marko, Jelena)
🟡 Radno vreme: nije podešeno
🟢 Lokacije: 1 (Centar)
⚪ Opšta podešavanja: buffer 10min, horizon 4 nedelje

Šta želiš da izmeniš?
[🛠 Usluge] [👤 Zaposleni] [🕐 Radno vreme]
[📍 Lokacije] [🗓 Praznici] [⚙️ Opšte] [❌ Zatvori]
```

### Koraci i handleri

#### 3.1 `edit_services` — izmena usluga

```
→ Prikaži listu usluga (inline dugmad)
  → Izaberi uslugu:
    → Izmeni cenu / Izmeni trajanje / Obriši
    → Ako brišeš i ima aktivnih termina:
      "⚠️ 3 termina zakazano za Šišanje.
       Prebaci ih na drugu uslugu ili otkaži.
       [Prebaci] [Otkaži sve] [Odustani]"
  → + Dodaj novu uslugu (isti flow kao onboarding)
  → "Gotovo" → nazad na settings meni
```

#### 3.2 `edit_employees` — izmena zaposlenih

```
→ Prikaži listu zaposlenih (inline dugmad)
  → Izaberi zaposlenog:
    → Izmeni ime / Izmeni telegram / Izmeni raspored / Ukloni
  → + Dodaj zaposlenog (isti flow kao onboarding)
  → "Gotovo" → nazad na settings meni
```

- Izmena rasporeda: isti flow kao `set_hours` u onboarding wizardu
- Uklanjanje: soft delete (`is_active = False`), termini ostaju

#### 3.3 `edit_hours` — radno vreme

```
→ Prikaži trenutno radno vreme:
  Pon: 09:00-17:00
  Uto: 09:00-17:00
  ...
  Sub: ZATVORENO

→ Izaberi dan za izmenu
  → "pon 09:00 17:00" (ili "zatvoreno")
→ "Gotovo" → nazad na settings meni
```

#### 3.4 `edit_locations` — lokacije

```
→ Prikaži listu lokacija
  → Dodaj lokaciju (unos adrese)
  → Ukloni lokaciju (ako ima aktivnih termina, pitati)
→ "Gotovo" → nazad na settings meni
```

#### 3.5 `edit_exceptions` — praznici i izuzeci

```
→ Prikaži postojeće izuzetke
  → + Dodaj neradni dan / Dodaj vanredni radni dan
  → Ukloni izuzetak
→ "Gotovo" → nazad na settings meni
```

Isti handleri kao `/neradni_dan`, `/radni_dan` komande, samo kroz wizard.

#### 3.6 `edit_settings` — opšta podešavanja

```
→ Prikaži trenutne vrednosti:
  Buffer: 10min
  Booking horizon: 4 nedelje
  Cancel deadline: 120min
  Collect phone: opciono
  ...

→ Izaberi parametar za izmenu → unesi novu vrednost
→ "Gotovo" → nazad na settings meni
```

---

## 4. Import termina

### Komande

| Komanda | Opis |
|---------|------|
| `/import_termini` | Započinje import — šalje uputstvo + template dugmad |
| `/template_termini_csv` | Šalje CSV template fajl |
| `/template_termini_json` | Šalje JSON template fajl |

### CSV format

```csv
client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
Marko Markovic,+38160123456,,Šišanje,Marko,2026-08-01,10:00,10:30,Kneza Miloša 10,,confirmed
Jelena Kovac,,123456789,Farbanje,,2026-08-01,14:00,15:30,,{"boja":"plava"},confirmed
Petar Petrovic,,,Pranje,,2026-08-02,11:00,11:20,,,cancelled
```

### JSON format

```json
[
  {
    "client_name": "Marko Markovic",
    "client_phone": "+38160123456",
    "client_telegram_id": null,
    "service_name": "Šišanje",
    "employee_name": "Marko",
    "date": "2026-08-01",
    "start_time": "10:00",
    "end_time": "10:30",
    "location": "Kneza Miloša 10",
    "extra_data": {},
    "status": "confirmed"
  }
]
```

### Validacija

| Polje | Pravilo | Greška |
|-------|---------|--------|
| `client_name` | Obavezno, 1-255 karaktera | "Ime klijenta je obavezno" |
| `service_name` | Mora postojati u Service tabeli | "Usluga 'X' ne postoji" |
| `employee_name` | Ako nije prazno, mora postojati u Employee tabeli | "Zaposleni 'X' ne postoji" |
| `date` | Validan ISO datum (YYYY-MM-DD) | "Nevalidan datum" |
| `start_time` | HH:MM format | "Nevalidno vreme" |
| `end_time` | HH:MM, > start_time | "Krajnje vreme mora biti posle početnog" |
| `status` | confirmed / cancelled | "Status mora biti confirmed ili cancelled" |
| `client_telegram_id` | Ako nije prazno, mora biti broj | "Telegram ID mora biti broj" |
| `client_phone` | Opcionalno | — |
| `location` | Opcionalno | — |
| `extra_data` | Opcionalno, validan JSON string | "Nevalidan JSON u extra_data" |

### Konflikt detekcija

Termin je **konflikt** ako:
- Isti `date` + `start_time` + `employee_id` (ili `service_id` ako nema employee)
- Isti `client_name` + `service_name` + `date` + `start_time` (duplikat)

Konflikt se prijavljuje u preview-u, ne blokira import:

```
⚠️ Pronađeno 2 konflikta:
  • Red 5: Marko Markovic — Šišanje 01.08. u 10:00 (već postoji)
  • Red 12: Jelena Kovac — Farbanje 01.08. u 14:00 (preklapanje sa terminom #42)
```

### Prošli termini

Dozvoljen je import termina u prošlosti (istorijski podaci). Bot ne šalje .ics niti podsetnike za prošle termine.

### Generisanje

- `cancellation_code` — automatski generisan (8 karaktera, hex)
- `.ics` fajl — **ne generiše se** za importovane termine (osim ako vlasnik ne zatraži `/generisi_ics <id>`)
- Podsetnici — ne šalju se za prošle termine

### Preview pre potvrde

```
✅ Validacija prošla!
• Termina: 15
• Konflikata: 0
• Novih klijenata: 12
• Sa Telegram ID: 5
• U prošlosti: 3 (neće dobiti .ics/podsetnik)

Način: [Dodaj / Zameni]
[✅ Potvrdi] [❌ Otkaži]
```

- **Dodaj** — dodaje nove termine, preskače duplikate
- **Zameni** — briše sve postojeće termine (status=confirmed/ cancelled) pa uvozi nove

### Undo

`/ponisti_import_termina <id>` — briše sve termine iz tog importa (čuva one koji su postojali pre importa u "Zameni" režimu).

### Data model — proširenje

Dodati `ImportAppointmentLog` u child model:

```python
class ImportAppointmentLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "import_appointment_logs"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), default="")
    format: Mapped[str] = mapped_column(String(10), default="csv")
    mode: Mapped[str] = mapped_column(String(20), default="merge")  # merge / replace
    status: Mapped[str] = mapped_column(String(20), default="pending")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported_appointments: Mapped[int] = mapped_column(Integer, default=0)
    conflict_count: Mapped[int] = mapped_column(Integer, default=0)
    imported_appointment_ids: Mapped[str] = mapped_column(Text, default="")
    errors_json: Mapped[str] = mapped_column(Text, default="")
    reverted_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
```

---

## 5. Fajlovi i modifikacije

| Fajl | Promena |
|------|---------|
| `src/services/guidance.py` | Dodati `flow="help"` podršku, delta context logiku |
| `src/handlers/guidance_owner.py` | Dodati `edit_*` korake za settings wizard; proširiti `_wizard_next_step`; dodati `_wizard_save_to_db()`; popraviti `_wizard_set_hours` i `_wizard_add_location` placeholder-e |
| `src/handlers/bulk_import.py` | Postoji, dodati `cmd_import_appointments`, `handle_appointment_import_file`, template dugmad |
| `src/services/importer.py` | Postoji, dodati `parse_appointment_csv`, `parse_appointment_json`, `validate_appointment_rows`, `import_appointment_rows`, `undo_appointment_import` |
| `src/models/child.py` | Dodati `ImportAppointmentLog` model |
| `src/bot/child.py` | Dodati `_maybe_start_onboarding` (auto-start wizard za nove vlasnike); dodati `handle_help_text` dispečer |
| `src/father/groq_client.py` | Dodati podršku za live query context (prošireni prompt) |
| `src/father/scope_filter.py` | Eventualno proširenje za novu vrstu upita |
| `docs/session-progress.md` | Evidencija |

---

## 6. Testiranje

### Novi test fajlovi

| Fajl | Testira |
|------|---------|
| `tests/unit/test_settings_wizard.py` | Settings wizard koraci |
| `tests/unit/test_appointment_import.py` | Parser, validator, import engine za termine |
| `tests/unit/test_guidance_owner.py` | Proširenje postojećih — dodati testove za `edit_*` korake |
| `tests/unit/test_guidance.py` | `flow="help"` |
| `tests/integration/test_father_crew_context.py` | AICrew dobija ispravan context iz child šeme |

### Ključni test slučajevi

- Import termina: validan CSV/JSON, nepostojeća usluga, konflikt, prošli datum, undo
- Settings wizard: izmena usluge, brisanje sa aktivnim terminima, dodavanje zaposlenog
- Help flow: AICrew vraća akciju → Child izvršava ispravno
- Rate limiting: posle 5 LLM poziva prelazi na predefinisane odgovore
- Fallback: kad Groq ne radi, child koristi predefinisani meni

---

## 7. Ograničenja i napomene

- `AICrew` radi na Groq API (CrewAI biblioteka nije dostupna na Python 3.14)
- Settings wizard koristi isti `GuidanceSession` mehanizam kao onboarding
- Import termina ne generiše .ics automatski (osim na zahtev)
- Rate limiting se resetuje po sesiji (ne po vlasniku)
- Višejezičnost: srpski default, en pripremljen kroz JSON prevode (isti sistem kao postojeći)
- AICrew nikad ne dobija direktan pristup bazi — uvek preko Child-a
