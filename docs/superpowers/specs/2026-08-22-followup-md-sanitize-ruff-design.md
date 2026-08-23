# Dizajn: Follow-up cleanup — Markdown sanitizacija + ruff do nule

**Datum:** 2026-08-22
**Status:** Odobreno (vlasnik), u realizaciji
**Poreklo:** follow-up liste sa finalnog review-a Delatnost sistema

## 1. Markdown sanitizacija display_name/name/location

**Problem:** vlasnički stringovi iz template TOML-a (`display_name`, template `name`,
`location`) interpoliraju se u poruke sa `parse_mode="Markdown"`; karakteri `` ` ``, `*`,
`_`, `[` ломе рендеровање (neočekivan bold/italic/link ili Telegram API greška).

**Rešenje:** helper `_md_escape(text: str) -> str` u `src/godfather/telegram/formatters.py`
— bekslash-eskejpe znakova `` ` * _ [ `` — primenjen na:
- `format_templates`: display_name (l.88)
- `format_template_detail`: name (l.102) i location (l.104)

**Testovi:** `format_templates` i `format_template_detail` sa vrednostima koje sadrže
`_` i `*` → izlaz sadrži eskejpane verzije; postojeći format testovi ostaju zeleni
(`test_godfather_telegram_formatters.py`).

## 2. ruff do nule (ceo repo)

**Stanje:** 12 grešaka van `src/` opsega huka.
**Rešenje:**
1. `ruff check . --fix` — rešava 6 auto-fixable (I001/E401/F401/F541/W292)
2. `pyproject.toml [tool.ruff.lint.per-file-ignores]`: `"alembic/env.py" = ["E402"]`,
   `"monitors/*" = ["E402"]` (sys.path-before-import obrazac, namerna izuzetka)
3. Ručno: `F841` neiskorišćena `tt` (alembic migracija) — obrisati liniju;
   `E741` `l` (monitors/summary.py) — preimenovati u `line`

**Verifikacija:** `ruff check .` → "All checks passed!"; pun suite zelen.

## Van opsega

- `/api/templates/{name}` raw TOML nit (kozmetika, posebno ako zatreba)
- MarkdownV2 migracija parse moda (legacy Markdown je dovoljan za sada)
