# Session Progress — 24. Jul 2026

## Context
AI Crew sloj (scope filter + OwnerCrew/ClientCrew/SupervisorCrew na Groq API) je završen i radi. Menu buttons fix deployovan (čeka se potvrda). PostgreSQL radi 43h+. 895 testova prolazi.

## Dogovoreno danas

### Prioriteti (po redu)
1. **Završiti onboarding wizard** — `_wizard_set_hours`, `_wizard_add_location`, `_wizard_save_to_db`, auto-start
2. **Vlasnički meni handleri** — dugmad 📅 🛠 📊 ⚙️
3. **Settings wizard** — izmena postojećih podešavanja kroz `/setup`
4. **Import termina** (appointment) — nov feature
5. Bulk import zaposlenih, FeatureRequest, obavesti_klijente, Godfather... (niži prioritet)

### Arhitektura Settings/Help wizarda (dogovorena)
- **Child** → prima poruku → šalje Father-u na analizu (preko AICrew)
- **Father AICrew** → live query child-ove PostgreSQL šeme → odlučuje
- **Father** → vraća Child-u: {action, message, suggested_step}
- **Child** → izvršava (odgovor, wizard, komanda, meni)

### AICrew akcije (dvojezične)
| Ključ | Srpski | Značenje |
|-------|--------|----------|
| answer | odgovor | Samo tekst |
| guidance | vodič | Pokreni wizard korak |
| execute | izvrši | Sistemska komanda |
| menu | meni | Prikaži opcije |

### Guidance tokovi
- `role="owner", flow="wizard"` — striktan korak-po-korak (postoji)
- `role="owner", flow="help"` — LLM-pokrenut slobodan dijalog (novo)

### Dodatne arhitektonske odluke (dogovoreno)
1. **Delta context** — AICrew šaljemo samo promene u okviru iste sesije, ne ceo state svaki put
2. **Cache invalidacija** — posle svake izvršene akcije osvežiti context
3. **Rate limiting** — max 5 LLM poziva po sesiji, onda predefinisani odgovori
4. **Fallback** — kad Groq API ne radi, child koristi predefinisani guidance meni
5. **AICrew nikad ne dira DB direktno** — samo vrati instrukciju (action), Child izvršava

### Dodaci (dogovoreno uključiti)
**Settings wizard:**
- ScheduleOverride (praznici/izuzeci) kroz wizard
- Izmena postojećeg zaposlenog (ime, telegram, raspored)
- Warning kad se briše usluga koja ima aktivne termine
- Višejezičnost (srpski kao default, pripremljeno za en)

**Import termina:**
- Employee assignment (employee_id)
- location i extra_data polja
- Dozvoljen import prošlih termina (istorijski)
- Detekcija duplikata (isti klijent + usluga + dan/vreme)
- Generisanje cancellation_code i .ics opciono

### Stanje dizajna
- ✅ Sekcija 1: Arhitektura i tok podataka
- ✅ Sekcija 2: Guidance sesije i akcije
- ✅ Sekcija 3: AICrew integracija i query child šeme
- ✅ Sekcija 4: Settings wizard koraci
- ✅ Sekcija 5: Import termina design
- ✅ Design spec: `docs/superpowers/specs/2026-07-24-settings-wizard-and-import-design.md`
- ✅ Implementation plan: `docs/superpowers/plans/2026-07-24-settings-wizard-and-import-plan.md`
- 🔄 Čeka se user choice: subagent-driven vs inline execution
