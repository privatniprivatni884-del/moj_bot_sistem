# Session Fixes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix all issues discovered during the 2026-07-30 testing session.

**Fixes are independent** — can be worked on in parallel.

---

## Fix 1: Pokrenuti Godfather (8002)

**Files:** none (just start existing service)

- [ ] Start Godfather bot on port 8002:
  ```bash
  systemd-run --user --unit=godfather --description="Godfather bot" /home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin/python -m src.bot.godfather
  ```
- [ ] Verify: `curl -s http://localhost:8002/health`

---

## Fix 2: Implementirati `/dodaj_uslugu_zaposlenom` handler

**Files:**
- Create: `src/handlers/employee_services.py`
- Modify: `src/bot/child/main.py` (register handler)
- Test: `tests/unit/test_employee_services.py`

**Interfaces:**
- Consumes: `Employee`, `EmployeeService`, `Service` models, `_get_owner_id()` helper
- Produces: `cmd_add_employee_service` function

- [ ] Create test with failing assertion
- [ ] Implement handler (parse args `<employee_id> <service_id>`, verify both exist, create EmployeeService link)
- [ ] Register in main.py: `app.add_handler(CommandHandler("dodaj_uslugu_zaposlenom", cmd_add_employee_service))`
- [ ] Run tests
- [ ] Commit

---

## Fix 3: Ispraviti "Pranje kose" valuta u RSD

**Files:**
- Modify: direct DB update via SQL

- [ ] Run SQL update:
  ```sql
  UPDATE services SET currency = 'RSD', price = 650 WHERE id = 7;
  ```
- [ ] Verify in DB

---

## Fix 4: Wizard persistence (PicklePersistence)

**Files:**
- Modify: `src/bot/child/main.py`

- [ ] Add persistence to app builder:
  ```python
  from telegram.ext import PicklePersistence
  persistence = PicklePersistence(filepath="data/child_bot.pkl")
  app = Application.builder().token(token).persistence(persistence).build()
  ```
- [ ] Verify wizard survives restart

---

## Fix 5: "Message not modified" u booking_core.py

**Files:**
- Modify: `src/handlers/booking/booking_core.py`

- [ ] Add check before editMessageText: compare old vs new text
