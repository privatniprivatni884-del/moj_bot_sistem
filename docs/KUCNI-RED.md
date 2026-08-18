# Kućni red — moj_bot_sistem (dopune i odluke)

Ovaj dokument **ne duplira postojeća pravila** — samo dodaje odluke koje nedostaju
i mapira na ono što već postoji. Postojeća pravila su izvor istine za svoju oblast.

Status: **DRAFT** — na pregledu vlasnika.

## 0. Dijagnoza i plan implementacije (2026-08-06)

### 0.1 Dijagnoza: zašto se pravila ne primenjuju
Pravila postoje ali se ignorišu jer **nisu auto-učitana ni sprovedena**:

- `AGENTS.md` se auto-injektuje u kontekst, ali **samo referencira** pravila umesto da ih sadrži.
- `.opencode/rules/ecc/*.md` se **ne injektuju** u kontekst (mora ručno čitanje).
- `code-review` skill (`skills/code-review/SKILL.md`) **nije registrovan** u `skill` alatu.
- Nema `opencode.json` u projektu, nema pre-commit, nema CI.
- `pyproject.toml` nema `--cov-fail-under` → suite ne pada kad coverage padne.
- Zaključak: **mehanizam je univerzalan** (način učitavanja pravila u OpenCode-u), sadržaj je projektno-specifičan. Rešenje u 2 nivoa: lokalno (ovaj projekat) → globalno (svi projekti).

### 0.2 Trenutno stanje (snapshot)
- Benchmark: **69 → 78/100 (B)** — urađeni split-ovi 3 fajla (`guidance.py` 432→318, `importer/execute.py` 503→242, `bulk_import/__init__.py` 529→268), backup (`backups/` + `.sql.gz`, dodato u `.gitignore`), sužen security grep u `benchmark.sh`. Ceo suite: 1576 passed / 6 skipped.
- Preostalo >400: `schedule_override.py` (704) — MEDIUM rizik, radi se pažljivo uz calendar testove.
- Necommitovane izmene na `dev` (split-ovi + backup + benchmark.sh + .gitignore + KUCNI-RED).
- Otvoreno za vlasnika: cron za backup (pokazuje na drugi projekat), dep upgrade-i (major = rizik).

### 0.3 Plan implementacije (kako se pravila primenjuju automatski)
**Faza 1 — lokalno (ovaj projekat):**
1. `AGENTS.md` — upisati ključna pravila direktno (test obavezan, review pre merge-a, coverage ≥90, fajl ≤400, odluke vlasnika za deps/cron/bazu, link na ovaj dokument).
2. `pyproject.toml` — `--cov-fail-under=90` (suite pada ako coverage padne).
3. `scripts/check_house_rules.sh` — file-size, `.env` tracking, secrets grep, health ledger, coverage (merge-gate).
4. `opencode.json` — `instructions` (AGENTS.md + ECC pravila) + `skills.paths` — pravila u kontekstu svake sesije.
5. pre-commit hook (ruff + secrets + file-size).

**Faza 2 — globalno (posle validacije):**
- `~/.config/opencode/AGENTS.md` — univerzalna procesna pravila.
- Receptura dokumentovana i primenljiva na bilo koji projekat.

**Napomena:** izmene config-a/skill-ova važe od sledeće sesije (restart opencode-a); AGENTS.md/skriptovi se primene pri sledećem pokretanju.

## 1. Šta već postoji (referenca, ne ponavljati)

| Tema | Lokacija |
|------|----------|
| Git flow, commit format, branch → dev → main | `.opencode/rules/ecc/GIT-WORKFLOW.md` |
| Code review (Standards + Spec, Iron Law, severity, blokada merge-a) | `.opencode/skills/code-review/SKILL.md` |
| Kod stil: KISS/DRY/YAGNI, imutabilnost, imenovanje, error handling | `.opencode/rules/ecc/CODING-STYLE.md` |
| Python stil: PEP 8, type hints, async | `.opencode/rules/ecc-python/CODING-STYLE.md` |
| Veličina fajla: 200–400, max 800 | `.opencode/rules/ecc/CODING-STYLE.md` |
| Testiranje: TDD, AAA, coverage ≥ 80% | `.opencode/rules/ecc/TESTING.md` |
| Sigurnost: secreti, `.env`, bandit, SQL parametri | `.opencode/rules/ecc/SECURITY.md` |
| Obrasci: Repository / Service Layer / Handler, dataclasses | `.opencode/rules/ecc/PATTERNS.md`, `ecc-python/PATTERNS.md` |
| Radni proces, sprintovi, Definition of Done, subagenti | `.opencode/RADNI-PROCES.md` |
| "Svaka akcija ima test" + "review pre merge-a" | `AGENTS.md` |
| Spec/plan pre koda, status "realizovano" | `plan.md`, `docs/plans/` |

## 2. Nova pravila i odluke (delta)

### 2.1 Pokrivenost — podići floor na ≥ 90%
- `ecc/TESTING.md` traži 80%; benchmark nagrađuje 95 (15p) / 90 (12p). Trenutno smo 93%.
- Floor: **≥ 90%** (`--cov-fail-under=90`). Nova funkcija ne sme da obori ukupnu — nedostajuće linije se pokrivaju u istom task-u.

### 2.2 Veličina fajla — automatski enforcement
- Pravilo 200–400 postoji u `ecc/CODING-STYLE.md`, ali se ne primenjuje.
- Provera u `check_house_rules.sh`: **src `*.py` > 400 linija → FAIL**. Novi fajl preko 400 se ne prima; postojeći se planira za split.

### 2.3 Zavisnosti — kadenca
- **Mesečno:** refresh patch/minor + ceo suite + ruff.
- **Major upgrade = odluka vlasnika** + plan + pun suite + sigurnosni round-trip (posebno `cryptography` — token enkripcija; `pydantic-core` — sinhronizovano sa pydantic).
- Kritične runtime zavisnosti pinovati (`==`) u `pyproject.toml`.

### 2.4 Ops / backup
- Noćni backup: cron na `scripts/backup.sh` (provera da kontejner radi, log grešaka).
- **Rotacija:** čuvaj poslednjih 14 fajlova.
- **Mesečni restore-verify** u privremenu bazu (backup koji se ne restore-uje je bezvredan).
- `scripts/check_system.sh` pri svakoj operativnoj promeni.

### 2.5 Health-score stražar
- Ledger: `docs/health-score.md` — red, datum, score, Δ vs prethodni.
- **Gate:** score < 80 **ili** regresija bilo kog metrika → blokira merge dok se ne objasni/ispravi.
- Pokreće se pre svakog merge-a (uz code review).

### 2.6 Odlučivanje o rizicima
Vlasnik odobrava (agent ne):
- major dep upgrade-i, promene crontab-a, arhitektonski zahvati, sve što dira pravu bazu, brisanje podataka.
- Agent prezentuje rizike sa severitetom pre zahvata; **fail-fast**; review izveštaj: `"Review čist"` ili `"Nađeno X problema, evo detalja"`.

### 2.7 Nivo verifikacije tvrdnji
- **Potvrđeno** = provereno izvršavanjem (test, komanda, fajl, log, env procesa).
- **Procena/preporuka** = zaključak bez nezavisne provere.
- **Ne prikazuj pretpostavku kao potvrđenu činjenicu** — uvek označi nivo verifikacije u odgovoru.
- Pre tvrdnje o konfiguraciji/environmentu: proveriti stvarno stanje (npr. env procesa, učitani fajlovi), ne samo izvesti zaključak iz parcijalnih dokaza.

### 2.8 Obavezna analiza pre implementacije (reper odluka)
Pre početka/potvrde bilo kog plana ili veće izmene izvršiti eksplicitnu **analizu konzistentnosti** i zabeležiti je kao "reper" u relevantni dokument (plan/spec):
- proveriti stanje šeme/migracija — nova kolona na postojeću tabelu zahteva guarded-ALTER (create_all ne dodaje kolone);
- proveriti da li spec/docs/kod nisu u kontradikciji sa planiranom izmenom — zastarele sekcije se koriguju istim commit-om, ne puštaju se da ostanu netačne;
- identifikovati i zabeležiti ključne dizajn odluke i **zašto** — ne pretpostavljati;
- označiti nivo verifikacije tvrdnji (vidi 2.7);
- "reper" (obrazloženje) ide u isti fajl kao plan/spec, uz ažuriranje backlog-a; ne uvoditi novi dokument osim ako se eksplicitno planira.

## 3. Enforcement (kako se primenjuje)

- `scripts/check_house_rules.sh`:
  1. nijedan `src/*.py` > 400 linija;
  2. `.env` nije git-trackovan;
  3. benchmark security grep = 0 pogodaka u `src/`;
  4. ledger `docs/health-score.md` postoji i score ≥ 80;
  5. coverage floor (izveštaj).
- `pyproject.toml`: ruff + pytest coverage konfiguracija (floor ≥ 90).
- `AGENTS.md`: kratka sekcija "Kućni red" + link na ovaj dokument.

## Prioriteti (trenutno otvoreno)

1. Finalizovati ovaj dokument (DRAFT → vlasnik potvrdi).
2. Implementirati enforcement (tačka 3).
3. Ops: cron + rotacija + restore-verify (tačka 2.4).
4. Dep: mesečna kadenca (tačka 2.3).
5. Smanjiti `schedule_override.py` ispod 400 (tačka 2.2) — MEDIUM rizik, radi se pažljivo uz calendar testove.
