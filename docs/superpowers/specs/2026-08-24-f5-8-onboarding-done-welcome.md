**Status: Realizovano 2026-08-24 (main)**

# F5-8: Onboarding — DONE kriterijum + Welcome Flow

## 1. Arhitektura & Model

### Nova kolona
- `Owner.onboarding_complete` — Boolean, default `False`, nullable=False
- Lokacija: `src/models/child.py` u klasi `Owner`

### Migracija (alembic)
- Dodaje kolonu `onboarding_complete`
- **Auto-migracija postojećih vlasnika**: postavlja `True` za `Owner` koji imaju bar jednu `Service` I bar jedan `Schedule` (radno vreme)
- Ostali ostaju `False` — dobiće wizard na prvom `/start`

### Wizard završetak (`_wizard_done`)
- Postavlja `owner.onboarding_complete = True` u DB
- Sinhronizuje u `config.toml`: `[owner] onboarding_complete = true` (za backup/export)
- Završava guidance sesiju (`end_guidance`)

### `_maybe_start_onboarding` logika
```python
async def _maybe_start_onboarding(...):
    # 1. Brza provera: DB flag
    if owner.onboarding_complete:
        return
    # 2. Fallback implicit: usluge + radno vreme
    if has_services and has_schedule:
        owner.onboarding_complete = True
        await session.commit()
        return
    # 3. Pokreće wizard
    await start_owner_wizard(...)
```

---

## 2. Owner Welcome Flow

### `/start` za owner (u `src/bot/child/handlers.py`)
- Prvo pošalje **welcome poruku** sa inline dugmetom:
  ```
  Dobrodošli u [Bot Name]! 👋
  
  Ovaj bot vam pomaže da upravljate zakazivanjem, zaposlenima i klijentima.
  Kliknite dugme ispod da počnete podešavanje.
  ```
- Inline keyboard: `[🚀 Počni podešavanje]` (callback_data=`start_wizard`)
- Callback handler: `on_start_wizard_click` → poziva `start_owner_wizard(update, context)`

### Wizard (`src/handlers/guidance_owner.py`)
- Ostaje isti (template → services → employees → hours → locations → done)
- Na kraju (`_wizard_done`): postavi flag + welcome poruka "Sve je podešeno! 🎉"

---

## 3. Employee/Client Welcome

### Employee (`role == "employee"` u `_send_role_greeting`)
- Welcome tekst:
  ```
  Dobrodošli {ime}! 👷
  
  Kao zaposleni možete:
  • Pregledati svoje termine za danas
  • Videti ceo nedeljni raspored
  • Otkazati/premeštati termine
  ```
- Prikazuje `build_role_keyboard(lang, "employee")`

### Client (`role == "client"`)
- Welcome tekst:
  ```
  Dobrodošli {ime}! 🙋
  
  Možete:
  • Zakazati novi termin
  • Pregledati svoje buduće termine
  • Otkazati postojeći termin
  ```
- Prikazuje `build_role_keyboard(lang, "client")` + opcionalno promotions (postojeće `_append_promotions_text`)

---

## 4. Testovi & Edge Cases

### Unit testovi (`tests/unit/test_onboarding.py`)
- `test_migration_sets_flag_for_complete_owners` — auto-migracija postavlja True gde ima usluge+radno vreme
- `test_wizard_sets_onboarding_complete_flag` — `_wizard_done` postavlja flag u DB i config.toml
- `test_maybe_start_respects_flag` — `_maybe_start_onboarding` ne pokreće wizard ako je flag True
- `test_maybe_start_implicit_fallback` — ako flag False ALI ima usluge+radno vreme → postavi flag, ne pokreće wizard
- `test_welcome_button_callback` — klik na "Počni podešavanje" pokreće wizard

### Integration testovi (`tests/integration/test_onboarding_flow.py`)
- `test_new_owner_welcome_to_wizard_to_done` — pun flow: /start → welcome → dugme → wizard → done → flag True
- `test_existing_owner_no_wizard` — owner sa uslugama+radnim vremenom → welcome → ne pokreće wizard
- `test_employee_welcome` — zaposleni dobija welcome + meni
- `test_client_welcome` — klijent dobija welcome + meni + promotions

### Edge cases
- Admin ručno resetuje flag → wizard se ponovo pokreće
- Prekid wizard-a (ne gotovo) → flag ostaje False → nastavlja na sledeći /start
- Više botova (različiti owner_id) — flag po owneru

---

## 5. Migracija & Deployment

- Alembic verzija: `d9e0f1a2b3c4` (next head posle `c8d9e0f1a3b4`)
- `down_revision = "c8d9e0f1a3b4"`
- Upgrade: add column + UPDATE sa JOIN na Service+Schedule
- Downgrade: drop column

---

## 6. Fajlovi za promenu

| Fajl | Promena |
|------|---------|
| `src/models/child.py` | Owner.onboarding_complete kolona |
| `alembic/versions/..._onboarding_complete.py` | Migracija sa auto-populate |
| `src/bot/child/handlers.py` | welcome poruka + callback handler + _maybe_start_onboarding logika |
| `src/handlers/guidance_owner.py` | _wizard_done postavlja flag + config.toml sync |
| `src/services/onboarding.py` | (opciono) helper za flag check |
| `tests/unit/test_onboarding.py` | Novi testovi |
| `tests/integration/test_onboarding_flow.py` | Novi integracioni testovi |
| `docs/superpowers/backlog.md` | F5-8 → Zatvoren |

---

## 7. Success Criteria

1. ✅ Novi owner vidi welcome → klikne dugme → prođe wizard → flag=True
2. ✅ Postojeći owner sa uslugama+radnim vremenom → welcome, BEZ wizard-a
3. ✅ Postojeći owner BEZ usluga/radnog vremena → welcome → dugme → wizard
4. ✅ Employee/Client dobija poseban welcome + meni
5. ✅ Svi testovi (unit + integration) prolaze
6. ✅ Ruff clean, migracija radi up/down
