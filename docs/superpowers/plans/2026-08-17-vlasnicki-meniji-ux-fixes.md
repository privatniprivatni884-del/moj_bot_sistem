# Vlasnički meniji — UX ispravke (6 fixeva): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Popraviti 6 nelogičnosti u menijima (vlasnik, zaposleni, klijent, `/pomoc`, submenu-ovi) koje su zabeležene u `docs/superpowers/backlog.md` (stavka "Meniji — nelogičnosti u navigaciji i labelima (UX)", 2026-08-17). Ukupno 6 fixeva, TDD, commit po tasku.

**Architecture:** Fixevi su lokalni — menjaju `src/bot/child/owner_menus.py`, `src/bot/child/handlers.py`, `src/bot/child/owner_views.py`, `src/bot/child/ui_labels.py`, `src/handlers/guidance.py`, `src/handlers/guidance_employee_view.py`, `src/commands/spec_data.py`. Ne menja se DB šema, ne menjaju se `CommandSpec`-ovi niti handleri komandi.

**Tech Stack:** Python 3.12, python-telegram-bot (InlineKeyboard/callback), pytest (unittest.mock), ruff.

## Global Constraints

- TDD: test se piše prvo, pokaže da pada, pa minimalan kod, pa test prolazi.
- Ceo suite zelen pre commit-a: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
- Pokrivenost ≥ 90% (`--cov-fail-under=90` u `pyproject.toml`); nova funkcija ne sme da obori ukupnu.
- `ruff check src/ tests/` čisto.
- Korisnički vidljive poruke: srpski.
- Fajl limit: `src/**/*.py` ≤ 400 linija.
- Commit style: conventional (e.g. `fix(meni): predstojeci termini otvaraju stvarne termine`), pre-commit hook pokrenuti preko `PATH=$PWD/.venv/bin:$PATH`.
- Ovaj plan se izvršava NAKON (ili paralelno sa) plana `2026-08-17-menu-intro-implementacija.md`; to dvoje su nezavisni u fajlovima koje menjaju (menu-intro: `src/handlers/command_wizard.py` + `spec_data_child.py`; ovaj plan: srcd-meniji/guidance) — mogu se raditi u bilo kom redosledu.

---

### Task 1: Fix 1 — "📅 Predstojeći termini" otvara stvarne predstojeće termine

**Files:**
- Modify: `src/bot/child/owner_menus.py` (`_termini_keyboard`, dodati `_sub_termini_keyboard` ako treba)
- Modify: `src/bot/child/handlers.py` (`handle_owner_submenu_callback`)
- Test: `tests/unit/test_menu.py`

**Problem:** Dugme "📅 Predstojeći termini" (`_termini_keyboard()`, owner_menus.py:34) šalje `sub:termini` → `handle_owner_submenu_callback` → `_owner_command_keyboard("termini")`, a `_OWNER_CATEGORIES["termini"] = ["klijenti"]` → otvara listu klijentskih komandi (Moji klijenti, Klijent, pretraga, označi dolazak, neostvareni zahtevi), ne predstojeće termine.

**Fix design:** Dva dugmeta:
1. "📅 Predstojeći termini" → novi callback `sub:list_termini` koji renderuje stvarne predstojeće termine vlasnika.
2. "👤 Klijenti" → ostaje `sub:termini` (klijentske komande ostaju dostižne, samo sa poštenim naslovom).

U `handle_owner_submenu_callback` dodati granu za `sub:list_termini`:
```python
if section == "list_termini":
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await query.edit_message_text("Baza nije dostupna.", reply_markup=close_markup())
        return
    text = await _owner_appointments_text(sm, owner_id, None)
    if text is None:
        await query.edit_message_text("Nema predstojećih termina.", reply_markup=close_markup())
        return
    await query.edit_message_text(text, reply_markup=close_markup())
    return
```
`_owner_appointments_text` je u `src/bot/child/owner_appointments.py`; `close_markup` u `src/bot/child/ui_labels.py`.

- [ ] **Step 1: Write a failing test** — u `tests/unit/test_menu.py`:
  - `test_termini_keyboard_has_clients_and_list_buttons`: `_termini_keyboard()` sadrži `sub:list_termini` i `sub:termini`.
  - `test_sub_list_termini_empty`: callback `sub:list_termini` sa `_sessionmaker=None` → `edit_message_text` sa "Baza nije dostupna."
  - `test_sub_list_termini_no_appointments`: mock `_owner_appointments_text` vraća `None` → "Nema predstojećih termina."
  - `test_sub_list_termini_renders_appointments`: mock vraća tekst → `edit_message_text` sa tim tekstom i `reply_markup`.
- [ ] **Step 2: Run the test, confirm it fails** (pogledaj da padne zbog `sub:list_termini` koje ne postoji).
- [ ] **Step 3: Minimal implementation** — izmena `_termini_keyboard` i handler grane.
- [ ] **Step 4: Run the test, confirm it passes; run full menu tests** (`pytest tests/unit/test_menu.py -q`).
- [ ] **Step 5: Run the whole suite + ruff; commit** (`fix(meni): predstojeci termini otvaraju stvarne termine`)

---

### Task 2: Fix 2 — "◀️ Nazad" iz Usluge/Izveštaji vodi na glavni meni

**Files:**
- Modify: `src/bot/child/owner_menus.py` (dodati `_owner_return_keyboard(section)` ili mapu)
- Modify: `src/bot/child/handlers.py` (`handle_owner_submenu_callback` back grana, redovi 228–231)
- Test: `tests/unit/test_menu.py`

**Problem:** `_owner_command_keyboard("usluge")` ima dugme `sub:back:usluge`; handler: ako origin **nije "termini"** → `_owner_podesavanja_keyboard()` (⚙️ Podešavanja). Jedino iz "termini" ide korektno nazad; iz "usluge"/"izvestaji" vodi na pogrešno mesto (Podešavanja). "zaposleni"/"raspored"/"uvoz"/"sistemsko" su deca Podešavanja pa im "Nazad" na Podešavanja i jeste ispravno.

**Fix design:** U back grani handlera:
```python
if section.startswith("back"):
    origin = section.split(":", 1)[1] if ":" in section else "podesavanja"
    if origin == "termini":
        kb, title = _termini_keyboard(), "📅 Termini:"
    elif origin in ("usluge", "izvestaji"):
        kb, title = _owner_glavni_keyboard(), "🏠 Glavni meni:"
    else:
        kb, title = _owner_podesavanja_keyboard(), "⚙️ Podešavanja:"
    await query.edit_message_text(title, reply_markup=kb)
    return
```
gde `_owner_glavni_keyboard()` vraća inline dugmad koja predstavljaju vlasnički glavni meni (termini/usluge/izvestaji/podesavanja + close) i koji se otvaraju kroz `sub:glavni:*` callbacks. Dodati grane u `handle_owner_submenu_callback` za `sub:glavni:termini` → termini, `sub:glavni:usluge`/`sub:glavni:izvestaji` → `_owner_command_keyboard`, `sub:glavni:podesavanja` → `_owner_podesavanja_keyboard`.

- [ ] **Step 1: Write failing tests**:
  - `test_back_from_usluge_renders_glavni`: `sub:back:usluge` → naslov "🏠 Glavni meni:" + dugmad `sub:glavni:*`.
  - `test_back_from_izvestaji_renders_glavni`: isto za `sub:back:izvestaji`.
  - `test_back_from_zaposleni_still_renders_podesavanja`: `sub:back:zaposleni` → "⚙️ Podešavanja:" (zadržano ponašanje).
  - `test_glavni_podesavanja_opens_podesavanja`: `sub:glavni:podesavanja` → dugmad `sub:zaposleni`.
  - `test_glavni_usluge_opens_usluge`: `sub:glavni:usluge` → `cmdw:add_service` u dugmadima.
- [ ] **Step 2: Run, confirm fail.**
- [ ] **Step 3: Minimal implementation** — `_owner_glavni_keyboard()` + handler grane.
- [ ] **Step 4: Run test_menu, confirm pass.**
- [ ] **Step 5: Whole suite + ruff; commit** (`fix(meni): nazad iz usluge/izvestaja vodi na glavni meni`)

---

### Task 3: Fix 3 — employee `/pomoc` "📅 Moji termini" → `show_employee_appointments`

**Files:**
- Modify: `src/handlers/guidance.py` (`_handle_employee_help_action`, red 266–269)
- Modify: `src/handlers/guidance_employee_view.py` (`show_employee_appointments`, red 134–185)
- Test: `tests/unit/test_guidance.py`, `tests/unit/test_guidance_owner.py` (ako je relevantno)

**Problem:** guidance.py:266–269 — employee action "appointments" poziva `show_my_appointments` (cancel.py:139) koji filtrira `Appointment.client_telegram_id == user.id` (klientski tok). Zaposleni u glavnom meniju "📅 Moji termini" (`show_employee_appointments`) vidi termine dodeljene njemu. Kroz `/pomoc` vidi klijentsku (najverovatnije praznu) listu.

**Fix design:** Zameniti poziv sa `show_employee_appointments` (već importovan u guidance.py:14). `show_employee_appointments` koristi `update.message.reply_text` — u callback kontekstu `/pomoc` se šalje preko `query.edit_message_text`. Prilagoditi `show_employee_appointments` da radi u oba konteksta (poruka + callback), slično kao `show_employee_services` (koristi `_reply`/edit u callback kontekstu). Najjednostavnije: lokalni `_reply(text, reply_markup=None)` helper unutar funkcije koji bira između `update.callback_query.edit_message_text` i `update.message.reply_text`.

- [ ] **Step 1: Write failing tests**:
  - U `test_guidance.py`: `test_employee_help_appointments_uses_employee_view` — patch `src.handlers.guidance.show_employee_appointments`, pozvati `_handle_employee_help_action(update, ctx, "appointments")`, proveriti da je pozvan; više ne sme da koristi `show_my_appointments`.
  - `test_show_employee_appointments_callback_edits` — callback update: proveriti `callback_query.edit_message_text`.
  - `test_show_employee_appointments_message_replies` — message update: `update.message.reply_text` (zadržano ponašanje).
- [ ] **Step 2: Run, confirm fail** (stari test `TestEmployeeHelpActionAppointments` verovatno treba promeniti da ne koristi `show_my_appointments`).
- [ ] **Step 3: Minimal implementation.**
- [ ] **Step 4: Run test_guidance, confirm pass.**
- [ ] **Step 5: Whole suite + ruff; commit** (`fix(pomoc): zaposleni vide svoje termine u /pomoc`)

---

### Task 4: Fix 4 — ukloniti mrtav kod

**Files:**
- Modify: `src/bot/child/owner_views.py` (obrisati `show_owner_services_menu`, `show_owner_settings`, `show_owner_reports`)
- Modify: `src/bot/child/handlers.py` (ukloniti importe/reexporte `show_owner_*`, red 19–21)
- Modify: `src/bot/child/__init__.py` (ukloniti reexport `show_owner_*`, red 21–23)
- Modify: `src/bot/child/owner_menus.py` (ukloniti `_OWNER_CATEGORIES["blokade"]`)
- Test: `tests/unit/test_menu.py` (ukloniti `TestOwnerMenuTexts` i `_owner_categories("blokade")`)

**Problem:** `show_owner_services_menu`, `show_owner_settings`, `show_owner_reports` (owner_views.py) — u `src/` ih niko ne zove (samo import + re-export); koriste ih samo testovi. `_OWNER_CATEGORIES["blokade"]` — nema dugmeta koje vodi na sekciju "blokade"; blacklist je dostižan kroz "sistemsko".

- [ ] **Step 1: Write/update tests** — ukloniti `TestOwnerMenuTexts` (test_menu.py 405–461) i `assert _owner_categories("blokade") == ["blacklist"]` (test_menu.py:535). Zameniti sa testom da `_owner_categories("blokade") == []` (ili samo ukloniti).
- [ ] **Step 2: Run test_menu, confirm the removal first fails only if leftover references.** Najpre ukloniti reference u testu, pa pokrenuti da vide koji testovi i dalje referenciraju mrtve funkcije.
- [ ] **Step 3: Minimal implementation** — obrisati funkcije, importe, reexporte, kategoriju.
- [ ] **Step 4: Run whole suite + ruff.**
- [ ] **Step 5: Commit** (`chore(meni): uklonjen mrtav kod iz vlasnickih menija`)

---

### Task 5: Fix 5 — objediniti labele (jedan izvor istine)

**Files:**
- Modify: `src/commands/spec_data.py` (`MENU_LABELS`)
- Modify: `src/bot/child/ui_labels.py` (`BUTTON_LABELS`)
- Test: `tests/unit/test_ui_labels.py`, `tests/unit/test_spec_data.py` (ako postoji)

**Problem:** MENU_LABELS (spec_data.py) i BUTTON_LABELS (ui_labels.py) oba definišu overlapping ključeve ("services"/"usluge", "my_appts"/"my_appointments", "book", "cancel"...) sa različitim tekstovima istih pojmova (npr. "📋 Usluge" vs "🛠 Usluge").

**Fix design:** Odrediti mapiranje ključeva između dva dict-a i obezbediti da se za zajednički pojam koristi ISTI tekst iz JEDNOG izvora. Preporuka:
- `src/commands/spec_data.py` = kanonski izvor za NAMENE komandi (commmand names), a `src/bot/child/ui_labels.py` = kanonski izvor za UI naslove dugmadi.
- Preusmeriti tamo gde je semantički isto: "usluge" (MENU_LABELS, vlasnički meni) i "services" (BUTTON_LABELS) — zajedničko ime "🛠 Usluge"; "moji termini"/"my_appts" i "my_appointments" — zajedničko "📅 Moji termini".
- Konkretno: u `spec_data.MENU_LABELS` za sr/en ključeve usvojiti tekst iz `BUTTON_LABELS` tamo gde je to isti pojam, i dodati test koji proverava da za mapirane parove tekstovi odgovaraju MENU_LABELS ↔ BUTTON_LABELS.

Upozorenje: `MENU_LABELS` se koristi za `registry.build_menu` (reply keyboard), a `BUTTON_LABELS` za inline — numerički testo-mapping mora biti jednoznačan.

- [ ] **Step 1: Write failing tests** — u `test_ui_labels.py`: za svaki (menu_key, button_key) par koji je "isti pojam", `BUTTON_LABELS[button_key][lang] == MENU_LABELS[menu_key][lang]` za oba jezika (mapa parova se definiše u testu).
- [ ] **Step 2: Run, confirm fail** zbog "📋"/"🛠" razlike.
- [ ] **Step 3: Minimal implementation** — uskladiti tekstove u `spec_data.MENU_LABELS` (izvor istine za tekstove comune pojmove).
- [ ] **Step 4: Run test_ui_labels + test_menu, confirm pass.**
- [ ] **Step 5: Whole suite + ruff; commit** (`refactor(meni): jedinstveni izvor labela menija i dugmadi`)

---

### Task 6: Fix 6 — klijent `/pomoc` tekst odgovara navigaciji

**Files:**
- Modify: `src/handlers/guidance.py` (`_handle_client_help_action`, red 278–281)
- Test: `tests/unit/test_guidance.py`

**Problem:** guidance.py:278–281 — `help:client:book` kaže "Pošaljite /start da započnete zakazivanje."; `help:client:cancel` kaže "Pošaljite /otkazi". Ali `/otkazi` je **hidden** komanda, a realno se zakazuje/otkazuje preko menija (dugme "📅 Zakaži termin" → `on_menu_text`, i "❌ Otkaži termin" → `cancel_apt`).

**Fix design:** Tekstovi se menjaju na:
- book: "Pritisnite 📅 'Zakaži termin' u meniju ispod."
- cancel: "Pritisnite ❌ 'Otkaži termin' u meniju ispod."

- [ ] **Step 1: Write failing tests** — u `test_guidance.py`: `test_client_help_book_text_matches_navigation` i `test_client_help_cancel_text_matches_navigation` (očekivani novi tekst).
- [ ] **Step 2: Run, confirm fail.**
- [ ] **Step 3: Minimal implementation** — izmena tekstova.
- [ ] **Step 4: Run test_guidance, confirm pass.**
- [ ] **Step 5: Whole suite + ruff; commit** (`fix(pomoc): tekst klijentske pomoci prati meni navigaciju`)

---

## Acceptance Criteria

- [ ] Sitni suite zelen: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
- [ ] Coverage ≥ 90% (`pytest --cov` / `--cov-fail-under=90`)
- [ ] `ruff check src/ tests/` čisto
- [ ] 6 backlog checklista stavki "Meniji — nelogičnosti u navigaciji i labelima (UX)" u `docs/superpowers/backlog.md` pređu u `[x]` (posle poslednjeg taska, kao deo Task 7/čist-komita)
- [ ] Nema mrtvog koda: `grep -rn "show_owner_services_menu|show_owner_settings|show_owner_reports" src/` prazan

---

### Task 7: Backlog checklista update

**Files:**
- Modify: `docs/superpowers/backlog.md` (stavka "Meniji — nelogičnosti u navigaciji i labelima (UX)" → potvrditi 6 podstavki i glavnu checklistu `[x]`)

- [ ] **Step 1:** Ažurirati checklistu na `[x]`.
- [ ] **Step 2:** Commit (`docs(backlog): vlasnicki meniji UX fixevi zavrseni`)