# Leaf-6 implementer brief — SI-3 v2 Task 6: Godfather Telegram `/kb_review`

## MANDATORY FIRST ACTION (2 min, ne preskači)
Pročitaj VERBATIM deo plana Task 6 u `docs/superpowers/plans/2026-09-11-si3-v2-completion.md`, linije 731–1005.
To je autoritativna spec-a (Steps 1–9: test, implementacija, registracija, CommandSpec, ruff, commit). Ovaj brief je
SINOPSIS + korekcije — plan ostaje ground truth.

## Recon faktovi (već verifikovani protiv HEAD git objekata — pouzdani, ne moraš iznova)
- `src/father/selfimprove/kb_review.py` (104 lin., KOMPLETAN, 0 NotImplementedError): `_get_review_item`@21,
  `review_approve(db_cfg, item_id, edited_answer=None, reviewer="owner")`@33, `review_reject(db_cfg, item_id, reviewer="owner")`@58,
  `build_digest(db_cfg)`@72 → returns `{"stats": {...}, "review_queue": [...], "cross_bot_review_queue": [...]}`.
- `src/father/selfimprove/review_ops.py`: `expire_old_reviews`@34 (re-export kroz father servis ako treba TTL).
- `src/godfather/telegram/auth.py`: `require_owner(update, context)` — baca izuzetak ako nije owner (ne vraća bool).
- `src/godfather/telegram/__init__.py` (180 lin.): `register_handlers(application)`; koristi `registry.names(...)`,
  `application.add_handler(CommandHandler(...))`, `CallbackQueryHandler(..., pattern=...)`, `MessageHandler(..., filters.TEXT & ~filters.COMMAND)`.
- `src/commands/spec_data_godfather.py`: `SPECS: list[CommandSpec]`; CommandSpec shape (REAL): `CommandSpec(id=..., bot="godfather", handler=..., names={"sr":..., "en":...}, category=..., help={"sr":..., "en":...})`. OBAVEZNO proveri da li CommandSpec ima `owner_only`/`conversation` kwargs na stvarnoj klasi — korektno primeni.
- Test fixtures `sm`, `db_cfg` postoje u `tests/unit/test_kb_review.py` — REUSE ih (ne redefiniši).

## Šta se pravi (RED → GREEN, isključivo TDD)
1. **Test** — `tests/unit/test_kb_review_telegram.py` (fail prvo, tvoj prvi commit korak):
   - `test_fmt_review_queue_renders_items` — feed `items` (proizvoljni dikti sa validnim ključevima), assert `count` i da
     format sadrži `answer`/`status` prikaz. Target import iz `src.godfather.telegram.kb_review` per plan Step 1-2.
   - `test_cmd_kb_review_requires_owner` — patch-uj auth da owner check radi; fake `update`/`context` sa
     `context.application.bot_data["db_cfg"]`; assert poziv `build_digest` + reply sadrži queue.
   - `test_kb_review_callback_approve` / `test_kb_review_callback_reject` — patch `review_approve`/`review_reject`; assert
     callback parsinga `kb_review:approve:<id>` / `kb_review:reject:<id>`.
   Prvo pokreni i vidi da PADNE (ReferencedImportError/ModuleNotFoundError) — ZABELEŽI crveni izlaz u izveštaj.
2. **Implementacija** — `src/godfather/telegram/kb_review.py` (novi, ≤400 lin.) po planu Step 3:
   handleri `cmd_kb_review`, `kb_review_callback` (approve/reject), po planu još i edit-handler (edited_answer flow)
   ako plan Step 3–4 to traži. Registruj u `src/godfather/telegram/__init__.py` po postojećem uzorku (Step 5).
3. **CommandSpec** — dodaj u `spec_data_godfather.py` za `/kb_review` (id="kb_review", godfather, owner-gated,
   conversation=False, sr/en opisi "Pregled predloga za KB"/"KB review queue"). Ne diraj postojeće SPECS.
4. **Father helper** — plan Step 4: ako plan traži re-export `format_review_item` iz `src/father/selfimprove/kb_review.py`,
   dodaj ga (drži 104→ ≤400 lin.). Ako implementacija može bez njega (formatira samo u godfather modulu) — ostavi father fajl netaknut.
   MANJE JE VIŠE: ne modifikuj father fajl osim ako plan to izričito traži.

## Kućna pravila (OBAVEZNA)
- Venv ISKLJUČIVO: `.venv/bin/pytest`, `.venv/bin/ruff`, `.venv/bin/python`. **NIKAD** ne pozivaj goli `pytest`/`ruff`/`python`.
- TDD red-first sa dokazanim crvenim izlazom; bez crvenog izlaza nema implementacije.
- `ruff check` na sve dirnute fajlove mora biti čist.
- Ne menjaš ništa van: `src/godfather/telegram/kb_review.py`, `src/godfather/telegram/__init__.py`,
  `src/commands/spec_data_godfather.py`, (opciono) `src/father/selfimprove/kb_review.py`, `tests/unit/test_kb_review_telegram.py`.
- REGRESIJA: pusti 407-oint postojećih unit testova vezanih za godfather/father (`tests/unit/test_kb_review.py` i bar
  susedne) — svi moraju ostati zeleni pre commita.
- Commit message (TAČNO): `feat(si3-v2): godfather /kb_review command with approve/reject callbacks`
- Staging: SAMO tvoje fajlove, `git add <lista>` (nikad `git add -A`/`.`). NEMOJ da diraš već postojeće staged/namenjene izmene drugih sesija.

## Izveštaj (final message — mora da sadrži)
1. `git log --oneline -1 <tvrdjeni commit>` → tačan hash.
2. `git show --stat <hash>` → tačan broj fajlova (mora = broju staged fajlova koje prijavljuješ).
3. Crveni izlaz (RED) — prva 3 failing testa.
4. Zeleni izlaz (GREEN) + rezultat regresije.
5. `ruff check` izlaz + `wc -l` po fajlu (≤400 za novo-kreirane, ≤181 za __init__.py ako ga menjaš strogo).
6. Ako ijedna od ovih stavki ne možeš da dokažeš iz izlaza alata — NAPIŠI TO GLAVNO, ne izmišljaj.
   (Reality-gate pravilo: orchestrator proverava tvoj hash protiv `git log` pre revejvera; fabricirani izveštaj = odbijanje.)
