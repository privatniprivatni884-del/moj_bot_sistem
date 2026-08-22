# Dizajn: skill `design-gap-review`

**Datum:** 2026-08-22
**Status:** Odobreno (vlasnik)
**Povezano:** selfimproving dizajn (2026-08-16), brainstorming tok, backlog

## 1. Glavni cilj (po zahtevu vlasnika)

Skill nije samo kontrola kvaliteta — njegov **glavni cilj je samorazvoj**: svaki nalaz
(otkriveno/propušteno) je **okidač za unapređenje**. Nakon svake provere skill pita:
šta nas ovaj nalaz uči, da li ukazuje na sistemski propust procesa, i šta treba pokrenuti:

1. **Amandman spec-a** — neposredna korekcija propuštenog (osnovni tok).
2. **Nova stavka u backlog-u** — nalaz koji vredi više od trenutnog dizajna (ideja,
   buduća funkcionalnost, F-broj).
3. **Novo procesno pravilo** — ponavljajući obrazac propusta postaje pravilo u AGENTS.md
   da se ne ponovi.
4. **Unapređenje samih skillova/procesa** — ako je propust nastao jer je checklist skilla
   bio nepotpun, nalaz se dodaje u dimenzije provere (skill uči iz prakse).

Na taj način svaka provera hrani krug: dizajn → provera → korekcija → bolji dizajn i
bolji proces.

## 2. Namena i okidač

- **Automatski:** obavezan korak u brainstorming toku — nakon pisanja dizajna/spec-a,
  PRE korisnikove potvrde. Uvodi se pravilom u globalnom `AGENTS.md` (korisnička pravila
  imaju prednost nad skillovima; superpowers paket se ne menja jer update briše izmene).
- **Ručno:** poziva se nad bilo kojim spec-om ("proveri dizajn X protiv koda").

## 3. Ulaz i metoda

Ulaz: putanja do spec fajla + repo. Metoda: direktno `grep`/`glob`/`read` pretraživanje —
bez subagenata (tokom prakse su se pokazali nepouzdanim). Skill poredi tvrđenja iz
spec-a sa stvarnim stanjem u kodu.

## 4. Dimenzije provere

| # | Šta traži |
|---|---|
| 1 | Svi potrošači interfejsa koje dizajn menja (komande, stranice, API, formatteri) |
| 2 | Slični kod-putevi van dizajna koji zaslužuju istu izmenu |
| 3 | Protivrečnosti koda i dizajnerskih pravila (whitelistovi, defaulti, fallbackovi) |
| 4 | DB/migracione i config/secrets implikacije |
| 5 | Cross-check sa backlog-om i starijim specovima (da ne duplira stavke) |
| 6 | Testovi: pokriva li dizajn testom svaku izmenu; postojeći testovi koji pucaju zbog promena interfejsa (import/patch targeti, fixture-i); nedostajući edge-case testovi; TDD redosled u planu |

Checklist dimenzija nije statičan — nalazi iz tačke "samorazvoj" (sekcija 1, stavka 4)
dopisuju nove dimenzije tokom vremena.

## 5. Format nalaza

Svaki nalaz ima tri dela + ozbiljnost:

- **Šta je propušteno** — konkretan nalaz s lokacijom u kodu
- **Zašto je bitno** — objašnjenje uticaja na sistem (podučava)
- **Preporuka korekcije** — šta tačno dopisati/promeniti u dizajnu ili kodu
- **Ozbiljnost:** 🔴 blokira / 🟡 važno / ⚪ sitnica

Plus za svaki nalaz okidač samorazvoja: da li ide u amandman / backlog / pravilo /
unapređenje skilla (može više odjednom).

## 6. Tok rada

1. Učita spec → izvuče tvrđenja (izmene, pravila, test sekcija)
2. Svako tvrđenje proveri protiv koda po dimenzijama 1–6 → nalazi
3. Prikaže nalaze grupisano po ozbiljnosti → pita korisnika (upiši sve/deo/preskoči)
4. Odobrene upiše kao amandman u spec → commit
5. Okidače samorazvoja upiše na odredišta: backlog (F-stavka), AGENTS.md (pravilo),
   sopstveni SKILL.md (nova dimenzija) — uz potvrdu korisnika

## 7. Provera samog skilla

- Dry-run nad Delatnost specom (2026-08-22): očekivano bez novih nalaza (već amandiran).
- Dry-run nad starijim specom (npr. F6-7): očekivan bar jedan stvaran nalaz (npr. veza
  sa F6-9 izvozom izveštaja).

## 8. Van opsega

- Ne menja superpowers paket ni njegove skillove.
- Ne menja opencode konfiguraciju sem pravila u globalnom AGENTS.md.
