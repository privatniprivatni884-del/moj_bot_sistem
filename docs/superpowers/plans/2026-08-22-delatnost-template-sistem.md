# Delatnost/Template sistem Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Uvesti `name` (naziv delatnosti) u sve template-e i prikazivati ga kroz Telegram komande, web UI i API, uz `template_id` kao nepromenljiv kanonički ključ.

**Architecture:** Template TOML je jedini izvor imena (`[bot].name`); svi prikazi rešavaju `id → name` u letu preko `get_template_list()`/`load_template()`. Child konfigi, DB kolone i forward i dalje nose isključivo `template_id`.

**Tech Stack:** Python 3.12, aiohttp + jinja2, python-telegram-bot, pytest (asyncio_mode=auto), ruff, TOML.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-08-22-delatnost-template-sistem-design.md`
- `template_id` se nikad ne menja i ne dodaje se u `_MERGEABLE_SCALARS` (`src/profile_loader.py`)
- `name` ne putuje u child konfige, DB ili forward — samo prikaz
- Fallback lanac prikaza: `name → template_id → "Nepoznat"`
- Sve poruke korisniku na srpskom; bez komentara u kodu osim ako je traženo
- Svaki fajl ≤400 linija (kućni red hook); ruff čist; commit po zadatku
- Testovi: `.venv/bin/python -m pytest`, async testovi bez markera (`asyncio_mode = "auto"`)

---

### Task 1: Regresioni test i commit `name` polja u template-ima

**Files:**
- Modify: `tests/unit/test_templates.py` (funkcija `test_load_template_returns_valid_toml`)
- Modify: `templates/*.toml` — već izmenjeni (11 fajlova ima `name`), samo se commituju

**Interfaces:**
- Consumes: ništa
- Produces: garantuje `[bot].name` postoji u svih 11 template-a — Task 2 i 3 se na to oslanjaju

- [ ] **Step 1: Dodaj aserciju u postojeći parametrizovani test**

U `tests/unit/test_templates.py`, funkcija `test_load_template_returns_valid_toml`, odmah posle
linije `assert bot["template"] == name` dodati:

```python
    assert bot.get("name"), f"{name} missing [bot].name"
```

- [ ] **Step 2: Pokreni testove**

Run: `.venv/bin/python -m pytest tests/unit/test_templates.py -q`
Expected: ALL PASS (izmene u TOML-ovima već postoje u radnom direktorijumu; test ih zaključava)

- [ ] **Step 3: Commit**

```bash
git add templates/ tests/unit/test_templates.py
git commit -m "feat(templates): name polje sa nazivom delatnosti u svih 11 template-a"
```

---

### Task 2: `get_template_list()` vraća `display_name` + warning

**Files:**
- Create: `tests/unit/test_godfather_services_templates.py`
- Modify: `src/godfather/services.py` (`get_template_list`, blok `result.append(...)`)

**Interfaces:**
- Consumes: `src.templates.list_templates`, `src.templates.load_template` (import unutar funkcije → patch targeti su `src.templates.*`)
- Produces: dict sa novim ključem `"display_name": str` (= `[bot].name` ili ID kao fallback); ostali ključovi (`name`=ID, `services_count`, ...) neizmenjeni

- [ ] **Step 1: Napiši failing testove**

Create `tests/unit/test_godfather_services_templates.py`:

```python
from __future__ import annotations

from unittest.mock import patch

from src.godfather.services import get_template_list


def _tpl(bot: dict) -> dict:
    return {"bot": bot}


async def test_display_name_from_bot_name():
    tpl = _tpl({"template": "frizer", "name": "Frizer", "services": [], "schedule": []})
    with (
        patch("src.templates.list_templates", return_value=["frizer"]),
        patch("src.templates.load_template", return_value=tpl),
    ):
        result = await get_template_list()
    assert result[0]["name"] == "frizer"
    assert result[0]["display_name"] == "Frizer"


async def test_display_name_falls_back_to_id_and_warns(caplog):
    tpl = _tpl({"template": "frizer", "services": [], "schedule": []})
    with (
        patch("src.templates.list_templates", return_value=["frizer"]),
        patch("src.templates.load_template", return_value=tpl),
        caplog.at_level("WARNING", logger="src.godfather.services"),
    ):
        result = await get_template_list()
    assert result[0]["display_name"] == "frizer"
    assert "[bot].name" in caplog.text
```

- [ ] **Step 2: Pokreni da bi pao**

Run: `.venv/bin/python -m pytest tests/unit/test_godfather_services_templates.py -v`
Expected: FAIL — `KeyError: 'display_name'`

- [ ] **Step 3: Implementacija**

U `src/godfather/services.py`, u petlji `get_template_list`, iznad `result.append(` dodati:

```python
            if not bot.get("name"):
                logger.warning(
                    "Template %s nema [bot].name polje - koristi se ID kao naziv", name
                )
```

a u `result.append({...})` odmah posle reda `"name": name,` dodati:

```python
                    "display_name": bot.get("name") or name,
```

- [ ] **Step 4: Pokreni da bi prošao**

Run: `.venv/bin/python -m pytest tests/unit/test_godfather_services_templates.py -v`
Expected: 2 PASS

- [ ] **Step 5: Commit**

```bash
git add src/godfather/services.py tests/unit/test_godfather_services_templates.py
git commit -m "feat(godfather): get_template_list vraca display_name uz warning za nedostajuce ime"
```

---

### Task 3: Telegram formatteri — lista i detalj

**Files:**
- Create: `tests/unit/test_godfather_telegram_formatters.py`
- Modify: `src/godfather/telegram/formatters.py` (`format_templates`; `format_template_detail` je već popravljen commitom `92f552e`, ovde se samo zaključava testovima)

**Interfaces:**
- Consumes: Task 2 dict (`display_name` garantovan, ali formatter mora biti defanzivan)
- Produces: string prikaza `/templates` oblika `• *Naziv* (id) — N servisa, M dana rasporeda`

- [ ] **Step 1: Napiši failing testove**

Create `tests/unit/test_godfather_telegram_formatters.py`:

```python
from __future__ import annotations

from src.godfather.telegram.formatters import (
    format_template_detail,
    format_templates,
)


def test_format_templates_shows_display_name_with_id():
    items = [
        {
            "name": "frizer",
            "display_name": "Frizer",
            "services_count": 3,
            "schedule_days": 6,
        }
    ]
    out = format_templates(items)
    assert "*Frizer* (frizer)" in out


def test_format_templates_dedup_when_display_equals_id():
    items = [
        {
            "name": "frizer",
            "display_name": "frizer",
            "services_count": 3,
            "schedule_days": 6,
        }
    ]
    out = format_templates(items)
    assert "*frizer*" in out
    assert "(frizer)" not in out


def test_format_templates_fallback_without_display_name():
    items = [{"name": "frizer", "services_count": 3, "schedule_days": 6}]
    out = format_templates(items)
    assert "*frizer*" in out


def test_detail_prefers_bot_name():
    data = {"bot": {"template": "frizer", "name": "Frizer"}}
    assert "*Frizer*" in format_template_detail(data)


def test_detail_falls_back_to_id_not_nepoznat():
    data = {"bot": {"template": "frizer"}}
    out = format_template_detail(data)
    assert "*frizer*" in out
    assert "Nepoznat" not in out


def test_detail_last_resort_nepoznat():
    assert "Nepoznat" in format_template_detail({"bot": {}})
```

- [ ] **Step 2: Pokreni da bi pao**

Run: `.venv/bin/python -m pytest tests/unit/test_godfather_telegram_formatters.py -v`
Expected: FAIL na prva 3 (lista), poslednja 3 PASS (detalj već implementiran)

- [ ] **Step 3: Implementacija `format_templates`**

U `src/godfather/telegram/formatters.py`, zameniti telo petlje u `format_templates`:

```python
    for t in templates:
        display = t.get("display_name") or t["name"]
        label = f"*{display}*" if display == t["name"] else f"*{display}* ({t['name']})"
        lines.append(
            f"\u2022 {label} \u2014 {t['services_count']} servisa, "
            f"{t['schedule_days']} dana rasporeda"
        )
```

- [ ] **Step 4: Pokreni da bi prošao**

Run: `.venv/bin/python -m pytest tests/unit/test_godfather_telegram_formatters.py -v`
Expected: 6 PASS

- [ ] **Step 5: Commit**

```bash
git add src/godfather/telegram/formatters.py tests/unit/test_godfather_telegram_formatters.py
git commit -m "feat(godfather): /templates lista prikazuje naziv delatnosti uz id"
```

---

### Task 4: Web UI stranice

**Files:**
- Modify: `src/godfather/templates/templates.html` (naslov kartice + meta linija)
- Modify: `src/godfather/templates/create_bot.html:15` (tekst opcije)
- Modify: `src/godfather/templates/publish_profile.html:17` (tekst opcije)

**Interfaces:**
- Consumes: Task 2 (`get_template_list` sada uvek vraća `display_name`; rute `web_ui.py:99,135,170` i `settings.py:87` prosleđuju dict-ove direktno u Jinja)
- Produces: vizuelni prikaz; forma i dalje šalje `t.name` (ID) kao vrednost

- [ ] **Step 1: templates.html kartica**

Zameniti `<h2>{{ t.name }}</h2>` (linija 7) sa:

```html
        <h2>{{ t.display_name }}</h2>
```

i u meta paragraf (linija 8-10) dodati ID na kraj:

```html
        <p style="color:#718096;font-size:0.85rem;margin-bottom:0.75rem;">
            {{ t.services_count }} servisa | {{ t.schedule_days }} dana rasporeda | ID: <code>{{ t.name }}</code>
        </p>
```

- [ ] **Step 2: create_bot.html dropdown**

Liniju 15 zameniti sa:

```html
                <option value="{{ t.name }}">{{ t.display_name }}</option>
```

- [ ] **Step 3: publish_profile.html dropdown**

Liniju 17 zameniti sa istim:

```html
                <option value="{{ t.name }}">{{ t.display_name }}</option>
```

- [ ] **Step 4: Regresione provere**

```bash
.venv/bin/python -m pytest tests/unit/test_godfather_services_web.py tests/unit/test_godfather_routes.py tests/unit/test_godfather_web_ui.py -q
```

Expected: ALL PASS (rute ne menjaju šemu podataka; Jinja dobija `display_name` iz Task 2)

Ručna potvrda (opciono, uz pokrenut servis): otvoriti `/templates`, `/create_bot`,
`/publish_profile` — naslovi i opcije prikazuju naziv delatnosti, forme rade kao pre.

- [ ] **Step 5: Commit**

```bash
git add src/godfather/templates/
git commit -m "feat(godfather): web ui prikazuje naziv delatnosti umesto id-ja"
```

---

### Task 5: Finalna provera i zatvaranje spec-a

**Files:**
- Modify: `docs/superpowers/specs/2026-08-22-delatnost-template-sistem-design.md` (samo status linija)

**Interfaces:**
- Consumes: svi prethodni taskovi
- Produces: spec u statusu Implementirano; CI zeleno

- [ ] **Step 1: Pun CI set**

```bash
.venv/bin/ruff check . && .venv/bin/python -m pytest tests/unit -q
```

Expected: ruff clean; svi unit testovi prolaze

- [ ] **Step 2: Flipuj status spec-a**

U spec fajlu promeniti liniju `**Status:** Odobreno (vlasnik), u implementaciji` u:

```markdown
**Status:** Implementirano (2026-08-22)
```

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/specs/2026-08-22-delatnost-template-sistem-design.md
git commit -m "docs(specs): delatnost/template sistem implementiran"
```
