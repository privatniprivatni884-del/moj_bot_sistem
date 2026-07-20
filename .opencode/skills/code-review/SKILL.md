---
name: code-review
description: Use before merging any branch into dev or main. Reviews changes along two independent axes — Standards (code quality, project conventions, security) and Spec (does the code match what the plan/spec/issue asked for).
---

# Code Review — Standards + Spec

**Trigger:** Automatski, pre svakog merge-a u `dev` ili `main`. Ne merge-ujem dok ne završim review i dobijem potvrdu.

Dvosna provera između `HEAD` i `merge-base` sa `dev`:

- **Standards** — code quality, konvencije projekta, security, testovi
- **Spec** — da li kod implementira plan/spec kako je dogovoreno

## Iron Law

```
NE MERGE-UJEM DOK NE ZAVRSIM CODE REVIEW
```

Bez obzira koliko je promena mala, koliko sam siguran da je sve u redu, ili koliko žurim — review je obavezan.

## Review Process

```
1. Odredi merge-base sa dev
2. Procitaj izmenjene fajlove + spec/plan (ako postoji)
3. Proveri Standards osu
4. Proveri Spec osu
5. Sastavi unified report sa severity
6. Prikazi report korisniku
7. Ako ima Critical/Important → NE MERGE-UJEM, trazim popravku, pa ponovni review
8. Ako je cisto → pitam korisnika: "Review cist. Zelis merge?"
9. Tek sa potvrdom → merge
```

## Standards Axis

- **Konvencije:** prati obrasce iz postojećeg koda (naming, struktura, importi)
- **Security:** bez token/env exposure, SQL injection prevention (SQLAlchemy parametri, ne f-stringovi), input validacija
- **Testovi:** svaka nova funkcija ima test; arrange-act-assert; nema test-only production koda
- **TDD:** da li je test napisan prvi? (proveri redosled commit-ova)
- **Async:** async/await korektno, nema blocking poziva u async kodu
- **Error handling:** graceful fallback, poruke na srpskom, logging pre crash-a
- **YAGNI:** nema mrtvog koda, nema spekulativnih feature-a
- **DRY:** nema duplikacije koja bi mogla u helper
- **i18n:** sve user-facing poruke idu kroz prevod, nisu hardkodirane

## Spec Axis

- **Plan coverage:** svaki zahtev iz plana/spec-a je implementiran
- **Scope discipline:** nema scope creep-a (ništa što nije u spec-u)
- **Edge cases:** boundary uslovi koje spec implicira
- **API contracts:** potpisi funkcija odgovaraju onome što ih konzumira
- **Data model:** migracije odgovaraju planiranoj šemi

## Severity

| Nivo | Značenje | Akcija |
|------|----------|--------|
| **Critical** | Bezbednosni propust, slom funkcionalnosti, kršenje spec-a | **BLOKIRA MERGE.** Mora se popraviti i re-review. |
| **Important** | Značajan quality issue, missing test, potencijalni bug | Preporučujem popravku pre merge-a. Ne merge-ujem dok se ne reši. |
| **Minor** | Stil, imenovanje, komentar | Zabeležiti za sledeći iteration. Ne blokira merge. |

## Integracija sa plan.md

Pre nego što obeležim task kao "done":
- [ ] Pokrenut code-review skill
- [ ] Standards osa: nema Critical/Important nalaza
- [ ] Spec osa: nema odstupanja od plana
- [ ] Izveštaj prikazan korisniku
- [ ] Korisnik potvrdio merge

## Red Flags — Ne merge-ujem ako:

- Nisam pokrenuo review
- Ima Critical/Important nalaza
- Korisnik nije potvrdio merge
- "Mala je promena, ne treba review"
- "Samo typo fix"
- "Već sam ručno proverio"
- "Žurim, merge-uj sad, posle ćemo review"

Sve ovo znači: **prvo review, pa merge. Nema izuzetaka.**
