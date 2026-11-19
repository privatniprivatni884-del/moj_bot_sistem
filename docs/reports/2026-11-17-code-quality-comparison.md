# Code Quality Comparison Baseline

**Datum:** 2026-11-19 (ažurirano sa BotOps Phase 1&2 + Anomaly Detector)  
**Commit:** `7c0a850` (feat(botops): Phase 2 Task 3 - Anomaly Detector)  
**Branch:** `main` (up-to-date sa origin)

---

## Baseline Metrike (Referentne Vrednosti)

| Metrika | Trenutna Vrednost | Cilj (Next Iteration) | Delta |
|---------|-------------------|----------------------|-------|
| **Cyclomatic Complexity (avg)** | 4.07 (A) | ≤ 4.0 (A) | Maintain |
| **Max Cyclomatic Complexity** | 35 (E) | ≤ 20 (C) | -15 |
| **Maintainability Index** | All A | All A | Maintain |
| **Dead Code (Vulture 80%+)** | 16 issues | 0 issues | -16 |
| **Pylint Score** | 9.34/10 | ≥ 9.5/10 | +0.16 |
| **Ciklični Uvozi (R0401)** | 74 | 0 | -74 |
| **Duplicate Code (R0801)** | 207 | < 50 | -157 |
| **Import Outside Toplevel (C0415)** | 465 | < 100 | -365 |
| **Protected Access (W0212)** | 80 | < 20 | -60 |
| **Too Many Args (R0917)** | 64 | < 20 | -44 |

---

## Komparativni Pregled po Modulima (Top Hotspots) - Ažurirano sa Anomaly Detector

| Modul | CC Max | MI | Duplikati | Ciklični Uvozi | Pylint Issues | Prioritet |
|-------|--------|----|-----------|----------------|---------------|-----------|
| `power_agent_interpret.py` | **35 (E)** | A | 0 | 0 | 0 | **P1** |
| `botops/model_router.py` | **28 (D)** | A | 0 | 0 | 3 | **P1** |
| `selfimprove/apply.py` | **27 (D)** | A | 0 | 0 | 0 | **P1** |
| `crews/father/monitor.py` | **26 (D)** | A | 0 | 0 | 0 | **P1** |
| `selfimprove/crossbot_analytics.py` | **21 (D)** | A | 0 | 0 | 0 | **P1** |
| `botops/providers.py` | **15 (C)** | A | 0 | 0 | **25+** | **P1** |
| `botops/anomaly.py` | **8 (B)** | A | 0 | **1 (cli→model_router)** | **12+** | **P1** |
| `src.bot.child.main` | - | A | - | **DA (cluster)** | 0 | **P1** |
| `src.bot.child.handlers` | - | A | - | **DA** | 0 | **P1** |
| `src.handlers.calendar` | - | A | - | **DA** | 0 | **P1** |
| `src.handlers.booking` | - | A | - | **DA** | 0 | **P1** |
| `src.godfather.orchestrator` | - | A | - | **DA** | 0 | **P1** |
| `src.father.routes` | - | A | - | **DA** | 0 | **P1** |
| `src.commands.child_specs_*` | - | A | **MNOGO** | **DA** | 0 | **P2** |

---

## Trendovi za Praćenje (Next Iteration)

### Metrike koje MORAJU opasti:
- ✅ Cyclomatic Complexity avg (4.07 → ≤ 4.0)
- ✅ Max CC (35 → ≤ 20)
- ✅ Ciklični uvozi (74 → 0)
- ✅ Duplicate code (207 → < 50)
- ✅ Pylint Score (9.34 → ≥ 9.5)

### Metrike koje NE SMEJU opasti:
- ✅ Maintainability Index (All A)
- ✅ Pylint Score (9.34 → ≥ 9.5)
- ✅ Dead Code (16 → 0)

---

## BotOps-Specific Targets (Novo - Commit 7c0a850)

| Metrika | Trenutno | Cilj | Napomena |
|---------|----------|------|----------|
| `botops/model_router.py` CC | 28 (D) | ≤ 10 | Refactor `get_available_model` |
| `botops/providers.py` R0917 | 4 funkcije | 0 | Dataclass config pattern |
| `botops/providers.py` W0212 | 20+ pristupa `_private` | 0 | Public API na provider klasama |
| `botops/anomaly.py` C0415 | 12 lazy imports | 0 | Premesti na toplevel |
| `botops/anomaly.py` E1121 | 2 poziva sa previše argumenata | 0 | Ispravi pozive |
| `botops/anomaly.py` cyclic import | 1 (cli→model_router) | 0 | Raskid u cli.py |
| `botops/*` W0611 | 6 unused imports | 0 | Ukloni / prefix `_` |

---

## Reference

- Full Analysis: `reports/2026-11-17-code-quality-analysis.md` (ažurirano 2026-11-19)
- Test Analysis: `reports/2026-11-19-test-infrastructure-analysis.md`
- Previous Test Report: `reports/2026-09-10-test-report.md`