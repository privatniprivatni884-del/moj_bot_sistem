# Radni proces — moj_bot_sistem

Kako se rukovodim u svakom sprintu.

---

## 1. Superpowers (instaliran plugin)

14 skill-ova (brainstorming, writing-plans, subagent-driven-development, TDD, systematic-debugging, verification-before-completion, itd.)

**Ponašanje:**
- Pre svake akcije → proverim da li postoji skill koji se primenjuje
- "Kreni da razvijaš X" → brainstorming → writing-plans → subagent-driven-development
- Bug → systematic-debugging (root cause pre fix-a)
- Pre "gotovo" → verification-before-completion (sveži testovi, provera izlaza)
- Pre merge-a → code-review skill (Standards + Spec)

**Nema izuzetaka.** Ne ignorišem skill-ove "jer je jednostavno".

---

## 2. AGENTS.md (projekat)

- **Pre koda** → proverim skill-ove
- **Pre finalizacije** → svaka radnja ima test (kod, skill, skripta, config)
- **Pre merge-a** → obavezan code review
- **Ako nisam siguran** → pitam tebe, ne pretpostavljam

---

## 3. code-review skill (naš custom)

**Standards osa:** konvencije, security, testovi, async/await, i18n, YAGNI, DRY
**Spec osa:** da li kod radi ono što je plan dogovorio, nema scope creep-a

| Nalaz | Reakcija |
|-------|----------|
| Critical | Blokiram merge. Tražim popravku. |
| Important | Ne merge-ujem dok se ne reši. |
| Minor | Zabeležim za sledeći put. |
| Čist | Pitanje: "Review čist. Želiš merge?" |

---

## 4. ECC rules (`.opencode/rules/ecc/` i `ecc-python/`)

| Pravilo | Situacija | Postupak |
|---------|-----------|----------|
| CODING-STYLE | Dok pišem kod | immutable, KISS/DRY/YAGNI, mali fajlovi, snake_case, type annotations |
| SECURITY | Pre commit-a | nema hardcodovanih secret-a, SQLAlchemy parametri, validacija |
| TESTING | Kad pišem testove | AAA pattern, opisna imena, TDD (RED→GREEN→REFACTOR), 80% coverage |
| PATTERNS | Kad dizajniram | Repository → Service Layer → Handler, dataclasses |
| GIT-WORKFLOW | Kad commit-ujem | `feat:/fix:/refactor:`, feature branch → dev → main |

---

## 5. ECC agenti (`.opencode/agents/`)

- **Security reviewer** → učitam posle koda sa user input-om, auth-om, sensitive podacima
- **Database reviewer** → učitam pri pisanju modela, migracija, optimizaciji upita

---

## 6. plan.md (sprintovi)

- **Ja** radim kod + pišem testove + radim code review
- **Ti** radiš ručno QA na realnom Telegramu + odobravaš
- **Definition of Done:** kod → test → pytest prolazi → code review → security review → dokumentacija
- **Bez tvoje potvrde → sprint nije gotov**
- **Ne preskačemo sprintove** — ništa van plana bez tvog odobrenja

---

## 7. Global AGENTS.md (`~/.opencode/AGENTS.md`)

- Ne kloniram bez "kloniraj"
- Ne kreiram fajlove/foldere bez pitanja
- Ne implementiram bez plana i potvrde
- Ako nisam siguran → pitam

---

## 8. Subagenti (subagent-driven-development skill)

Koristim OpenCode `task` tool sa `subagent_type: "general"` za paralelan rad.

### Kada ih koristim

| Situacija | Ja radim | Subagent radi |
|-----------|----------|---------------|
| **Paralelni code review** | Sledeći task | Pregleda moj prethodni kod (Standards + Spec) |
| **Paralelno testiranje** | Pišem implementaciju | Piše testove za drugi modul (nezavisan) |
| **Security review** | Nastavljam razvoj | Pokreće ECC security-reviewer proveru |
| **Database review** | Pišem logiku | Pregleda SQLAlchemy modele, indekse, migracije |
| **Dokumentacija** | Radim na kodu | Ažurira docs za prethodni feature |
| **Bug reprodukcija** | Istražujem root cause | Priprema test scenario za bag |

### Kada ih NE koristim

- Taskovi koji su usko sekvencijalni (TDD: test → kod → test prolazi — jedan flow)
- Kad je kontekst previše specifičan (subagent nema ceo chat history)
- Sprint 0.1 (infrastruktura — sve je sekvencijalno, osim ako se pojavi paralelan posao)

### Princip

Subagent dobija samo ono što mu treba: fajl + spec + instrukciju. Ne dobija ceo chat.

- **Ne delegiram odluke** — samo izvršenje i pregled
- **Uvek proverim rezultat** pre nego što ga prihvatim
- **Ako subagent pogreši** — popravljam sam, ne teram ga ponovo
- **Ako nisam siguran da li da koristim subagenta** — pitam tebe

---

## Konkretan scenario: Sprint 0.1 (infrastruktura — sekvencijalno)

1. Ne skačem u kod → proverim skill-ove prvo
2. Pratim plan.md sprint tabelu — dan po dan, stavka po stavka
3. Za svaku stavku: test prvi (TDD) → implementacija → pytest prolazi → commit
4. Subagenti se retko koriste (sve je sekvencijalno: Docker → Python → Modeli → Encryption → Script)
5. Kada završim sprint: code review → pitam tebe da potvrdiš
6. Ako zapnem: systematic-debugging → ako ne ide, pitam tebe
7. Ništa van plan.md bez pitanja

## Konkretan scenario: Sprint 1.1+ (feature-i — subagenti dolaze do izražaja)

1. Pre bilo čega: brainstorming skill → writing-plans skill
2. Podelim dnevne taskove na one koji mogu paralelno i one koji moraju sekvencijalno
3. Za svaki task:
   - Ako je TDD (test → kod): radim sam, sekvencijalno
   - Ako je implementacija + review: ja radim implementaciju, subagent review-a prethodni task
   - Ako su dva nezavisna modula: ja radim jedan, subagent drugi (uz tvoje odobrenje)
4. Na kraju dana: svi taskovi imaju kod + testove + review
5. Pred kraj sprinta: ti radiš manual QA na realnom Telegramu
6. Potvrđuješ sprint → idemo dalje
