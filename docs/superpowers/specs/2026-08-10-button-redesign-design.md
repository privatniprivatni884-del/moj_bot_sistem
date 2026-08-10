# Redizajn dugmića — konzistentan UI jezik u Telegram chatu

**Datum:** 2026-08-10
**Status:** DIZAJN (nije implementirano)

## Goal

Jedinstven, konzistentan i intuitivan izgled svih dugmića u Telegram chatu: ujednačen emoji prefiks po kategoriji, kratke jasne etikete, logičan raspored (primarna vs sekundarna akcija), i izlazno dugme na svakom meniju — radi lakše manipulacije i prepoznatljivosti.

## Opseg

- **Child bot** — vlasnički, zaposleni i klijentski meniji (svi `InlineKeyboard`/`ReplyKeyboard`).
- **Nije u opsegu:** Godfather bot (zaseban tok, kasnije), Telegram Mini App (web sa pravim bojama — van opsega), promena boja/linija dugmića (Telegram ih ne podržava).

## Ograničenje platforme (važno)

Telegram dugmići u chatu **ne mogu promeniti boje, border-e ni fontove** — izgled diktira Telegram (tema korisnika). Zato se "redizajn" primenjuje kroz ono što Telegram podržava:

1. **Emoji prefiks** na svim dugmićima
2. **Kratke, jasne etikete**
3. **Raspored/grupisanje** (redovi, primarna/sekundarna)
4. **Izlazno dugme** na svakom meniju

Navy blue + tanka svetla linija (dogovoreno u brainstorm-u) postaje **vizuelni identitet** — koristi se kao referenca u dokumentaciji/brandingu i u budućem Telegram Mini App-u, ali se ne može iscrtati na dugme u chatu.

## Emoji konvencija

Svaki dugme počinje emoji koji opisuje akciju/kategoriju. Jedan karakter (gde je moguće), bez viška.

### Glavne kategorije (meni)

| Kategorija | Emoji | Etiketa |
|-----------|-------|---------|
| Termini | 📅 | Termini |
| Usluge | 🛠 | Usluge |
| Izveštaji | 📊 | Izveštaji |
| Podešavanja | ⚙️ | Podešavanja |
| Moj raspored | 🗓 | Moj raspored |
| Moji termini | 📅 | Moji termini |
| Moje usluge | 🛠 | Moje usluge |
| Usluge (klijent) | 📋 | Usluge |
| Zakaži termin | 📅 | Zakaži termin |
| Otkaži termin | ❌ | Otkaži termin |

### Sekcije Podešavanja

| Sekcija | Emoji | Etiketa |
|---------|-------|---------|
| Zaposleni | 👤 | Zaposleni |
| Raspored | 🗓 | Raspored |
| Uvoz/Izvoz | 📥 | Uvoz/Izvoz |
| Sistemsko (uključuje Blokade) | ⚙️ | Sistemsko |

### Akciona dugmad

| Akcija | Emoji | Etiketa | Hijerarhija |
|--------|-------|---------|-------------|
| Potvrdi | ✅ | Potvrdi | primarna |
| Primeni | ✅ | Primeni | primarna |
| Uvezi | ✅ | Uvezi | primarna |
| Nazad | ◀️ | Nazad | sekundarna |
| Zatvori | ❌ | Zatvori | sekundarna |
| Odustani | ❌ | Odustani | sekundarna |
| Otkaži | ❌ | Otkaži | sekundarna |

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

### Izlaz na svakom meniju

- **Top-level meniji** (Podešavanja, Termini): "❌ Zatvori" dugme na dnu
- **Podmeniji** (sekcije, kalendar, edit tok): "◀️ Nazad" (nazad na roditelj) + "❌ Zatvori" (skroz izlaz)
- Ovo sprečava "zaglavljivanje" u podmeniju (poznati bug sa Podešavanja)

## /komande → dugmići

Ideja: umesto tekstualne liste komandi u `/pomoc`, prikazati **interaktivne dugmiće** po kategorijama (kao meni). Preporuka: **da, ali postepeno** — glavne komande (dodaj/obriši uslugu, dodaj zaposlenog, blokiraj...) postaju dugmići kroz postojeći `_owner_categories` mehanizam. Tekstualna `/pomoc` ostaje kao rezerva (za napredne/komandne linije).

**Opseg za ovaj task:** fokus na vizuelnu konzistentnost postojećih dugmića + izlazna dugmad. Pretvaranje `/pomoc` u dugmiće je **sledeći korak** (zaseban task) — ne u ovom spec-u.

## Implementacija (nivo)

| Fajl | Promena |
|------|---------|
| `src/commands/spec_data.py` | `MENU_LAYOUT["owner"]` = 2×2 (već urađeno) |
| `src/bot/child/owner_menus.py` | Navy-stil etikete, sekcije 2×2, ❌ Zatvori |
| `src/bot/child/handlers.py` | `sub:close` handler (već urađeno), konsistentne etikete |
| `src/handlers/booking/keyboards.py` | Emoji na svim dugmićima (Bilo ko, Potvrdi, Nazad) |
| `src/handlers/edit/*.py` | Jedinstven ◀️ Nazad, ✅/❌ akcije |
| `src/handlers/guidance.py` | Konsistentan Zatvori |
| `src/handlers/calendar.py` + `appointment_calendar.py` | ◀️ Nazad + ❌ Zatvori, emoji dani |
| `src/handlers/cancel.py`, `promotion.py`, `bulk_import/`, `import_appointments.py`, `online_payment.py` | Emoji etikete |
| `tests/unit/*` | Ažurirati testove koji assert-uju tekst dugmića + novi test da svaki meni ima izlaz |

**Kućna pravila:** bez komentara, fajlovi ≤ 400 linija (izmeštanje u module gde treba), coverage ≥ 90%, suite zelen, ruff čist.

## Testiranje

- Test da svaki meni (owner meni, Podešavanja, Termini, sekcije, edit, booking) ima izlazno dugme (`sub:close` ili `◀️ Nazad`)
- Test konzistentnosti: svi dugmići u listi imaju emoji prefiks (odredjen skup)
- Ažurirati postojeće testove koji assert-uju tačan tekst dugmića
- Manualno: `/start`, prolazak kroz svaki podmeni vlasničkog dela + potvrda izlaza

## Van opsega (future)

- Telegram Mini App sa pravim bojama (navy + svetla linija)
- Pretvaranje `/pomoc` u dugmiće (sledeći task)
- Godfather bot meniji
