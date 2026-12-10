# Step 5: Dashboard Cross-Template Tab E2E Tests (SI-5 v2-5)

## Plan Overview
Implementirati Dashboard UI tab "Cross-Template" sa E2E testovima.
Povezati na postojeće API endpointove iz Step 4.

---

## Tasks

### 5.1 Dashboard Backend - SSE Events za Cross-Template
- [ ] Proveri `services.py` - SSE event stream za eksperimente
- [ ] Dodaj `cross_template_bridge_update` event tip
- [ ] Test: SSE šalje bridge status promenu

### 5.2 Dashboard Template - Cross-Template Tab (HTML)
- [ ] Dodaj tab u `outcomes_dashboard.html` 
- [ ] Tab sa bridge tabelom: source/target template, status, canary%, kapacitet, guardrails
- [ ] Akcije: Promote, Retract, Guardrails Check, Capacity
- [ ] Real-time ažuriranje preko SSE

### 5.3 Dashboard Routes - Cross-Template Partial
- [ ] `outcomes_dashboard/cross_template_partial.html` 
- [ ] JavaScript za SSE konekciju i DOM ažuriranje
- [ ] AJAX pozivi za akcije (promote, retract, check guardrails)

### 5.4 E2E Integration Testovi
- [ ] Test: Dashboard učitava cross-template tab
- [ ] Test: Bridge tabela se popunjava sa podacima
- [ ] Test: Promote dugme šalje POST i ažurira UI
- [ ] Test: Retract dugme šalje POST i ažurira UI
- [ ] Test: Guardrails check dugme radi
- [ ] Test: SSE event ažurira bridge status u real-time

### 5.5 Integracija sa postojećim API-jem
- [ ] Koristi endpointove iz Step 4: `/bridges`, `/promote`, `/retract`, `/capacity`, `/guardrails/check`, `/capabilities`
- [ ] WebSocket/SSE fallback za real-time

---

## Commit Strategy
- Koristi feature branch: `feat/si5-v2-5-dashboard-cross-template`
- Svaki task = commit sa porukom tipa `feat: dashboard cross-template [task]`
- Na kraju merge u `main` sa `--no-ff`

---

## Deliverables
1. `src/godfather/templates/outcomes_dashboard.html` - dodaj tab
2. `src/godfather/templates/outcomes_dashboard/cross_template_partial.html` - HTML partial
3. `src/godfather/templates/outcomes_dashboard/cross_template.js` - JS za SSE/AJAX
4. `src/godfather/routes/outcomes_dashboard/cross_template.py` - route handler
5. `tests/unit/test_dashboard_cross_template.py` - E2E testovi
6. `docs/tdd/step5_dashboard_cross_template.md` - ovaj plan (ažuriran)

---

## Status Tracking
| Task | Status | Commit |
|------|--------|--------|
| 5.1 SSE Events | ✅ Done | `5efd5ec` |
| 5.2 HTML Template | ✅ Done | `4c27b86` |
| 5.3 JS/Partial | ⚠️ Partial (inline, not extracted) | `4c27b86` |
| 5.4 E2E Tests | ⚠️ Partial (2/10 passing) | `cb7c65e` |
| 5.5 Integracija sa API-jem | ⏳ Pending | |

## Known Issues (pre-merge)
- ❌ `cross_template.js` not extracted (inline in template)
- ❌ `cross_template.css` not extracted (inline in template)
- ⚠️ E2E tests: 2/10 passing — needs investigation
- ⚠️ `similarity_score: None` (placeholder removed)
- ⚠️ 5.5 API integration not verified