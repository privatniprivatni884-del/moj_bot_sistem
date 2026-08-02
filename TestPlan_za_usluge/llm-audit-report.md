# LLM Audit Report — Analiza potrošnje Groq tokena

> **Datum:** 2026-07-30
> **Cilj:** Pronaći sve nepotrebne LLM pozive i zameniti ih SQL/rule-based logikom.
> **Princip:** Prikupi podatke SQL-om, obradi rule-based, LLM samo gde je neophodan.

---

## 1. `_crew_loop` (src/bot/father.py:96-131)

| Aspekt | Vrednost |
|--------|----------|
| Interval | svakih **60 sekundi** |
| LLM poziva po ciklusu | do 20 (10 OwnerCrew + 10 ClientCrew) |
| Maks/dan | **28,800** poziva |
| Šta radi | Poziva `OwnerCrew.run()` i `ClientCrew.run()` za svaki bot |

**Problem:** Ova petlja je **identična** `ai_monitor_loop` (vidi #2). Oba rade istu analizu na istim podacima, istovremeno, istim intervalom. Dupliranje.

**Rešenje:** ISKLJUČITI — `ai_monitor_loop` preuzima ulogu (ili obrnuto).

---

## 2. `ai_monitor_loop` (src/crews/father/monitor.py:21-61)

| Aspekt | Vrednost |
|--------|----------|
| Interval | svakih **60 sekundi** |
| LLM poziva po ciklusu | do 20 (10 owner + 10 client) |
| Maks/dan | **28,800** poziva |
| Šta radi | Poziva `analyze_owner()` i `analyze_clients()` (sinhroni Groq preko `FakeLLM`) |

**Problem:** Duplira `_crew_loop`. Obe rade istu stvar — analizu vlasnika i klijenata.

**Rešenje:** ISKLJUČITI (ili spojiti u jednu).

---

## 3. `OwnerCrew.run()` — src/father/owner_crew.py

**Prompt:** "Does the owner have services configured? Is the template complete? Any gaps?"

**Problem:** Ovo su **SQL provere**. `SELECT COUNT(*) FROM services WHERE owner_id = X` daje isti odgovor bez LLM-a. Trošak: 1 LLM poziv × 10 puta × 60s = **14,400 poziva/dan**.

**Rešenje:** Zameniti sa:
```python
has_services = await session.scalar(select(func.count(Service.id)).where(Service.owner_id == owner_id))
if has_services == 0:
    insights.append(OwnerInsight("alert", "Nemate definisane usluge", "owner", "critical"))
```

Pokrenuti **1× dnevno**, ne svakih 60s.

---

## 4. `ClientCrew.run()` — src/father/client_crew.py

**Prompt:** "Analyze the client's message and respond appropriately."

**Problem:** Ovo je zamenjeno našim novim **fallback handlerom** (Task 2). ClientCrew je stari, neefikasan način. Pored toga, generiše poruke koje nikome ne stižu (nema integracije sa Telegram botom).

**Rešenje:** ISKLJUČITI. Fallback handler radi bolje, sa KB kešom i circuit breaker-om.

---

## 5. `scope_filter.py` — src/father/scope_filter.py

**Problem:** Već ima **68 regex patterna** koji hvataju 95% non-business poruka. Ostatak ide na LLM kao fallback. LLM poziv za "da li je ovo biznis pitanje" je preskup — jedan poziv košta isto kao kompletan odgovor.

**Rešenje:** Proširiti regex listu na ~100 patterna, **ukloniti LLM fallback**. Regex je linearan i instantan.

---

## 6. `_supervisor_loop` + `SupervisorCrew` — src/father/supervisor_crew.py

**Prompt:** "Generate 2-3 recommendations for improving AI features."

**Problem:** Nema pristupa metrici, error rate-u, ni stvarnim podacima. Generiše vage preporuke bez konteksta. 1 LLM poziv/dan, ali potpuno beskoristan.

**Rešenje:** Zameniti SQL upitom koji agregira stvarne metrike:
- Broj botova bez usluga
- Broj neodgovorenih pitanja
- Broj feature requesta

Bez LLM-a.

---

## 7. `guidance.py:_ai_guidance()` — src/handlers/guidance.py:212-250

**Problem:** Direktan `AsyncGroq().chat.completions.create()` poziv — **ne koristi** shared `chat_completion` wrapper, nema monitoring, nema circuit breaker. Rate-limited na 5 po useru, ali i dalje nepotreban.

**Rešenje:** ISKLJUČITI direktan LLM poziv. `/help` i `/pomoc` komande već pružaju strukturiranu pomoć.

---

## 8. `src/crews/father/owner_crew.py` (sinhroni)

**Prompt:** Takes `service_count` (int) and `employee_count` (int), asks LLM "what action?" Output: `ask_owner`, `alert`, `escalate`, `nothing`.

**Problem:** Input su **dva broja**, output je jedan od 4 stringa. Ovo je čista IF/ELSE logika:
```python
if service_count == 0: action = "alert"
elif service_count < 3: action = "ask_owner"
else: action = "nothing"
```

LLM za ovo je apsurdan.

**Rešenje:** Zameniti sa simple funkcijom, bez LLM-a.

---

## 9. `src/crews/father/client_crew.py` (sinhroni)

**Prompt:** Takes `cancellations` (int) and `no_shows` (int), asks LLM for action.

**Problem:** Isto kao #8 — čista IF/ELSE logika:
```python
if no_shows > 2: action = "alert_client"
elif cancellations > 1: action = "suggest_reminder"
else: action = "nothing"
```

**Rešenje:** Zameniti sa threshold funkcijom, bez LLM-a.

---

## 10. `src/crews/godfather/analyst.py`

**Prompt:** Takes escalation text, asks LLM for "additional considerations."

**Problem:** Cirkularno — escalation je već generisan od strane drugog LLM-a. Ovaj korak samo prepakuje postojeći tekst. Nema novu vrednost.

**Rešenje:** ISKLJUČITI.

---

## 11. `src/crews/godfather/grand_grandfather.py`

**Prompt:** "Check if any decisions sound corporate, aggressive, or manipulative."

**Problem:** Može se zameniti keyword matching-om. Reči kao "terminate", "ban", "force", "penalty" → flag.

**Rešenje:** Zameniti keyword filterom, bez LLM-a.

---

## 12. `src/crews/godfather/strategist_crew.py`

**Prompt:** "Analyze escalation: approved/rejected/need_human + detailed analysis."

**Problem:** Binarna odluka (approved/rejected) može biti rule-based (risk_level=critical → need_human, tip=auto → approved). Narrative deo (analysis, solution, alternatives) je jedini gde LLM ima smisla, ali input je previše siromašan.

**Rešenje:** Delimično — binarnu odluku staviti na rule-based, narrative deo ostaviti LLM-u ali samo za stvarno ozbiljne slučajeve (risk_level=critical).

---

## Sažetak

| # | Komponenta | LLM poziva/dan | Akcija |
|---|-----------|---------------|--------|
| 1 | `_crew_loop` | 28,800 | 🔴 ISKLJUČITI |
| 2 | `ai_monitor_loop` | 28,800 | 🔴 ISKLJUČITI (ili spojiti) |
| 3 | `OwnerCrew` (async) | 14,400 | 🟡 Zameniti SQL-om, 1× dnevno |
| 4 | `ClientCrew` (async) | 14,400 | 🔴 ISKLJUČITI (zamenjen fallbackom) |
| 5 | `scope_filter` LLM | ~1,000 | 🟡 Proširiti regex, ukloniti LLM |
| 6 | `SupervisorCrew` | 1 | 🟡 Zameniti SQL metričkim izveštajem |
| 7 | `guidance.py` LLM | varijabilno | 🔴 ISKLJUČITI |
| 8 | `crews/father/owner_crew` | 14,400 | 🟡 Zameniti IF/ELSE logikom |
| 9 | `crews/father/client_crew` | 14,400 | 🟡 Zameniti threshold logikom |
| 10 | `godfather/analyst.py` | varijabilno | 🔴 ISKLJUČITI |
| 11 | `godfather/grand_grandfather.py` | ~1 (nedeljno) | 🟡 Zameniti keyword filterom |
| 12 | `godfather/strategist_crew.py` | varijabilno | 🟡 Delimično rule-based |

> **Potencijalna ušteda: ~100,000 LLM poziva/dan → ~0**
> Samo fallback endpoint ostaje sa LLM-om, uz KB keš i circuit breaker.
