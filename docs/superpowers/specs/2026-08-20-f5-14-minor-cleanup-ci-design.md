# Design: F5-14 Minor cleanup + check_labels u GH Actions

- **Datum:** 2026-08-20
- **Status:** Odobren za implementaciju
- **Tip:** Čišćenje mrtvog koda (follow-up na F5-14) + CI gap-popuna

## Kontekst i problem

Finalni code review F5-14 (father crew konsolidacija) identifikovao je 4 minor
nalaza (neblokirajući). Korisnik je odobrio rešavanje 3 od njih + popunu CI-ja.

## Obim

### 1. Ukloniti orfan modele `AIInsight` / `AIDecision`

Stare ORM klase u `src/models/father.py` (linije 23-43) mapiraju na tabele
`ai_insights` / `ai_decisions` u father šemi. Niko ih više ne čita ni piše u kodu:

- Pisac je bio stari `_crew_loop` → `crew_db.save_decision` (uklonjen u F5-14);
  poslednji upis u `ai_decisions` bio je 2026-08-19 19:49 (pre pada servisa).
- Novi tok koristi `AiInsight` / `AiDecision` → tabele `f_ai_insights` /
  `f_ai_decisions`.
- Jedini preostali korisnici starih klasa su re-eksporti u `src/models/__init__.py`.

**Akcija:**
- Ukloniti klase `AIInsight` i `AIDecision` iz `src/models/father.py`.
- Ukloniti re-eksporte iz `src/models/__init__.py` (import + `__all__`).
- **NE brisati DB tabele** `ai_insights` / `ai_decisions` — migracije ih kreiraju
  (testovi `tests/unit/test_alembic.py` to proveravaju i i dalje prolaze),
  a 13.993 istorijska reda u `ai_decisions` ostaju netaknuta.

### 2. Superseded-note u context docs

`docs/crewai-architecture-context.md` (sekcija ~330-359) i
`docs/analiza-komunikacije.md` (sekcija ~67-77) i dalje opisuju stari
`_crew_loop` / stare crew module kao aktivne. Ne raditi rewrite — dodati
jasnu napomenu iznad tih sekcija:

```
> **SUPERSEDED (2026-08-20):** ovaj tok je uklonjen u F5-14.
> Vidi `ai_monitor_loop` (`src/crews/father/monitor.py`) i
> `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`.
```

### 3. Ispraviti spec brojku (40 → 70 testova)

U `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`,
Neto uticaj sekcija: "40 testova" nije tačno — stvarno je uklonjeno **70
kolektovanih testova** (parametrizovani `test_scope_filter.py` proširuje se na
39). Ažurirati i "Ažuriramo" red po potrebi.

### 4. Dodati `check_labels` u GH Actions

`scripts/ci.sh` već poziva `check_labels.py`, ali `.github/workflows/ci.yml`
GA NEMA taj step. Dodati u `test` job, posle "Verify commands":

```yaml
      - name: Check labels
        run: python scripts/check_labels.py
```

e2e testovi ostaju lokalno (korisnikova odluka) — automatski se skipuju bez
`BOT_ID`.

## Van obima

- e2e u CI — korisnik odlučio da ostaje lokalno.
- Rewrite context docs — samo nota.
- DROP starih tabela — korisnik odlučio da ostaju (istorija).

## Testiranje / verifikacija

1. Cela test suite (baseline 2248 passed / 7 skipped).
2. `./.venv/bin/python -m ruff check src/models/father.py src/models/__init__.py`.
3. `python scripts/check_labels.py` — exit 0.
4. YAML lint za `.github/workflows/ci.yml` (validan YAML, identacija konzistentna).
5. `bash scripts/check_house_rules.sh --quick` — 0 FAIL.
6. Potvrditi da `import src.models` radi bez greške (re-eksporti ispravni).

## Zabeleženo u backlogu

- Stavka/nalaz "orfan AIInsight/AIDecision" — Završeno (commit ref posle plana).
- CI gap "check_labels u GH Actions" — Završeno.