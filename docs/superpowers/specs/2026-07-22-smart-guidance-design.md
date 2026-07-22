# Smart Guidance — Design Spec

## Motivation
Korisnici (vlasnik, zaposleni, klijent) treba da imaju interaktivno vođenje kroz
procese koje bot nudi — umesto da pamte komande, biraju iz menija i bivaju
vođeni korak po korak.

## Scope
Ovaj spec pokriva **guidance engine** i implementaciju za sve tri uloge. Podeljen
je na:
1. **Guidance engine** — state machine + handler
2. **Owner wizard** — kompletan setup kroz `/start`
3. **Employee help** — pregled rasporeda i termina
4. **Client help** — booking/cancel guidance

## Architecture

### Guidance session
Stored in `context.user_data["guidance"]`:
```python
{
    "role": "owner",          # "owner" | "employee" | "client"
    "active": True,           # True dok je flow aktivan
    "flow": "wizard",         # "wizard" | "help"
    "step": "add_service",    # trenutni korak
    "data": {},               # prikupljeni podaci iz prethodnih koraka
}
```

### Guidance handler
`MessageHandler(filters.TEXT & ~filters.COMMAND)` registered BEFORE other
handlers in `build_app()`. Checks `user_data["guidance"]["active"]` —
if True, processes input through current step's handler and returns
(does not fall through to other handlers).

If `active` is False or missing, the handler returns `None` and other
handlers process normally.

### GuidanceStep
```python
@dataclass
class GuidanceStep:
    step_id: str
    prompt: str                         # šta bot pita
    input_type: Literal["text", "choice", "auto"]
    options: list[tuple[str, str]] | None = None  # (label, callback_data) for choice (inline keyboard)
    next_step: str | None = None        # None = done
    handler: Callable | None = None     # procesira input, vraća (next_step, error_msg or None)
```

### Flow definition
Svaka uloga ima definisan `GuidanceFlow` koji sadrži:
- `role`: str
- `trigger`: str ("/start" | "/help")
- `steps`: dict[str, GuidanceStep]
- `initial_step`: str

Owner wizard ima jedan flow (trigerovan na `/start` kad nema usluga).
Help ima jedan flow po ulozi (trigerovan na `/help`).

## Help meniji

### Vlasnik — `/help`
```
Šta želite da uradite?

📋 Usluge → Prikaz usluga (sa opcijom dodaj/obriši)
👥 Zaposleni → Lista zaposlenih (sa opcijom dodaj/raspored)
🗓 Termini → Pregled svih termina
⚙️ Podešavanja → Radno vreme, lokacije
```
Svaka opcija vodi u pod-meni ili izvršava akciju.

### Zaposleni — `/help`
```
Šta želite?

🗓 Moj raspored → Prikaz radnog vremena
📅 Moji termini → Lista predstojećih termina
```

### Klijent — `/help`
```
Kako vam mogu pomoći?

📅 Zakaži termin → Pokreće booking flow
❌ Otkaži termin → Pokreće cancel flow
📋 Moji termini → Pregled svojih termina
```

## Owner wizard flow

### Trigger
`/start` kada vlasnik nema nijednu uslugu u bazi.

### Steps

| Step | Bot says | Input | Next |
|------|----------|-------|------|
| `welcome` | "Dobrodošli! Prvo da dodamo usluge." | auto | `add_service` |
| `add_service` | "Unesite uslugu (Ime Trajanje Cena) ili *gotovo*:" | text | `add_service` (loop) |
| `ask_employees` | "Želite li da dodate zaposlene?" | choice (da/ne) | `add_employee` / `set_hours` |
| `add_employee` | "Ime zaposlenog (ili *gotovo*):" | text | `add_employee` (loop) |
| `set_hours` | "Radno vreme (npr. *pon-pet 09-17*):" | text | `ask_locations` |
| `ask_locations` | "Imate li više lokacija?" | choice (da/ne) | `add_location` / `done` |
| `add_location` | "Naziv lokacije (ili *gotovo*):" | text | `add_location` (loop) |
| `done` | "Sve je podešeno! 🎉" | auto | deactivate |

### Input parsing

**Service input:** "Ime 30 800" → name="Ime", duration=30, price=800
**Employee input:** "Marko" or "Marko @marko_tg"
**Hours input:** "pon-pet 09-17" → days=pon-pet, start=09:00, end=17:00
**Choice input:** "da" / "ne" → boolean

If parsing fails, bot replies with error and stays on same step.

## Test plan

### Guidance engine tests
File: `tests/unit/test_guidance.py`

| Test | Description |
|------|-------------|
| `test_start_guidance` | Starting guidance sets active=True and initial step |
| `test_deactivate_on_done` | Completing flow sets active=False |
| `test_cancel_guidance` | Cancel command deactivates |
| `test_handler_ignores_when_inactive` | Handler returns None when inactive |
| `test_handler_processes_when_active` | Handler processes text when active |

### Owner wizard tests
File: `tests/unit/test_guidance_owner.py`

| Test | Description |
|------|-------------|
| `test_wizard_start_no_services` | /start starts wizard if no services |
| `test_wizard_skip_if_has_services` | /start skips wizard if services exist |
| `test_add_service_valid` | Parses "Ime 30 800" correctly |
| `test_add_service_invalid` | Invalid format shows error, stays on step |
| `test_add_service_loop` | Multiple entries + "gotovo" ends loop |
| `test_add_employee` | Adds employee through wizard |
| `test_set_hours_valid` | Parses "pon-pet 09-17" |
| `test_set_hours_invalid` | Invalid format shows error |
| `test_full_wizard` | Complete flow from start to finish |
| `test_wizard_cancel` | Cancel during wizard |

### Help system tests
File: `tests/unit/test_guidance_help.py`

| Test | Description |
|------|-------------|
| `test_owner_help_menu` | Shows owner-specific menu |
| `test_employee_help_menu` | Shows employee-specific menu |
| `test_client_help_menu` | Shows client-specific menu |
| `test_help_option_triggers_action` | Selecting option starts action |
| `test_unknown_user_shows_client_help` | Non-owner, non-employee → client |

## Implementation order

1. **Guidance engine** — `src/services/guidance.py` + `src/handlers/guidance.py`
   - State machine
   - Base handler
   - Step definition framework

2. **Help system** — define help menus for all 3 roles
   - `/help` command handler
   - Menu rendering + option handling

3. **Owner wizard** — implement wizard steps
   - Service creation
   - Employee creation
   - Hours configuration
   - Location configuration

4. **Employee help** — schedule view + appointments
   - Queries EmployeeSchedule + Appointment

5. **Client help** — booking/cancel guidance
   - Triggers existing booking/cancel flows

## Files

| File | Purpose |
|------|---------|
| `src/services/guidance.py` | GuidanceStep, GuidanceFlow, state helpers |
| `src/handlers/guidance.py` | Main guidance handler + `/help` command |
| `src/handlers/guidance_owner.py` | Owner wizard step handlers |
| `src/handlers/guidance_employee.py` | Employee help actions |
| `src/handlers/guidance_client.py` | Client help actions |
| `tests/unit/test_guidance.py` | Engine tests |
| `tests/unit/test_guidance_owner.py` | Owner wizard tests |
| `tests/unit/test_guidance_help.py` | Help system tests |
