# Plan: Zameniti preostale mock testove sa integracionim testovima

## Trenutno stanje

| Fajl | Mock testova | Integracioni testovi | Akcija |
|------|--------------|---------------------|--------|
| `test_cross_template_analysis.py` | ~6 | 14 (integracioni) | **Obriši mock fajl** - ima integracione zamene |
| `test_cross_template_api.py` | 2 | 17 (integracioni) | **Obriši mock fajl** - ima integracione zamene |
| `test_cross_template_assignment.py` | ~8 | 8 (integracioni) | **Obriši mock fajl** - ima integracione zamene |
| `test_cross_template_experiment.py` | ~6 | 0 (nema integracione) | **Napravi integracione testove** |
| `test_cross_template_scheduler.py` | 2 | 9 (integracioni) | **Obriši mock fajl** - ima integracione zamene |

## Plan akcija

### 1. test_cross_template_experiment.py - Napravi integracione testove
- Kreiraj `test_cross_template_experiment_integration.py`
- Testovi: create, start, pause, conclude, get, list experiments
- Koristi `sm` fixture i prave SQLite baze

### 2. Obriši mock fajlove
- `test_cross_template_analysis.py` → ima 14 integracionih
- `test_cross_template_api.py` → ima 17 integracionih  
- `test_cross_template_assignment.py` → ima 8 integracionih
- `test_cross_template_scheduler.py` → ima 9 integracionih

### 3. Ažuriraj `test_cross_template_experiment.py` da koristi integracione testove

## Commit strategija
- Svaki fajl = jedan commit
- Prvo dodaj integracione testove, pa obriši mock
- RuFF clean na svakom koraku