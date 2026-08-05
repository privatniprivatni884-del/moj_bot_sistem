# Locations — Design Spec

## Problem

Vlasnik može imati više lokacija (salona, poslovnica), ali booking flow ne nudi izbor.
Klijent uvek dobija istu lokaciju iz config-a i ne zna gde treba da dođe.

## Goal

Dodati izbor lokacije u booking flow kada vlasnik definiše 2+ lokacija u config-u.

## Booking Flow

```
Usluga → Zaposleni → Lokacija → Datum → Termin → Potvrda
```

### Pravila prikaza

1. Ako vlasnik ima 0 ili 1 lokaciju → preskoči izbor (nema promene u ponašanju)
2. Ako ima 2+ → prikaži inline dugmad sa nazivima lokacija
3. Lokacije se definišu u `config.toml` pod `[locations]` sekcijom
4. Sinhronizuju se u `Location` DB model pri startu (isti obrazac kao services/schedule)
5. Lokacije ne utiču na raspored, dostupnost, usluge niti zaposlene (MVP)
6. Izabrana lokacija se upisuje u `Appointment` i koristi u .ics generisanju

## Config Change

```toml
[locations]
"Salon Centar" = { address = "Kneza Miloša 10, Beograd" }
"Salon Novi Beograd" = { address = "Bulevar Mihajla Pupina 5, Beograd" }
```

Postojeće `bot.location` polje ostaje kao fallback (ako nema `[locations]` sekcije).

## Data Model Changes

### Novi model: Location

```python
class Location(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "locations"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(500), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
```

### Izmena Appointment

Dodati `location: Mapped[str] = mapped_column(String(500), default="")` — upisuje se naziv lokacije pri potvrdi.

## Config Sync

U `_on_startup` (child.py), nakon sinhronizacije services i schedule, dodati sinhronizaciju lokacija:

```python
locations_data = cfg.bot.locations  # dict[str, dict]
for name, data in locations_data.items():
    # upsert Location(name=name, address=data["address"], owner_id=owner.id)
```

Ako `locations` sekcija ne postoji u config-u → prazan dict → nema sinhronizacije → single-location mode.

## Config Model Changes

Dodati `locations: dict[str, dict] = {}` u `BotConfig`.

## Booking Handler Changes

### Novi callback pattern

- `loc:<name>` — izabrana lokacija

### Novi helper

```python
def _build_location_keyboard(locations: list[Location], has_employee: bool = False) -> InlineKeyboardMarkup:
    buttons = [[InlineKeyboardButton(l.name, callback_data=f"loc:{l.name}")] for l in locations]
    back_data = "book_back_employees" if has_employee else "book_back_services"
    buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data=back_data)])
    buttons.append([InlineKeyboardButton("❌ Odustani", callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)
```

### Izmene u handle_booking_callback

Posle `emp:` handlera (ili posle zaposlenog ako je preskočen):
1. Proveri da li ima 2+ lokacija u DB
2. Ako da → prikaži izbor
3. Ako ne → preskoči, idi na datum

Novi `data.startswith("loc:")` handler:
- Upisuje `selected_location` u user_data
- Prikazuje date keyboard (sa back → employees)

`_build_date_keyboard` i `_build_slot_keyboard` back dugmad:
- Ako je lokacija izabrana → `book_back_locations`
- Ako nije → postojeće ponašanje (`book_back_employees` ili `book_back_services`)

### Izmene u _confirm_booking

- Upisati `selected_location` u `Appointment.location`
- Proslediti location address u `_generate_ics`

## .ics Generation

`_generate_ics` prima location address (izabrane lokacije ili fallback `cfg.bot.location`).

## Test Plan

### test_locations.py

1. `test_location_create` — Location model
2. `test_location_relationship` — Location → Owner
3. `test_location_picker_shown_when_multiple` — 2+ lokacije
4. `test_location_picker_skipped_when_one` — 1 lokacija
5. `test_location_selection_goes_to_dates` — izbor lokacije
6. `test_location_back_to_employees` — nazad na zaposlene
7. `test_location_stored_on_confirm` — location u Appointment

### test_booking.py

1. `test_ics_uses_selected_location` — .ics sa izabranom lokacijom

### test_config.py

1. `test_locations_parsed_from_config` — parsiranje `[locations]`

## Files Changed

| Fajl | Promena |
|------|---------|
| `src/config.py` | Dodati `locations: dict[str, dict] = {}` u BotConfig |
| `src/models/child.py` | +Location model, +Appointment.location |
| `src/bot/child.py` | Sinhronizacija lokacija u `_on_startup`, import Location |
| `src/handlers/booking.py` | +location keyboard, +`loc:` handler, izmene u _confirm_booking i .ics |
| `tests/unit/test_locations.py` | ~7 novih testova |
