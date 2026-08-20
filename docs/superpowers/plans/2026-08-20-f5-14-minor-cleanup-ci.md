# F5-14 Minor Cleanup + CI Gap — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rešiti 3 minor nalaza iz finalnog review-a F5-14 (orfan modeli, zastareli docs, spec brojka) i dodati `check_labels` step u GH Actions.

**Architecture:** Čišćenje mrtvog koda + dokumentacije + 1 YAML izmena u CI. Bez nove arhitekture. Stari `AIInsight`/`AIDecision` ORM klase se uklanjaju ali DB tabele ostaju (migracije ih kreiraju). Context docs dobijaju SUPERSEDED-notu umesto rewrite-a.

**Tech Stack:** Python 3.12, SQLAlchemy, GitHub Actions YAML, markdown.

## Global Constraints

- Test komanda (iz korena): `./.venv/bin/pytest tests/unit tests/scripts -p no:cacheprovider` — baseline 2248 passed / 7 skipped, coverage ≥ 90%.
- Ruff: `./.venv/bin/python -m ruff check <fajl>` — mora biti čist.
- NE brisati DB tabele `ai_insights`/`ai_decisions` — migracije ih kreiraju, `tests/unit/test_alembic.py` ih očekuje.
- Superseded-nota se dodaje, NE radi se rewrite context docs-a.
- Komit konvencija: `refactor(models): ...`, `docs(...): ...`, `ci: ...`.
- Pre-commit hook "kucni-red" prolazi (file-size, .env, secreti, ledger, ruff).

---

### Task 1: Ukloniti orfan modele `AIInsight` / `AIDecision`

**Files:**
- Modify: `src/models/father.py` (ukloniti klase na linijama 23-43)
- Modify: `src/models/__init__.py` (ukloniti importe i `__all__` unose)

**Interfaces:**
- Consumes: nema (klase nigde nisu korišćene osim re-eksporta).
- Produces: `src/models/father.py` više ne definiše `AIInsight`/`AIDecision`; `src.models` import se uvozi bez greške.

- [ ] **Step 1: Ukloniti klase iz `src/models/father.py`**

U `src/models/father.py` obrisati ceo blok od `class AIInsight(` do kraja `class AIDecision(` (linije 23-43), tj. obe klase uključno. Posle izmene prva klasa u fajlu treba da bude `BotQuestion`:

```python
# (posle izmene — ovo treba biti prva klasa u fajlu)
class BotQuestion(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_questions"
    __table_args__ = {"schema": FATHER_SCHEMA}
```

- [ ] **Step 2: Ukloniti re-eksporte iz `src/models/__init__.py`**

U `src/models/__init__.py`:
- U import bloku iz `src.models.father` ukloniti linije `AIDecision,` (red 25) i `AIInsight,` (red 28).
- U `__all__` listi ukloniti `"AIInsight",` (red 61) i `"AIDecision",` (red 62).

- [ ] **Step 3: Verifikovati da import radi**

Run: `./.venv/bin/python -c "import src.models; print('OK')"`
Expected: `OK` (bez greške).

- [ ] **Step 4: Proveriti da nema preostalih referenci na stare klase**

Run: `grep -rn "AIInsight\|AIDecision" src/ --include="*.py" | grep -v "AiInsight\|AiDecision"`
Expected: prazan izlaz (osim mogućih pogodaka u komentarima, što je OK).

- [ ] **Step 5: Ruff + ciljani testovi**

Run: `./.venv/bin/python -m ruff check src/models/father.py src/models/__init__.py`
Expected: `All checks passed!`

Run: `./.venv/bin/pytest tests/unit/test_alembic.py -p no:cacheprovider 2>&1 | tail -3`
Expected: PASS — migracije i dalje kreiraju `ai_insights`/`ai_decisions` tabele.

- [ ] **Step 6: Commit**

```bash
git add src/models/father.py src/models/__init__.py
git commit -m "refactor(models): uklonjeni orfan AIInsight/AIDecision (stare tabele ostaju)"
```

---

### Task 2: Superseded-note u context docs

**Files:**
- Modify: `docs/crewai-architecture-context.md` (iznad sekcije ~330 "Father u background petlji")
- Modify: `docs/analiza-komunikacije.md` (iznad sekcije ~67 "## 4. Ključne rupe (tokovi)")

**Interfaces:**
- Consumes: nema.
- Produces: oba fajla imaju jasnu napomenu da je opisani tok uklonjen.

- [ ] **Step 1: Dodati notu u `docs/crewai-architecture-context.md`**

U `docs/crewai-architecture-context.md`, neposredno iznad linije koja počinje `Father u background petlji:` dodati:

```markdown
> **SUPERSEDED (2026-08-20):** ovaj tok je uklonjen u F5-14.
> Vidi `ai_monitor_loop` (`src/crews/father/monitor.py`) i
> `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`.
```

- [ ] **Step 2: Dodati notu u `docs/analiza-komunikacije.md`**

U `docs/analiza-komunikacije.md`, neposredno iznad `## 4. Ključne rupe (tokovi)` dodati:

```markdown
> **SUPERSEDED (2026-08-20):** sekcije 4-5 opisuju stari `_crew_loop` / stare crew
> module koji su uklonjeni u F5-14. Vidi `ai_monitor_loop`
> (`src/crews/father/monitor.py`) i
> `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`.
```

- [ ] **Step 3: Verifikovati (grep nota)**

Run: `grep -rn "SUPERSEDED (2026-08-20)" docs/crewai-architecture-context.md docs/analiza-komunikacije.md`
Expected: 2 pogotka (po jedan u svakom fajlu).

- [ ] **Step 4: Commit**

```bash
git add docs/crewai-architecture-context.md docs/analiza-komunikacije.md
git commit -m "docs(context): SUPERSEDED-nota za stari _crew_loop tok (F5-14)"
```

---

### Task 3: Ispraviti spec brojku (40 → 70 testova)

**Files:**
- Modify: `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`

**Interfaces:**
- Consumes: nema.
- Produces: spec tačno dokumentuje broj uklonjenih testova.

- [ ] **Step 1: Ažurirati Neto uticaj sekciju**

U `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`, u sekciji "## Neto uticaj na testove" tabela, zameniti:

```markdown
| **Brišemo** | 40 (5 fajlova) | Testovi mrtvog `_crew_loop` + starih modula (owner_crew 7, client_crew 10, scope_filter 9, crew_db 10, father_crew 4) |
```

sa:

```markdown
| **Brišemo** | 70 (5 fajlova) | Testovi mrtvog `_crew_loop` + starih modula. Napomena: `test_scope_filter.py` ima 2 parametrizovana testa (20+12 slučajeva) pa se proširuje na 39 kolektovanih — ukupno 70, ne 40 `def test_` linija. |
```

Takođe zameniti red ispod:

```markdown
Neto: 39 testova manje, ali svaki izbrisani testira kod koji se uklanja — bez gubitka
```
sa:
```markdown
Neto: 69 testova manje (70 izbrisanih − 1 dodati regresioni), ali svaki izbrisani testira kod koji se uklanja — bez gubitka
```

- [ ] **Step 2: Verifikovati (grep)**

Run: `grep -n "70 (5 fajlova)\|69 testova" docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`
Expected: 2 pogotka.

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md
git commit -m "docs(spec): ispravljena brojka uklonjenih testova 40 -> 70 (parametrize)"
```

---

### Task 4: Dodati `check_labels` u GH Actions

**Files:**
- Modify: `.github/workflows/ci.yml` (u `test` job, posle "Verify commands")

**Interfaces:**
- Consumes: `scripts/check_labels.py` (već postoji, exit 0 kada su labele ispravne).
- Produces: GH Actions `test` job pokreće istu proveru labela kao `ci.sh`.

- [ ] **Step 1: Dodati step u `ci.yml`**

U `.github/workflows/ci.yml`, u `test` job, odmah posle "Verify commands" step-a (koji se završava linijom `run: python scripts/verify_commands.py`), dodati:

```yaml
      - name: Check labels
        run: python scripts/check_labels.py
```

Obratiti pažnju na identaciju: 6 razmaka (`      - name:`), komanda na sledećoj liniji sa 8 razmaka (`        run:`), tačno kao postojeći step-ovi.

- [ ] **Step 2: Verifikovati YAML**

Run: `./.venv/bin/python -c "import yaml; d=yaml.safe_load(open('.github/workflows/ci.yml')); assert 'Check labels' in [s.get('name') for s in d['jobs']['test']['steps']]; print('YAML OK + step prisutan')"`
Expected: `YAML OK + step prisutan`

- [ ] **Step 3: Verifikovati da check_labels radi**

Run: `./.venv/bin/python scripts/check_labels.py`
Expected: exit 0 (bez izlaza ili kratak sažetak, bez FAIL).

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: check_labels step u GH Actions (uskladjeno sa ci.sh)"
```

---

### Task 5: Verifikacija cele suite + house rules

**Files:**
- (nema izmena — samo verifikacija)

**Interfaces:**
- Consumes: sve iz Task 1-4.
- Produces: potvrda da je čitav sistem zelen.

- [ ] **Step 1: Pokrenuti celu test suite**

Run: `./.venv/bin/pytest tests/unit tests/scripts -p no:cacheprovider 2>&1 | tail -3`
Expected: `X passed, 7 skipped` gde X ≈ 2248, coverage ≥ 90%, bez FAIL.

- [ ] **Step 2: House-rules quick**

Run: `bash scripts/check_house_rules.sh --quick`
Expected: `PASS` na svim proverama (0 FAIL).

- [ ] **Step 3: git diff pregled**

Run: `git diff HEAD~5 --stat`
Expected: prikazuje 4 task fajla (models, 2 docs, spec, ci.yml) — potvrditi da su izmene tačno u planiranim fajlovima.