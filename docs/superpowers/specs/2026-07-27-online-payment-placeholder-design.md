# Online plaćanje — placeholder

> Datum: 2026-07-27
> Status: Specifikacija

---

## 1. Opis

Placeholder za online plaćanje. Klijent vidi opciju "Plati online" pri zakazivanju ako je vlasnik uključio tu mogućnost i ako usluga ima cenu > 0. Klikom dobija poruku da funkcionalnost dolazi uskoro. Appointment se upisuje sa `payment_status="pending"` kao priprema za realnu integraciju.

---

## 2. Model promene

### Owner — novoo polje

| Polje | Tip | Default | Opis |
|-------|-----|---------|------|
| `accepts_online_payment` | `Boolean` | `False` | Vlasnik uključuje/isključuje online plaćanje |

### Service — novo polje

| Polje | Tip | Default | Opis |
|-------|-----|---------|------|
| `currency` | `String(10)` | `"EUR"` | Valuta za prikaz cene (sada hardkodovano u `booking_core.py`) |

### Appointment — novo polje

| Polje | Tip | Default | Opis |
|-------|-----|---------|------|
| `payment_status` | `String(20)` | `None` | `None` / `"pending"` / `"paid"` / `"failed"` / `"refunded"` |

---

## 3. Booking flow promena

Posle `_show_confirmation` i pre `_confirm_booking`:

```
_show_confirmation()
  │
  ├── Ako owner.accepts_online_payment == True AND service.price > 0
  │     → "Želite li platiti online?"
  │       ├── Da → placeholder poruka + FeatureRequest log
  │       │        Appointment.payment_status = "pending"
  │       └── Ne → Appointment.payment_status = None
  │
  └── Inače → _confirm_booking() (nema promene)
```

**Uslovi za preskakanje:**
- `accepts_online_payment == False` → preskače se ceo step
- `service.price == 0` → preskače se (besplatna usluga)

---

## 4. Admin komande

- `/online_placanje` — prikazuje trenutni status
- `/online_placanje on` — uključuje
- `/online_placanje off` — isključuje

---

## 5. Fajl struktura

### `src/handlers/online_payment.py`

Jedan fajl, ~100 linija:
- `handle_online_payment_toggle(update, context)` — admin komanda
- `show_payment_option(update, context, owner, service)` — poziva se iz booking flow-a
- `handle_payment_choice(update, context)` — callback za "da"/"ne"

### Callbacks

| Callback | Handler | Opis |
|----------|---------|------|
| `pay:yes` | `handle_payment_choice` | Klijent želi da plati |
| `pay:no` | `handle_payment_choice` | Klijent ne želi |

---

## 6. Testovi

### Unit testovi

| Test | Opis |
|------|------|
| `test_prikazuje_opciju_kad_je_omoguceno_i_cena>0` | `accepts_online_payment=True`, `price=25` → prikazuje |
| `test_ne_prikazuje_kad_je_onemoguceno` | `accepts_online_payment=False` → preskače |
| `test_ne_prikazuje_kad_je_cena_0` | `price=0` → preskače |
| `test_placeholder_poruka` | Klik na "da" → vidi "dolazi uskoro" |
| `test_loguje_feature_request` | Klik na "da" → kreira FeatureRequest |
| `test_online_placanje_komanda_prikaz` | `/online_placanje` → prikazuje status |
| `test_online_placanje_komanda_toggle_on` | `/online_placanje on` → menja u True |
| `test_online_placanje_komanda_toggle_off` | `/online_placanje off` → menja u False |

### Integracioni testovi

| Test | Opis |
|------|------|
| `test_appointment_dobija_payment_status_pending` | Posle "da", appointment ima `payment_status="pending"` |
| `test_ne_utice_na_postojeci_flow` | Kad je isključeno, flow ostaje identičan (regresija) |

---

## 7. Migracija

Alembic revizija (sledi obrazac iz `14b931c19143_add_recurring_rules.py`):
- `batch_alter_table('owners')` → dodati `accepts_online_payment`
- `batch_alter_table('services')` → dodati `currency`
- `batch_alter_table('appointments')` → dodati `payment_status`

## 8. Dokumentacija

- Ažurirati `context.md` — stavka `Online plaćanje — placeholder` → `[x]`

---

## 9. ECC pravila

- **TDD:** test prvi → implementacija → refactor
- **AAA obrazac** u svim testovima
- **Max 200 linija** po fajlu (online_payment.py ~100 linija)
- **Snake_case** imenovanje
- **User-friendly poruke na srpskom**
- **YAGNI** — samo placeholder, nema real payment integracije
- **Coverage 80%+** — proveriti posle implementacije

---

## 10. Kriterijum "DONE"

- [ ] Migracija dodaje 3 polja (owners.accepts_online_payment, services.currency, appointments.payment_status)
- [ ] Booking flow prikazuje payment opciju po uslovima
- [ ] Placeholder poruka je na srpskom
- [ ] Admin komande `/online_placanje on|off` rade
- [ ] FeatureRequest se loguje kad klijent klikne "da"
- [ ] Svi testovi prolaze (pytest)
- [ ] Coverage 80%+ (ili dokaz da se ne može)
- [ ] context.md ažuriran
