# Plan: Zameniti preostale mock testove sa integracionim testovima

## ✅ ZAVRŠENO

## Trenutno stanje (POŠTO ZAVRŠENO)

| Fajl | Mock testova | Integracioni testovi | Status |
|------|--------------|---------------------|--------|
| `test_cross_template_analysis.py` | ~6 | 14 (integracioni) | ✅ **OBRISAN** - ima integracione zamene |
| `test_cross_template_api.py` | 2 | 17 (integracioni) | ✅ **OBRISAN** - ima integracione zamene |
| `test_cross_template_assignment.py` | ~8 | 8 (integracioni) | ✅ **OBRISAN** - ima integracione zamene |
| `test_cross_template_experiment.py` | ~6 | 13 (integracioni) | ✅ **OBRISAN** - ima integracione zamene |
| `test_cross_template_scheduler.py` | 2 | 9 (integracioni) | ✅ **OBRISAN** - ima integracione zamene |

## ✅ Izvršene akcije

### 1. test_cross_template_experiment.py - Napravljeni integracioni testovi
- Kreiran `test_cross_template_experiment_integration.py` (13 testova)
- Testovi: start, pause, resume, conclude, propagate, retract, capacity, non-cross-template, drain
- Koristi `sm` fixture i prave SQLite baze

### 2. Obrisani mock fajlovi
- ✅ `test_cross_template_analysis.py` → ima 14 integracionih
- ✅ `test_cross_template_api.py` → ima 17 integracionih  
- ✅ `test_cross_template_assignment.py` → ima 8 integracionih
- ✅ `test_cross_template_experiment.py` → ima 13 integracionih
- ✅ `test_cross_template_scheduler.py` → ima 9 integracionih

## Rezultat

### Commit: `6778c15` - refactor: replace mock tests with integration tests (Step 5.6)

### Testovi
| Kategorija | Testovi | Status |
|------------|---------|--------|
| Cross-Template Analysis Integration | 14 | ✅ |
| Cross-Template Lifecycle Integration | 10 | ✅ |
| Cross-Template Assignment Integration | 8 | ✅ |
| Cross-Template API Integration | 17 | ✅ |
| Cross-Template Scheduler Integration | 9 | ✅ |
| Cross-Template Experiment Integration | 13 | ✅ |
| Guardrails (regresija) | 12 | ✅ |
| **UKUPNO** | **83** | ✅ **SVE PROLAZE** |

### Ruff
✅ **CLEAN** - 0 grešaka

### Mock testovi
**UKLONJENI SVI** - 0 mock testova preostalo u cross-template testovima

---

### Napomena
Originalni mock fajlovi su obrisani jer su zamenjeni sa integracionim testovima koji:
- Koriste pravu SQLite bazu (bez mockova)
- Testiraju pravu logiku sa pravim bazom
- Su pouzdaniji i brži u praksi
- Pokrivaju iste funkcionalnosti + dodatne edge case-ove