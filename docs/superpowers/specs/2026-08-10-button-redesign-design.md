# Redizajn dugmića — konzistentan UI jezik u Telegram chatu

**Datum:** 2026-08-10
**Status:** DIZAJN (nije implementirano)

**Povezani dokument:** [2026-08-09-owner-child-bot-dizajn.md](../plans/2026-08-09-owner-child-bot-dizajn.md) — vlasnički deo child bota (meni, autorizacija, registar, /pomoc). Ovaj spec je vizuelni/UX nastavak: konzistentan izgled dugmića, interaktivne komande i radnički pogled za vlasnika.

## Goal

Jedinstven, konzistentan i intuitivan izgled svih dugmića u Telegram chatu: ujednačen emoji prefiks po kategoriji, kratke jasne etikete (sr + en), logičan raspored (primarna vs sekundarna akcija), izlazno dugme na svakom podmeniju, i pretvaranje komandi u interaktivna dugmad (hibrid: forma za 1 argument, wizard za 2+) — radi lakše manipulacije i prepoznatljivosti.

## Opseg

- **Child bot** — vlasnički, zaposleni i klijentski meniji (svi `InlineKeyboard`/`ReplyKeyboard`).
- **Komande → dugmići** (hibrid) — vlasničke komande sa argumentima postaju interaktivna dugmad.
- **Vlasnik kao jedini radnik** — opcioni radnički pogled u vlasničkom meniju.
- **Nije u opsegu:** Godfather bot (zaseban tok, kasnije), Telegram Mini App (web sa pravim bojama — van opsega), promena boja/linija dugmića (Telegram ih ne podržava).

## Ograničenje platforme (važno)

Telegram dugmići u chatu **ne mogu promeniti boje, border-e ni fontove** — izgled diktira Telegram (tema korisnika). Zato se "redizajn" primenjuje kroz ono što Telegram podržava:

1. **Emoji prefiks** na svim dugmićima
2. **Kratke, jasne etikete** (sr + en)
3. **Raspored/grupisanje** (redovi, primarna/sekundarna)
4. **Izlazno dugme** na svakom podmeniju

Navy blue + tanka svetla linija (dogovoreno u brainstorm-u) postaje **vizuelni identitet** — koristi se kao referenca u dokumentaciji/brandingu i u budućem Telegram Mini App-u, ali se ne može iscrtati na dugme u chatu.

## ReplyKeyboard vs InlineKeyboard (izlazno pravilo)

Postoje dve vrste dugmića u Telegramu, i izlazno pravilo se razlikuje:

| Tip | Šta je | Izlaz |
|-----|--------|-------|
| **ReplyKeyboard** | Trajna tastatura (glavni meni) — ostaje na ekranu dok korisnik ne pošalje komandu koja je uklanja | **Nema "Zatvori" dugme** — to je po dizajnu stalna tastatura; vlasnik se prebaci na drugi meni kroz akciju |
| **InlineKeyboard** | Privremena tastatura ispod poruke (podmeniji, sekcije, wizard) | **Uvek ima izlaz**: "❌ Zatvori" za top-level podmeni, "◀️ Nazad" + "❌ Zatvori" za duboke podmenije |

**Posledica za dizajn:** "Izlaz na svakom meniju" pravilo se odnosi na **InlineKeyboard podmenije**. ReplyKeyboard glavni meni ostaje trajan (standard Telegram UX). Ako vlasnik želi da "zatvori" glavni meni, to je moguće kroz `/start` ili prebacivanje na drugi meni — ali nije dugme "Zatvori" na trajnoj tastaturi.

## Emoji konvencija

Svaki dugme počinje emoji koji opisuje akciju/kategoriju. Jedan karakter (gde je moguće), bez viška.

### Glavne kategorije (meni) — sr + en

| Kategorija | Emoji | sr | en |
|-----------|-------|-----|-----|
| Termini | 📅 | Termini | Appointments |
| Usluge | 🛠 | Usluge | Services |
| Izveštaji | 📊 | Izveštaji | Reports |
| Podešavanja | ⚙️ | Podešavanja | Settings |
| Moj raspored | 🗓 | Moj raspored | My schedule |
| Moji termini | 📅 | Moji termini | My appointments |
| Moje usluge | 🛠 | Moje usluge | My services |
| Usluge (klijent) | 📋 | Usluge | Services |
| Zakaži termin | 📅 | Zakaži termin | Book |
| Otkaži termin | ❌ | Otkaži termin | Cancel |

### Sekcije Podešavanja — sr + en

| Sekcija | Emoji | sr | en |
|---------|-------|-----|-----|
| Zaposleni | 👤 | Zaposleni | Employees |
| Raspored | 🗓 | Raspored | Schedule |
| Uvoz/Izvoz | 📥 | Uvoz/Izvoz | Import/Export |
| Sistemsko (uključuje Blokade) | ⚙️ | Sistemsko | System |

### Akciona dugmad — sr + en

| Akcija | Emoji | sr | en | Hijerarhija |
|--------|-------|-----|-----|-------------|
| Potvrdi | ✅ | Potvrdi | Confirm | primarna |
| Primeni | ✅ | Primeni | Apply | primarna |
| Uvezi | ✅ | Uvezi | Import | primarna |
| Nazad | ◀️ | Nazad | Back | sekundarna |
| Zatvori | ❌ | Zatvori | Close | sekundarna |
| Odustani | ❌ | Odustani | Cancel | sekundarna |
| Otkaži | ❌ | Otkaži | Cancel | sekundarna |

**Pravilo hijerarhije:** na meniju sa više akcija, primarna (✅) ide prva u redu, sekundarne (◀️ / ❌) na kraju. Destruktivne akcije (Otkazi, Obrisi) koriste ❌.

## Raspored menija

### Glavni meni vlasnika — 2×2

```
📅 Termini    🛠 Usluge
📊 Izveštaji  ⚙️ Podešavanja
```

### Podešavanja — 2×2 + izlaz

```
👤 Zaposleni    🗓 Raspored
📥 Uvoz/Izvoz   ⚙️ Sistemsko
❌ Zatvori
```

Blokade ulaze pod **Sistemsko** (dogovoreno).

### Termini podmeni — sa izlazom

```
📅 Predstojeći termini
🗓 Kalendar termina
❌ Zatvori
```

### Meni zaposlenog

```
🗓 Moj raspored
📅 Moji termini
🛠 Moje usluge
```

### Meni klijenta

```
📋 Usluge
📅 Zakaži termin
❌ Otkaži termin
```

### Izlaz na svakom meniju

- **InlineKeyboard podmeniji** (Podešavanja, Termini, sekcije, kalendar, edit tok, wizard): uvek imaju izlaz
  - **Top-level podmeniji** (Podešavanja, Termini): "❌ Zatvori" dugme na dnu
  - **Duboki podmeniji** (sekcije, kalendar, edit): "◀️ Nazad" (nazad na roditelj) + "❌ Zatvori" (skroz izlaz)
- **ReplyKeyboard glavni meni**: trajan po dizajnu, nema "Zatvori" (vidi sekciju ReplyKeyboard vs InlineKeyboard)
- Ovo sprečava "zaglavljivanje" u podmeniju (poznati bug sa Podešavanja)

## Back-chain (konzistentnost nazad/odustani)

Svi wizard tokovi (import, promo, edit, booking) moraju imati **identičan back-chain**:

1. **◀️ Nazad** → vraća jedan korak unazad u toku (čuva uneseno)
2. **❌ Odustani** → izlazi iz celog toka, čisti privremeno stanje, vraća na matični meni
3. Redosled dugmića u redu: primarne akcije (✅) → sekundarne (◀️ Nazad, ❌ Odustani)

## Komande → dugmići (hibrid)

**Ideja:** svaka vlasnička komanda sa argumentima postaje dugme u podmeniju. Kad korisnik klikne dugme, umesto da kuca `/komanda arg1 arg2`, bot prikaže interaktivni tok.

**Hibrid po složenosti:**

| Broj argumenata | Interfejs | Primer |
|-----------------|-----------|--------|
| 0 | Direktno izvršenje | `/lista_usluga` |
| 1 | **Forma u jednoj poruci** — bot pita "Pošaljite X:" i korisnik odgovori | `/obrisi_uslugu <id>` |
| 2+ | **Wizard korak-po-korak** — bot pita svako polje redom, pa ✅ Potvrdi | `/dodaj_zaposlenog <ime> [telegram]` |

**Tok wizara (2+ argumenta):**
```
1. Dugme "👤 Dodaj zaposlenog" u podmeniju Zaposleni
2. Bot: "Ime zaposlenog?"
3. Korisnik: "Ana"
4. Bot: "Telegram ID (opciono)? 0 = preskoči"
5. Korisnik: "123456" ili "0"
6. Bot: "✅ Potvrdi / ◀️ Nazad / ❌ Odustani"
7. Potvrda → izvršava se postojeći handler komande sa prikupljenim argumentima
```

**Tehnički pristup:** generički mehanizam koji, na osnovu `CommandSpec`-a (parametri definisani u registru), zna koja polja da pita. Postojeći handleri komandi se pozivaju sa prikupljenim `context.args` — nema dupliranja logike. Komande se dele u 3 grupe po broju argumenata.

**Tekstualna `/pomoc`** ostaje kao rezerva (za napredne korisnike i komandnu liniju).

## Vlasnik kao jedini radnik (novo, nije bilo predviđeno)

**Problem:** ako vlasnik radi sam (nema zaposlenih), nema načina da vidi svoj raspored/termine kao radnik — jer meni vlasnika nema radnički pogled.

**Rešenje (dogovoreno): opcioni toggle u Podešavanjima**
- Nova stavka u sekciji Sistemsko: "👤 Ja sam i radnik" (toggle da/ne)
- Kad je uključeno: glavni meni vlasnika dobija radničke stavke pored vlasničkih

```
📅 Termini    🛠 Usluge        (vlasničke)
📊 Izveštaji  ⚙️ Podešavanja   (vlasničke)
🗓 Moj raspored               (radnički, toggle ON)
📅 Moji termini
🛠 Moje usluge
```

- Logika: ako toggle = ON, vlasnik može da koristi `show_employee_schedule`/`show_employee_appointments`/`show_employee_services` kao da je zaposleni (vlasnikov `employee_id` ili rad kao "vlasnik-radnik")
- Persistira se u config-u/bazi (ne u session)
- Ako toggle = OFF (default) → standardni vlasnički meni

**Napomena:** ovo rešava i simetriju — vlasnik koji radi sam ima isti radnički UX kao svaki zaposleni.

## Implementacija (nivo)

| Fajl | Promena |
|------|---------|
| `src/commands/spec_data.py` | `MENU_LAYOUT["owner"]` = 2×2 (već urađeno); parametri komandi u `CommandSpec` (za hibrid) |
| `src/bot/child/owner_menus.py` | Navy-stil etikete, sekcije 2×2, ❌ Zatvori |
| `src/bot/child/handlers.py` | `sub:close` handler (već urađeno), konsistentne etikete, vlasnik-radnik stavke |
| `src/commands/spec_data_child.py` | Definisanje parametara komandi (koja polja, obavezna/opciona) |
| `src/handlers/command_wizard.py` (novi) | Generički hibrid: forma za 1 arg, wizard za 2+; poziva postojeće handlere |
| `src/handlers/booking/keyboards.py` | Emoji na svim dugmićima (Bilo ko, Potvrdi, Nazad) |
| `src/handlers/edit/*.py` | Jedinstven ◀️ Nazad, ✅/❌ akcije, back-chain |
| `src/handlers/guidance.py` | Konsistentan Zatvori |
| `src/handlers/calendar.py` + `appointment_calendar.py` | ◀️ Nazad + ❌ Zatvori, emoji dani |
| `src/handlers/cancel.py`, `promotion.py`, `bulk_import/`, `import_appointments.py`, `online_payment.py` | Emoji etikete |
| `src/handlers/settings.py` ili u `guidance_owner.py` | Toggle "Ja sam i radnik" (Sistemsko sekcija) |
| `tests/unit/*` | Ažurirati testove koji assert-uju tekst dugmića + novi test da svaki podmeni ima izlaz |

**Kućna pravila:** bez komentara, fajlovi ≤ 400 linija (izmeštanje u module gde treba), coverage ≥ 90%, suite zelen, ruff čist.

## Testiranje

- Test da svaki InlineKeyboard podmeni (Podešavanja, Termini, sekcije, edit, booking, wizard) ima izlazno dugme (`sub:close` ili `◀️ Nazad`)
- Test konzistentnosti: svi dugmići u listi imaju emoji prefiks (odredjen skup)
- Test hibrida: komanda sa 1 arg → forma; komanda sa 2+ → wizard; wizard sakuplja polja i poziva postojeći handler sa `context.args`
- Test vlasnik-radnik: toggle OFF → standardni meni; toggle ON → radničke stavke u meniju
- Ažurirati postojeće testove koji assert-uju tačan tekst dugmića
- Manualno: `/start`, prolazak kroz svaki podmeni vlasničkog dela + potvrda izlaza; komanda kroz dugme

## Van opsega (future)

- Telegram Mini App sa pravim bojama (navy + svetla linija)
- Pretvaranje `/pomoc` u dugmiće za **zaposlenog i klijenta** (ovaj spec fokusira vlasničke; proširenje kasnije)
- Godfather bot meniji
