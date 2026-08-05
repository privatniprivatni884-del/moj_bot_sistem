# Recurring Appointments Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable clients to book recurring (weekly/biweekly/monthly) appointments during the booking flow.

**Architecture:** Add a `RecurringRule` model in the child schema to store recurrence configuration per appointment series. The booking flow gets an optional recurring step after selecting date/time. A scheduler utility generates future instances. Cancel flow offers "this only" or "this and all future".

**Tech Stack:** Same as project (Python/SQLAlchemy/PTB). No external dependencies.

## Global Constraints

- Follow existing SQLAlchemy patterns (`IdentifiedMixin`, `TimestampMixin`, relationship patterns)
- TDD: write test first, verify red, implement, verify green
- Follow `.opencode/rules/ecc-python/CODING-STYLE.md`
- Existing 946 tests must remain green
- Template files in `templates/` — add `recurring_enabled` flag
- Serbian language for user-facing strings (hardcoded for now)
- `recurring_enabled` field in `BotConfig` (`src/config.py`) defaults to `False`
- `Appointment` model gets optional `recurring_rule_id` FK to link future instances
- Future instances are created immediately at booking time, capped by `booking_horizon_days`
- Templates that enable recurring: `fitness_trener`, `masaza`, `kozmeticki_salon`, `manikir_pedikir`

---

### Missing from initial plan (added after review):

1. **`recurring_enabled` field on `BotConfig`** — Booking flow needs to know if feature is on
2. **`appointment.recurring_rule_id` FK** — Each appointment in the series needs to point back to the rule
3. **Instant generation of all future instances at booking time** — Not just the first appointment; all future Appointment records are created immediately
4. **Booking horizon cap** — `end_date` or instance count is limited by `booking_horizon_days`
5. **Owner `/termini` view** — Show recurring series indicator

### Task 0: Add recurring_enabled to BotConfig

**Files:**
- Modify: `src/config.py` (add field)

- [ ] **Step 1: Add field**

```python
class BotConfig(BaseModel):
    ...
    recurring_enabled: bool = False
    ...

- [ ] **Step 2: Update template files**

Add to each template under `[bot]`:
```toml
recurring_enabled = true
```

Only for: fitness_trener, masaza, kozmeticki_salon, manikir_pedikir.

- [ ] **Step 3: Verify**

Run: `pytest tests/unit/test_config.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add src/config.py templates/ \
git commit -m "feat: add recurring_enabled config flag"
```

---

### Task 1: RecurringRule model + Appointment FK

**Files:**
- Modify: `src/models/child.py` (add model after Appointment)
- Modify: `src/models/__init__.py` (add RecurringRule to exports)
- Test: `tests/unit/test_models.py` (add TestRecurringRule)

**Interfaces:**
- Produces: `RecurringRule` model with fields: `id`, `appointment_id` (FK), `frequency` ("weekly"|"biweekly"|"monthly"), `day_of_week` (int 0-6), `end_date` (date), `is_active` (bool)

- [ ] **Step 1: Write the failing test**

Read `tests/unit/test_models.py` to find the right location. Add a `TestRecurringRule` class:

```python
class TestRecurringRule:
    def test_model_has_required_fields(self):
        from src.models.child import RecurringRule

        assert hasattr(RecurringRule, "id")
        assert hasattr(RecurringRule, "appointment_id")
        assert hasattr(RecurringRule, "frequency")
        assert hasattr(RecurringRule, "day_of_week")
        assert hasattr(RecurringRule, "end_date")
        assert hasattr(RecurringRule, "is_active")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_models.py::TestRecurringRule -v`
Expected: FAIL with "cannot import name 'RecurringRule'"

- [ ] **Step 3: Add `recurring_rule_id` FK to Appointment model**

Add line to existing `Appointment` in `src/models/child.py`:
```python
class Appointment(Base, IdentifiedMixin, TimestampMixin):
    ...
    recurring_rule_id: Mapped[int] = mapped_column(
        ForeignKey("recurring_rules.id"), nullable=True
    )
```

- [ ] **Step 4: Add RecurringRule model to src/models/child.py**

After the `Appointment` class, add:

```python
class RecurringRule(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "recurring_rules"

    appointment_id: Mapped[int] = mapped_column(
        ForeignKey("appointments.id"), nullable=False
    )
    frequency: Mapped[str] = mapped_column(
        String(20), nullable=False
    )
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
```

- [ ] **Step 5: Add RecurringRule to __init__.py**

Edit `src/models/__init__.py` — add `RecurringRule` to the child imports list (after `Owner`) and to `__all__`.

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/unit/test_models.py::TestRecurringRule -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add src/models/child.py src/models/__init__.py tests/unit/test_models.py
git commit -m "feat: add RecurringRule model + recurring_rule_id on Appointment"
```

---

### Task 2: Alembic migration

**Files:**
- Create: `alembic/versions/XXXX_add_recurring_rules.py`

- [ ] **Step 1: Generate migration**

Run: `.venv/bin/alembic revision --autogenerate -m "add recurring rules"`
Expected: creates new file in `alembic/versions/`

- [ ] **Step 2: Review and fix if needed**

Open the generated file. It should contain:
- `CREATE TABLE recurring_rules (...)` with all columns
- `ALTER TABLE appointments ADD COLUMN recurring_rule_id INTEGER REFERENCES recurring_rules(id)`

If autogenerate misses the child schema tables (because it runs against the father/father schema), manually write:

```python
def upgrade() -> None:
    op.create_table(
        "recurring_rules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("appointment_id", sa.Integer(), nullable=False),
        sa.Column("frequency", sa.String(20), nullable=False),
        sa.Column("day_of_week", sa.Integer(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["appointment_id"], ["appointments.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.add_column(
        "appointments",
        sa.Column("recurring_rule_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_appointments_recurring_rule",
        "appointments", "recurring_rules",
        ["recurring_rule_id"], ["id"],
    )

def downgrade() -> None:
    op.drop_constraint("fk_appointments_recurring_rule", "appointments", type_="foreignkey")
    op.drop_column("appointments", "recurring_rule_id")
    op.drop_table("recurring_rules")
```

- [ ] **Step 3: Verify migration runs cleanly**

Run: `.venv/bin/alembic upgrade head`
Expected: "OK" with no errors

- [ ] **Step 4: Commit**

```bash
git add alembic/versions/
git commit -m "feat: add migration for recurring rules"
```

---

### Task 3: Recurring scheduler utility

**Files:**
- Create: `src/services/recurring.py`
- Test: `tests/unit/test_recurring.py`

**Interfaces:**
- Consumes: RecurringRule model, scheduler dataclasses (Slot, WorkingHours, ServiceConfig)
- Produces: `generate_recurring_dates(start_date, frequency, end_date, working_hours, overrides, booked_slots)` returning `list[date]`
- Produces: `is_recurring_enabled(config, service_name) -> bool`

- [ ] **Step 1: Write test for date generation**

```python
from datetime import date
from src.services.recurring import generate_recurring_dates

def test_generates_weekly_dates():
    start = date(2026, 8, 2)  # Sunday
    end = date(2026, 8, 23)   # 3 weeks later
    result = generate_recurring_dates(
        start_date=start,
        frequency="weekly",
        day_of_week=0,  # Monday
        end_date=end,
    )
    assert result == [
        date(2026, 8, 3),   # Mon after start
        date(2026, 8, 10),
        date(2026, 8, 17),
        date(2026, 8, 24),
    ]

def test_generates_biweekly_dates():
    start = date(2026, 8, 3)
    end = date(2026, 9, 13)
    result = generate_recurring_dates(
        start_date=start,
        frequency="biweekly",
        day_of_week=0,
        end_date=end,
    )
    assert result == [
        date(2026, 8, 3),
        date(2026, 8, 17),
        date(2026, 8, 31),
        date(2026, 9, 14),
    ]

def test_returns_empty_when_no_valid_dates():
    result = generate_recurring_dates(
        start_date=date(2026, 12, 25),
        frequency="weekly",
        day_of_week=0,
        end_date=date(2026, 12, 26),  # only 1 day window, Monday not in range
    )
    assert result == []

def test_generates_monthly_dates():
    result = generate_recurring_dates(
        start_date=date(2026, 1, 15),
        frequency="monthly",
        day_of_week=None,  # same day of month
        end_date=date(2026, 4, 15),
    )
    assert result == [
        date(2026, 1, 15),
        date(2026, 2, 15),
        date(2026, 3, 15),
        date(2026, 4, 15),
    ]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_recurring.py -v`
Expected: FAIL with module not found

- [ ] **Step 3: Implement generate_recurring_dates**

```python
from datetime import date, timedelta

def generate_recurring_dates(
    start_date: date,
    frequency: str,
    day_of_week: int | None,
    end_date: date,
) -> list[date]:
    result = []
    if frequency == "monthly":
        current = start_date
        while current <= end_date:
            if current >= start_date:
                result.append(current)
            month = current.month + 1
            year = current.year
            if month > 12:
                month = 1
                year += 1
            try:
                current = date(year, month, current.day)
            except ValueError:
                break
        return result

    if day_of_week is None:
        return result

    # find first occurrence of day_of_week at or after start_date
    days_ahead = day_of_week - start_date.weekday()
    if days_ahead < 0:
        days_ahead += 7
    first = start_date + timedelta(days=days_ahead)

    step = 7 if frequency == "weekly" else 14
    current = first
    while current <= end_date:
        result.append(current)
        current += timedelta(days=step)

    return result
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_recurring.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/services/recurring.py tests/unit/test_recurring.py
git commit -m "feat: add recurring date generation utility"
```

---

### Task 4: Extend booking flow with recurring option

**Files:**
- Modify: `src/handlers/booking/booking_core.py` (add recurring step after slot selection)
- Modify: `src/handlers/booking/__init__.py` (expose new handler)
- Modify: `src/services/scheduler.py` (add Slot.booked attribute or handle multi-date)
- Test: `tests/unit/test_booking.py` (add TestRecurringBooking)

- [ ] **Step 1: Write the failing test**

```python
class TestRecurringBooking:
    async def test_offers_recurring_after_slot_selection(self):
        # Mock context, query, cfg with recurring_enabled
        # Assert that after choosing a slot, the bot asks
        # "Da li želite da zakazujete ovaj termin ponavljajuće?"
        pass

    async def test_creates_recurring_rule_when_accepted(self):
        # Mock context with recurring=True
        # Assert RecurringRule is created alongside Appointment
        pass
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_booking.py::TestRecurringBooking -v`
Expected: FAIL

- [ ] **Step 3: Implement recurring flow in booking_core.py**

After the slot confirmation step, add an inline keyboard with:
- "Da, zakazi ponavljajuće" → callback `recurring:select`
- "Ne, samo ovaj termin" → callback `confirm:final`

Create handlers:
- `handle_recurring_select` — shows frequency picker (nedeljno / dve nedelje / mesečno)
- `handle_recurring_frequency` — shows end date selector
- On frequency+end_date selection → create the first Appointment and RecurringRule together (same transaction)
- Use `generate_recurring_dates()` to compute all future dates
- For each future date:
  - Verify the date is a working day (check ScheduleOverride)
  - Verify the time slot is available (same start_time, check existing appointments)
  - Skip if conflicts (don't create instance, but don't fail the whole series)
- Create Appointment records with same client/service/employee/location data, linked via `recurring_rule_id`
- Cap future instances by `cfg.bot.booking_horizon_days`
- Send a summary: "Zakazali ste termin ponavljajuće: 15.07, 22.07, 29.07... (3 od 5 planiranih)"

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_booking.py::TestRecurringBooking -v`
Expected: PASS

- [ ] **Step 5: Run full test suite**

Run: `.venv/bin/python -m pytest tests/ -x --tb=short`
Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add src/handlers/booking/ tests/unit/
git commit -m "feat: add recurring booking flow"
```

---

### Task 5: Cancel flow — single vs series

**Files:**
- Modify: `src/handlers/cancel.py` (add branch for recurring appointments)
- Test: `tests/unit/test_cancel.py` (add TestCancelRecurring)

- [ ] **Step 1: Write the failing test**

```python
class TestCancelRecurring:
    async def test_offers_choice_for_recurring_appointment(self):
        # Mock appointment with RecurringRule
        # Assert inline keyboard with "Samo ovaj" / "Svi budući"
        pass

    async def test_cancel_single_keeps_recurring_rule(self):
        # Assert RecurringRule.is_active remains True
        pass

    async def test_cancel_series_marks_rule_inactive(self):
        # Assert RecurringRule.is_active becomes False
        pass
```

- [ ] **Step 2: Implement cancel branch**

When cancel detects an Appointment with an active RecurringRule, show:
- "Samo ovaj termin" → cancels only this appointment
- "Svi budući termini" → marks rule as inactive, cancels all future

- [ ] **Step 3: Run tests**

Run: `pytest tests/unit/test_cancel.py::TestCancelRecurring -v`
Expected: PASS

- [ ] **Step 4: Run full suite**

Run: `.venv/bin/python -m pytest tests/ -x --tb=short`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add src/handlers/cancel.py tests/unit/test_cancel.py
git commit -m "feat: cancel recurring — single or series"
```

---

### Task 6: Owner view — show recurring indicator in /termini

**Files:**
- Modify: `src/handlers/owner_commands.py` (find the /termini handler)

- [ ] **Step 1: Add recurring indicator**

In the `/termini` output, check if appointment has `recurring_rule_id`. If yes, append:
```
🔄 Ponavljajući termin (nedeljno)
```

- [ ] **Step 2: Run existing tests**

Run: `.venv/bin/python -m pytest tests/ -x --tb=short`
Expected: all pass

- [ ] **Step 3: Commit**

```bash
git add src/handlers/owner_commands.py
git commit -m "feat: show recurring indicator in /termini"
```

---

### Task 7: Update templates with recurring flag

**Files:**
- Modify: `templates/frizer.toml`, `templates/masaza.toml`, `templates/kozmeticki_salon.toml`, `templates/fitness_trener.toml`, `templates/manikir_pedikir.toml` (add `recurring_enabled = true` or `false`)
- Modify: `templates/tetovaza.toml`, `templates/piercing.toml`, `templates/sminka.toml`, `templates/depilacija.toml`

**Strategy:** Only templates where recurring makes sense get `recurring_enabled = true`:
- `fitness_trener.toml` → `true` (weekly training)
- `masaza.toml` → `true` (regular massage)
- `kozmeticki_salon.toml` → `true` (regular treatments)
- `manikir_pedikir.toml` → `true` (regular maintenance)
- All others → `false` (or omitted = default false)

- [ ] **Step 1: Update each template**

Add to each applicable template under `[bot]`:
```toml
recurring_enabled = true
```

- [ ] **Step 2: Verify templates load correctly**

Run existing config tests:
Run: `pytest tests/unit/test_config.py -v`
Expected: PASS

- [ ] **Step 3: Commit**

```bash
git add templates/
git commit -m "feat: add recurring_enabled flag to templates"
```

---

### Task 8: Full integration test

**Files:**
- Test: `tests/unit/test_recurring_integration.py`

**Scope:** End-to-end test that:
1. Calls `log_feature_request` with recurring-related keyword
2. Verifies RecurringRule creation via scheduler utility
3. Verifies cancel series marks inactive

- [ ] **Step 1: Write integration test**

- [ ] **Step 2: Run and verify**

Run: `.venv/bin/python -m pytest tests/unit/test_recurring_integration.py -v`
Expected: PASS

- [ ] **Step 3: Run full test suite**

Run: `.venv/bin/python -m pytest tests/ -x --tb=short`
Expected: all 946+ pass

- [ ] **Step 4: Commit**

```bash
git add tests/unit/test_recurring_integration.py
git commit -m "test: add recurring integration test"
```

---

### Task 9: Update context.md

- [ ] **Step 1: Mark recurring as done**

Edit `context.md`: change `[ ] Recurring termini` to `[x] Recurring termini`

- [ ] **Step 2: Commit**

```bash
git add context.md
git commit -m "docs: mark recurring appointments as done"
```
