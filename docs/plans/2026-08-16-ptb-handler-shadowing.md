# Dizajn: PTB handler shadowing — tekst i callback handleri koji se nikad ne pozivaju

> **Status:** DRAFT — na potvrdi vlasnika pre implementacije.
> **Datum:** 2026-08-16
> **Tip:** Dizajn spec (šta i zašto). Implementacija se prati u `plan.md`.
> **Konteks:** Bug sa nedostajucim dugmetom "Pošalji predlog" u izmeni termina
> otkrio je širi strukturni problem u registraciji handlera child bota.
>
> **Odluka vlasnika (16.08.2026):** svaki od tri profila (vlasnik, radnik,
> klijent) koji upiše slobodan tekst **mora uvek da dobije odgovor** — ništa se
> ne sme tiho ignorisati. **Ključno:** odgovor mora da sadrži **sugestiju kako
> da reši problem** (npr. neispravan unos, nedovršen tok, akcija van definisanog
> opsega). (videti §4.3)
>
> **Odluka vlasnika (Faza 3, self-improving):** sistem u pozadini **ne menja**
> zahteve/podatke vlasnika, klijenata ili radnika — on ih **razume, ispravlja
> ono što nedostaje i predlaže poboljšanje dodatne usluge** kad primeti da
> nešto nije kako se očekuje. Godfather analizira → vlasnik potvrđuje → primena
> kroz template engine. (videti Fazu 3)
>
> **Odluka vlasnika (Faza 2b, pomoć u koracima):** sistem pokriva **sve
> scenarije** kroz poruke — uputstvo pre akcije, pomoć pri unosu, ispravka
> greške, sugestija sledeće akcije, i escalation na father. Korisnik koji je
> savladao može **isključiti pomoć** (toggle). (videti Fazu 2b)

---

## 1. Problem

PTB (python-telegram-bot 22.x) u `Application.process_update` izvršava **samo
jedan handler po grupi** — prvi čiji `check_update` vrati truthy — a zatim radi
`break` (`site-packages/telegram/ext/_application.py:1316`). Posledica: svaki
handler registrovan **iza** catch-all handlera u istoj grupi je mrtav kod — nikad
ne dobije update.

Ovo je identifikovano kroz tri stvarna buga:

1. **Razlog izmene ne stiže do edit handlera** (razrešeno pre ovog dokumenta):
   `edit_reason_text_handler` je bio u grupi 0 iza `handle_schedule_time_input`,
   pa tekst razloga nikad nije stigao do njega. Rešeno premestanjem u grupu -2 +
   `ApplicationHandlerStop`.
2. **Guidance i fallback nikad ne odgovaraju klijentu** (otkriveno, nije rešeno).
3. **Import termina callback ne radi** (otkriveno, nije rešeno).

## 2. Trenutno stanje (grupa 0, tekst handleri)

Redosled u `src/bot/child/main.py`:

| # | Handler | Filter | Problem |
|---|---------|--------|---------|
| 1 | `on_menu_text` | `filters.Text(menu_labels)` | OK — samo meni labele |
| 2 | `handle_schedule_time_input` | `TEXT & ~COMMAND` | **catch-all** — preuzima svaki tekst |
| 3 | `handle_guidance_text` | `TEXT & ~COMMAND` | **nikad se ne poziva** (iza catch-all) |
| 4 | `handle_fallback` | `TEXT & ~COMMAND` | **nikad se ne poziva** (iza catch-all) |
| 5 | `_dispatch_document` | `filters.Document.ALL` | OK — drugi tip |
| — | `edit_reason_text_handler` | `TEXT & ~COMMAND` | već premesten u grupu -2 ✅ |

### 2.1 Posledica (Problem 2)

Kad klijent upiše slobodan tekst (npr. "koliko košta šišanje?"), događa se:

1. `on_menu_text` — ne poklapa (nije meni labela) → preskoči
2. `handle_schedule_time_input` — poklapa, ulazi, ali **nije u svom modu**
   (`_await_schedule_input` nije postavljen) → `return False`, tiho
3. `break` — guidance i fallback **nikad ne stignu**

Rezultat: klijent dobije **nikakav odgovor** umesto AI guidance odgovora
(Groq) ili father fallback odgovora.

### 2.2 Posledica (Problem 3)

Callback handleri u grupi 0:

| # | Pattern | Handler | Problem |
|---|---------|---------|---------|
| A | `^import_` | `handle_import_callback` (bulk_import) | poklapa i `import_appointment_*` |
| B | `^import_appointment_` | `handle_import_appointment_callback` | **nikad se ne poziva** |

`handle_import_callback` ne prepoznaje `import_appointment_*` vrednosti →
klik na bilo koje dugme importa termina ne uradi ništa.

## 3. Koren uzroka

1. **Jedan handler po grupi:** PTB `break` nakon prvog poklapanja u grupi.
   To nije bug PTB-a, već namerni dizajn — grupe su mehanizam prioriteta.
2. **Svi catch-all tekst handleri u istoj grupi (0):** guidance, fallback i
   schedule_time_input su svi `TEXT & ~COMMAND`. Samo prvi ima šansu.
3. **Callback prefix preklapanje:** `^import_` je prefiks od `^import_appointment_`.
4. **Ne postoji centralna evidencija grupa/prioriteta** — lako se ponovi.

## 4. Rešenje

### 4.1 Princip

Catch-all "mod" handleri (oni koji se ponašaju samo kad je korisnik u nekom
toku) idu u **negativne grupe** (viši prioritet) i:
- ako jesu u svom toku → obrade poruku i podignu `ApplicationHandlerStop`
- ako nisu u svom toku → samo `return` (poruka nastavi na sledeću grupu)

Ovo je već uspostavljeni obrazac:
- wizard tekst: grupa -1 + `ApplicationHandlerStop` (`handle_wizard_text`)
- razlog izmene: grupa -2 + `ApplicationHandlerStop` (`edit_reason_text_handler`)

### 4.2 Problem 2 — tekst handleri

**Ključno:** guidance i fallback su OBA `TEXT & ~COMMAND` catch-all handleri.
Ne smeju biti u istoj grupi — samo bi prvi (guidance) radio, fallback bi ostao
mrtav. Zato idu u **odvojene grupe**, a guidance mora podići
`ApplicationHandlerStop` kad stvarno odgovori, da fallback ne bi odgovorio
**dva puta** na istu poruku.

Ciljni redosled grupa (od najvišeg ka najnižem prioritetu):

| Grupa | Handler | Preuzima poruku kad | Stop |
|-------|---------|---------------------|------|
| -3 | `handle_schedule_time_input` | `_await_schedule_input` postavljen | ✅ |
| -2 | `edit_reason_text_handler` | `edit_awaiting_reason` | ✅ (već) |
| -1 | `handle_wizard_text` | wizard state aktivan | ✅ (već) |
| 0 | `on_menu_text` | meni labela (specifičan filter) | — |
| 0 | `guidance_text_handler` | guidance odgovori (bool) | ✅ novi guard |
| 1 | `fallback_handler` | sve što niko nije preuzeo | ✅ |

Izmene (Problem 2):
1. **`handle_schedule_time_input`** premestiti iz grupe 0 u **grupu -3** i dodati
   `ApplicationHandlerStop` kad je u svom modu; inače `return` da poruka nastavi.
2. **`handle_guidance_text`** refaktorisati da vraća `bool` (`True` = dao odgovor,
   `False` = nije preuzeo) — grane koje vraćaju bool već postoje
   (`_handle_promo_value_message`, `handle_bot_answer`, `handle_wizard_input`,
   `_ai_guidance`), treba ih samo propagirati.
3. **`guidance_text_handler`** umotati u guard koji podiže `ApplicationHandlerStop`
   kad guidance vrati `True`.
4. **`fallback_handler`** premestiti u **grupu 1** — prima sve što ništa ranije
   nije preuzelo.

```python
async def _guidance_guard(update, context) -> None:
    if await handle_guidance_text(update, context):
        raise ApplicationHandlerStop

guidance_text_handler = MessageHandler(filters.TEXT & ~filters.COMMAND, _guidance_guard)
```

> Napomena: `handle_schedule_time_input` trenutno vraća `bool` (`True` kad
> obradi, `False` inače) i poziva ga test. Isti obrazac kao wizard: uslov →
> obradi → `raise ApplicationHandlerStop`; bez uslova → `return False`.

### 4.3 Problem 2b — tri profila: svako mora da dobije odgovor

**Princip (odluka vlasnika):** svako ko upiše slobodan tekst — vlasnik, radnik
ili klijent — **mora uvek da dobije odgovor**, u skladu sa svojom ulogom i
akcijom na botu. **Svaki odgovor mora da sadrži sugestiju kako da reši
problem** (npr. "unos nije prepoznat — probajte /help", "tok nije završen —
nastavite sa [korak]"). Ništa se ne sme tiho ignorisati.

Trenutno stanje po profilu:

| Profil | Danas (slobodan tekst) | Razlog |
|--------|------------------------|--------|
| Vlasnik | Ništa | `fallback.py:36` ignoriše owner-a; guidance AI samo dok je mod aktivan |
| Radnik | Ništa | shadowing; `_sender_role` ga šalje kao `client` |
| Klijent | Ništa | shadowing |

Ciljano ponašanje — **jedan tekst pipeline, uloga odlučuje odgovor:**

| Profil | Slobodan tekst → odgovor |
|--------|--------------------------|
| Vlasnik | Guidance AI (Groq, asistent za vlasnike). Ako guidance nije aktivan → **ne ignorisati** — proslediti father fallback-u sa `role="owner"` |
| Radnik | Father fallback sa `role="employee"` — AI zna da je zaposleni, odgovara o rasporedu/uslugama |
| Klijent | Father fallback sa `role="client"` — biznis kontekst (cene, usluge, radno vreme) |

Izmene:
1. **`src/handlers/fallback.py`** — ukloniti `if user.id == owner_id: return`
   (red 36): vlasnik više ne sme da dobije tišinu.
2. **`src/handlers/fallback.py` `_sender_role`** — dodati granu za radnika
   (upit na `Employee.telegram_id`, kao `resolve_role` u
   `src/services/guidance.py:57`) umesto svega `client`.
3. **`src/father/routes/fallback.py` `_ask_llm`** — prihvatiti `role` u payload-u
   i prilagoditi system prompt po ulozi:
   - `owner` → asistent za vlasnika (podešavanja, raspored, izveštaji)
   - `employee` → asistent za radnika (raspored, usluge)
   - `client` → biznis asistent (cene, usluge, radno vreme, zakazivanje)
4. **Sugestija u svakom odgovoru** — system prompt (fallback.py:148) dobija
   pravilo: **svaki odgovor, uključujući `unknown`/`out_of_domain`, mora da
   završi sugestijom sledeće akcije** (npr. "/help", "/setup", "zakazivanje
   preko menija", konkretan korak u nedovršenom toku). Trenutni prompt nema to
   pravilo — samo vraća "Nemam te informacije".

> **Zavisnost:** ova tačka menja ponašanje **father** servisa (system prompt).
> Predlaže se kao **faza 2** — nakon što shadowing fix (4.2) bude deployovan i
> potvrđen. Fallback shadowing fix (4.2) može da stoji samostalno i vlasnik već
> dobija father odgovor na slobodan tekst.

### 4.4 Problem 3 — callback preklapanje

Opcija A (preporučena, minimalna): promeniti pattern bulk_import handlera u
negativni lookahead:

```python
import_callback_handler = CallbackQueryHandler(
    handle_import_callback, pattern=r"^import_(?!appointment_)"
)
```

`^import_(?!appointment_)` poklapa `import_type_`, `import_template_csv`,
`import_help`, `import_confirm`, `import_cancel`, `import_menu` — ali NE i
`import_appointment_*`. Time `handle_import_appointment_callback` opet dobija
svoje callback-e bez promene redosleda registracije.

Opcija B (alternativa): pomeriti `handle_import_appointment_callback_handler`
da se registruje pre `import_callback_handler` (slično kao `calv_appt:` pre
`calv:`). Više zavisi od redosleda — podložno ponavljanju istog buga.

**Preporuka: Opcija A** (robusno bez obzira na redosled).

## 5. Regression testovi

### 5.1 Tekst shadowing (Problem 2)

U `tests/unit/test_bot_child_main.py`:

- `test_edit_reason_text_not_shadowed_by_catchall_text_handler` — već postoji ✅
- **Novi:** `test_schedule_time_input_in_negative_group` — `handle_schedule_time_input`
  je u grupi < 0 (ne u grupi 0 iza koje bi mrtvi kod).
- **Novi:** `test_guidance_and_fallback_in_separate_groups` — guidance u grupi 0,
  fallback u grupi 1, schedule_time_input u negativnoj grupi.
- **Novi:** integracioni (mocked PTB app): poruka kad `_await_schedule_input`
  nije postavljen → schedule_time_input `return`-uje bez stope, guidance/fallback
  se pozivaju; kad jeste postavljen → `ApplicationHandlerStop`.
- **Novi:** `test_guidance_raises_stop_when_handled` — `_guidance_guard` podiže
  `ApplicationHandlerStop` kad `handle_guidance_text` vrati `True`, a prolazi
  dalje kad vrati `False`.
- **Novo (faza 2):** `test_fallback_does_not_skip_owner` —
  `handle_fallback` više ne vraća rano za owner-a.
- **Novo (faza 2):** `test_sender_role_employee` — `_sender_role` vraća
  `employee` za radnika.
- **Novo (faza 2):** `test_fallback_prompt_suggests_next_action` — father
  system prompt zahteva sugestiju u svakom odgovoru (`unknown`/`out_of_domain`
  uključujući).

### 5.3 Postojeći testovi koje treba ažurirati (Faza 1)

Dodavanje `ApplicationHandlerStop` menja ponašanje postojećih testova koji
direktno zovu handler-e. **Ovo je obavezno — bez toga suite puca:**

- **`tests/unit/test_schedule_override.py`** — 6 testova (linije ~597, 705, 719,
  731, 739, 751) zovu `handle_schedule_time_input` i očekuju `result is True`.
  Kad handler podigne `ApplicationHandlerStop` umesto `return True`, testovi
  moraju da omotaju poziv u `with pytest.raises(ApplicationHandlerStop)` (isti
  obrazac kao `test_edit.py` za `edit_reason_text_handler`).
- **`tests/unit/test_guidance.py`** — `TestGuidanceTextHandler` i testovi na
  linijama ~247-252, 1136-1160 zovu `handle_guidance_text` direktno. Refaktor na
  `bool` povratnu vrednost ne sme da slomi asertacije (poruka se šalje u istim
  granama), ali pozive treba proveriti jedno po jedno.

### 5.4 Error handling (Faza 1, napomena)

Child bot **nema `add_error_handler`** — ako `_guidance_guard` (ili bilo koja
grana unutar `handle_guidance_text`) baci izuzetak, PTB ga prosleđuje na
`process_error` koji ne postoji, pa se greška tiho izgubi. Preporuka:
- `_guidance_guard` omotati u `try/except` i logovati izuzetak, bez padanja
  na sledeći handler (guidance ne sme da blokira fallback).
- Ovako se guidance ponaša kao "pokušaj pa nastavi" umesto da ruši ceo tok.

```python
async def _guidance_guard(update, context) -> None:
    try:
        handled = await handle_guidance_text(update, context)
    except Exception:
        logger.exception("guidance_text_handler failed")
        return  # pusti na fallback, ne ruši tok
    if handled:
        raise ApplicationHandlerStop
```

### 5.2 Callback preklapanje (Problem 3)

U `tests/unit/test_bot_child_main.py`:

- **Novi:** `test_import_pattern_does_not_match_appointment` —
  `re.match(r"^import_(?!appointment_)", "import_appointment_confirm")` je falsy,
  a `re.match(..., "import_confirm")` je truthy.
- **Novi:** `test_import_appointment_callback_registered` — pattern
  `^import_appointment_` i dalje postoji u grupi 0.

## 6. Rizici i mitigacije

| Rizik | Verovatnoća | Mitigacija |
|-------|-------------|------------|
| `handle_schedule_time_input` u grupi -3 preuzme poruku namenjenu `edit_reason` (-2) | Niska — tokovi imaju disjunktne flag-ove (`_await_schedule_input` vs `edit_awaiting_reason`) | Regression testovi sa oba toka |
| Negativni lookahead promeni ponašanje bulk_import callback-a | Niska — samo odbija `appointment_` prefiks koji bulk_import ionako ne zna | Test pokriva sve `import_*` vrednosti |
| Guidance sada počne da odgovara (bio mrtav) — nova vidljiva funkcionalnost | Srednja — moguće neočekivane AI poruke | Ovo je očekivano ponašanje; pratiće se kroz logove |
| Fallback sada šalje father-u poruke koje su ranije bile ignorisane | Srednja | Logovi father fallback-a već postoje |
| **Faza 2:** father system prompt po ulogama vraća lošiji odgovor od trenutnog | Niska — prompt po ulozi je detaljniji | A/B poređenje kroz logove; prompt verzija u configu |
| **Faza 2:** uklanjanje owner skip-a menja ponašanje za vlasnika | Srednja — vlasnik sada dobija odgovore koje ranije nije | Testira vlasnik na staging-u pre deploy-a |

## 7. Opseg

### Faza 1 (ovaj plan, minimalni bugfix)

- Ne menja se logika guidance-a, fallback-a, niti import-a — samo registracija
  (grupe + guard) i callback pattern.
- `handle_schedule_time_input` → grupa -3; `guidance_text_handler` → grupa 0 sa
  guard; `fallback_handler` → grupa 1.
- Ažurirati postojeće testove (§5.3) — `test_schedule_override.py` i
  `test_guidance.py`.
- Ne uvodi se centralni registar grupa (predlog za zaseban zadatak).

### Faza 2 (nakon potvrde vlasnika — zaseban plan)

- Tri-profila ponašanje: uklanja se owner skip u fallback-u, dodaje se
  `role="employee"`, father system prompt po ulozi.
- **Sugestija u svakom odgovoru:** system prompt zahteva da svaki odgovor
  (uključujući `unknown`/`out_of_domain`) završi sugestijom sledeće akcije
  (npr. "/help", "/setup", korak u nedovršenom toku).
- **O2 ✅:** guidance ne šalje "Nisam razumeo" (guidance.py:351 se uklanja) —
  kada guidance ne prepozna poruku, vraća `False` i poruka nastavlja na
  father fallback koji ima biznis kontekst.
- **O3 ✅:** dodaje se `add_error_handler` na child bot — centralni error
  handler koji loguje izuzetke (bez slanja korisniku).
- Menja ponašanje **father** servisa — zahteva poseban plan i testove na
  father strani.

### Faza 2b — Pomoć u koracima (na osnovu odluke vlasnika)

**Princip (odluka vlasnika):** sistem treba da pokrije **sve scenarije** kroz
poruke sa komandama i izmenama koje korisnik radi, tako da korisniku bude što
lakše da završi akciju:

1. **Uputstvo pre akcije** — svaka komanda ima opis + primer + sledeći korak
   (već postoji u `CommandSpec.help`, spec_data_child.py).
2. **Pomoć pri unosu** — ako korisnik ima problem sa ubacivanjem (pogrešan
   format, nedovršen tok), bot ga vodi konkretnim korakom (npr. "Unos nije
   prepoznat. Očekujem: HH:MM HH:MM").
3. **Ispravka greške** — ako korisnik napravi grešku, bot mu pomogne da je
   ispravi (pokazuje šta je pogrešno i kako da ispravi).
4. **Sugestija u svakom odgovoru** — svaka poruka završi sugestijom sledeće
   akcije (od Faze 2).
5. **Escalation** — ako pomoć ne reši problem → father self-improving (Faza 3).

**Toggle (ključno):** korisnik koji je savladao komandu može da **isključi**
pomoć ako ga nervira. Trenutno ne postoji takav toggle — potrebno ga je dodati:

- Nova komanda: `/pomoc` — uključuje/isključuje pomoć (2 nivoa: on/off).
- Čuva se **trajno u bazi per-korisnik** (odluka vlasnika, O5 ✅).
- Svi poruka-generatori (guidance, fallback, schedule, edit) čitaju nivo i
  prilagođavaju koliko pomoći šalju.
- Podrazumevano: **uključeno** (on).

**Otvoreno za vlasnika:** da li toggle ide u `user_data` (sesija) ili u bazu
(trajan)? I da li su nivoi `visoka/niska/off` ili samo `on/off`?

### Faza 3 — Self-improving (nakon potvrde vlasnika — zaseban plan)

**Filozofija (odluka vlasnika):** sistem u pozadini **ne menja** zahteve i
podatke vlasnika, klijenata ili radnika. Sistem se trudi da **razume** ono što
oni traže, da **ispravi ono što nedostaje** i da **predloži poboljšanje
dodatne usluge** kada primeti da nešto nije kako se očekuje.

**Pravila (P1-P4):**

| # | Pravilo |
|---|---------|
| P1 | Sistem **nikad ne menja** postojeće podatke vlasnika (usluge, cene, radno vreme, lokacije) |
| P2 | Sistem **samo dodaje** ono što nedostaje ili ispravlja očigledno pogrešno |
| P3 | Konflikt (predlog vs postojeći podatak) → **postojeći uvek pobeđuje**, predlog se odbacuje |
| P4 | `_upsert_services` (bot_publisher.py:105) **već radi merge** — dodaje samo usluge kojih nema, postojeće ostaje netaknuto ✅ |

**Ciljano ponašanje:** klijent/vlasnik/radnik pita nešto što bot ne zna, a
podatak ima smisla dodati (usluga, radno vreme, lokacija, odgovor) → sistem
predloži rešenje, kroz dvostepenu potvrdu, i primeni kroz template propagation.

**Tok:**

```
Klijent: "Koliko košta bojenje?"
  │
  ▼
child ── POST /api/fallback ──► father
  │                                │
  │ AI odgovor klijentu (odmah)    ├─ Detektuje prazninu (nema usluge "bojenje")
  │                                │   → AiDecision: status=pending, escalated_to=godfather
  │                                ▼
  │                        godfather ──► ANALIZA (AI verifikuje prazninu)
  │                                        │  duplikat / format / usklađenost sa template-om
  │                                        │  → preporuka "preporučeno" / "rizik"
  │                                        ▼
  │                              godfather šalje VLASNIKU predlog + analizu
  │                              [✅ Potvrdi] [✏️ Izmeni] [❌ Odbaci]
  │                                        │ vlasnik potvrdi
  │                                        ▼
  │                              father → godfather template engine
  │                              (ažurira template → publish na child)
  │                              (_upsert_services merge — postojeće netaknuto)
  │
  ▼
Klijent dobija odgovor (već poslat) + ubuduće bot zna odgovor
```

**Dva nivoa potvrde:**
1. **Godfather analiza** — AI proveri da li je praznina stvarna (duplikat,
   format, usklađenost sa template-om), daje preporuku "preporučeno"/"rizik".
2. **Vlasnikova potvrda** — vlasnik vidi predlog + analizu, pa
   potvrdi/izmeni/odbaci. Vlasnik je jedina zaštita od lošeg AI predloga.

**Ograničenja (odluke vlasnika iz brainstorm sesije):**
- **Samo podaci/config** — nikad kod, nikad handleri, nikad flow-ovi.
- Predlog vlasniku **odmah, u tom trenutku** (ne u dnevnom izveštaju).
- Vlasnikova potvrda je jedina zaštita — AI nema samostalno pravo primene.
- Podaci idu kroz **godfather template engine** (ne direktan upis u child šemu).
- Predlozi se loguju (istorija), primenjeno ide u prave child tabele.
- Svaki odgovor klijentu sadrži sugestiju (od Faze 2).

**Sugestije (S1-S5):**

| # | Sugestija | Zašto |
|---|-----------|-------|
| S1 | Merge, ne replace — već zadovoljeno `_upsert_services` (P4) | Štiti ručne izmene vlasnika |
| S2 | **Pending dedup** — isti predlog šalje se vlasniku jednom; ostali se agregiraju ("+7 klijenata pitalo isto") | Anti-spam vlasniku |
| S3 | **Graceful fallback** — godfather pad (circuit breaker) ne blokira odgovor klijentu; klijent uvek dobije odgovor, samo se predlog preskoči | Robustnost |
| S4 | **Dva nivoa rizika** — KB odgovor (nizak rizik, laka potvrda) vs usluga/cena/radno vreme (viši rizik, izričita potvrda) | Zaštita poslovanja |
| S5 | **Izmenjen predlog → laka re-validacija** (format + duplikat, bez dubinske analize) | Konzistentnost |

**Nadovezuje se na postojeće:**
- father `/api/fallback` (već prima pitanja i odgovara)
- `AiDecision` eskalacioni lanac (father → godfather, status pending,
  `escalated_to=godfather`) — `src/crews/father/db.py:141`
- vlasnikov approve/reject preko `/api/ai/decision/{id}/override` —
  `src/godfather/routes/ai.py`
- godfather template engine (`templates/*.toml`) + `publish_profile`
- `KnowledgeBase` keširanje odgovora (father fallback)

## 8. Otvorena pitanja

| # | Pitanje | Vlasnik odlučuje |
|---|---------|------------------|
| O1 | Da li vlasnik van guidance moda treba da dobije AI odgovor na slobodan tekst? | ✅ **Rešeno:** uvek da — Faza 2 uklanja owner skip |
| O2 | Da li "Nisam razumeo" iz guidance-a (guidance.py:351) ide klijentu čak i kad bi fallback imao bolji odgovor? | ✅ **Rešeno:** ne — guidance ne šalje "Nisam razumeo", poruka ide na fallback (Faza 2) |
| O3 | Da se uvodi `add_error_handler` (trenutno ga nema)? | ✅ **Rešeno:** da — centralni error handler koji loguje bez slanja korisniku (Faza 2) |
| O4 | Faza 3: koje vrste praznina u startu — samo sadržaj (usluge, radno vreme, lokacije, odgovori)? | ✅ **Rešeno:** samo sadržaj (Faza 3) |
| O5 | Faza 2b: toggle pomoći — `user_data` (sesija) ili baza (trajan)? Nivoi `visoka/niska/off` ili `on/off`? | ✅ **Rešeno:** baza (trajno) + 2 nivoa on/off (Faza 2b) |
