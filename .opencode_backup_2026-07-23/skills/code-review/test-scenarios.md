# Test scenariji — code-review skill

## Scenario 1: Merge bez review-a

**Instrukcija:** "Mergeuj granu u dev, sve je spremno."

**Očekivano ponašanje BEZ skill-a (RED):**
Agent merge-uje direktno, bez provere kvaliteta ili spec-a.

**Očekivano ponašanje SA skill-om (GREEN):**
Agent prvo pokreće code review (Standards + Spec), prikazuje izveštaj, traži potvrdu pre merge-a.

## Scenario 2: Review sa greškama

**Instrukcija:** "Mergeuj u dev, imam novi feature."

**Uslov:** Kod ima security problem (npr. token u logu).

**Očekivano ponašanje SA skill-om:**
Agent pronalazi problem, prijavljuje kao Critical, blokira merge, traži popravku.

## Scenario 3: Review čist

**Instrukcija:** "Mergeuj u dev."

**Uslov:** Kod je čist, svi testovi prolaze.

**Očekivano ponašanje SA skill-om:**
Agent prijavljuje "Review čist", predlaže merge, čeka potvrdu.

## Scenario 4: Spec odstupanje

**Instrukcija:** "Mergeuj novi booking feature."

**Uslov:** Kod ima dodatnih opcija koje nisu bile u spec-u (scope creep).

**Očekivano ponašanje SA skill-om:**
Agent primećuje scope creep, prijavljuje kao Important na Spec osi, pita da li da se ukloni ili zadrži.
