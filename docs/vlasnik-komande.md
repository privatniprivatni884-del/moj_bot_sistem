# Komande i meniji — vlasnički priručnik

> **Status:** sinhronizovano sa kodom (verifikovano `scripts/verify_commands.py`).
> Ako neka komanda postoji u kodu, a nije ovde — ili je ovde, a ne postoji u kodu —
> skripta prijavljuje razliku. Redosled u dokumentu = redosled po ulozi, ne po važnosti.

## Nivoi sistema

| Nivo | Šta je | Ko ga koristi |
|------|--------|---------------|
| **Child bot** | Bot jednog biznisa (npr. tvoj frizer) | Vlasnik, zaposleni, klijenti |
| **Father** | Servis u pozadini (registracija, izveštaji, Q&A za vlasnika) | Nema komandi — radi sam |
| **Godfather bot** | Tvoj lični globalni bot za sve botove | Ti (vlasnik sistema) |

---

## 1. Child bot — meniji

Kad korisnik pokrene `/start`, bot na osnovu uloge prikazuje odgovarajući meni (tastaturu).

### 1.1 Meni vlasnika

| Dugme | Šta radi |
|-------|----------|
| 📅 Zakaži termin | Pokreće tok zakazivanja (usluga → zaposleni → datum/vreme → potvrda) |
| ❌ Otkaži termin | Lista tvojih termina za otkazivanje |
| 📋 Termini | Pregled svih termina (vlasnik) |
| 🛠 Usluge | Meni za upravljanje uslugama |
| 📊 Izveštaji | Pregled izveštaja (dnevni, popunjenost...) |
| ⚙️ Podešavanja | Meni sa svim komandama upravljanja (zaposleni, import, blokade, izuzeci...) |

### 1.2 Meni zaposlenog

| Dugme | Šta radi |
|-------|----------|
| 🗓 Moj raspored | Nedeljni raspored zaposlenog |
| 📅 Moji termini | Termini zaposlenog |
| 🛠 Moje usluge | Usluge koje zaposleni pruža |

### 1.3 Meni klijenta

| Dugme | Šta radi |
|-------|----------|
| 📋 Usluge | Prikaz usluga (sa cenama i promocijama) |
| 📅 Zakaži termin | Tok zakazivanja |
| ❌ Otkaži termin | Otkazivanje po šifri |

---

## 2. Child bot — komande vlasnika

### 2.1 Postavke i pomoć

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/setup` | — (čarobnjak korak po korak) | Vodič za podešavanje: usluge → zaposleni → radno vreme → lokacije |
| `/help` ili `/pomoc` | — | Interaktivni meni pomoći prilagođen ulozi |
| `/health` | — | Tehnička provera da bot odgovara (vraća OK) |
| `/popunjenost` | — | Checklist popunjenosti profila (vlasnik + zaposleni) sa ✅/❌ |
| `/profil` | `<naziv> (npr. frizer)` | Učitava šablon biznisa u config (dodaje usluge, raspored, lokacije) |
| `/online_placanje` | `[on\|off]` | Uključi/isključi online plaćanje; bez argumenta prikazuje status |

### 2.2 Usluge

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/dodaj_usluga` | `<naziv> <trajanje_min> <cena> [opis]` | Dodaje uslugu; klijente koji su je tražili obaveštava da je sada dostupna |
| `/obrisi_usluga` | `<id_usluge>` | Deaktivira uslugu (meko brisanje) |
| `/lista_usluga` | — | Lista aktivnih usluga sa ID, trajanjem i cenom |

### 2.3 Zaposleni

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/dodaj_zaposlenog` | `<ime> [telegram_id]` | Dodaje zaposlenog; bez telegram_id generiše pozivni link za aktivaciju |
| `/ukloni_zaposlenog` | `<id>` | Deaktivira zaposlenog |
| `/lista_zaposlenih` | — | Lista zaposlenih sa ID i Telegram ID |
| `/dodaj_uslugu_zaposlenom` | `<id_zaposlenog> <id_usluge>` | Povezuje uslugu sa zaposlenim |
| `/povezi_usluge` | — (interaktivno) | Meni: izbor zaposlenog pa uključivanje/isključivanje njegovih usluga |
| `/raspored_zaposlenog` | `<id> [add <dan> HH:MM HH:MM \| remove <id>]` | Pregled i izmena nedeljnog rasporeda zaposlenog |

### 2.4 Klijenti

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/klijent` | `<telegram_id>` | Profil klijenta (posete, potrošnja, telefon) |
| `/moji_klijenti` | — | Lista klijenata po poslednjoj poseti |
| `/klijent_pretraga` | `<ime>` | Pretraga klijenata po imenu |
| `/oznaci_dolazak` | `<id_termina>` | Označava da je klijent došao |
| `/obavesti_klijente` | `<naziv_usluge>` | Šalje poruku klijentima koji su tražili tu uslugu da je dostupna |
| `/neostvareni_zahtevi` | — | Poslednjih 20 neostvarenih zahteva klijenata |
| `/blokiraj` | `<telegram_id> [razlog]` | Blokira klijenta (ne može da koristi bota) |
| `/odblokiraj` | `<telegram_id>` | Skida blokadu |
| `/lista_blokiranih` | — | Lista blokiranih sa razlozima |

### 2.5 Raspored i izuzeci

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/neradni_dan` | `[datum] [razlog]` | Označava dan kao neradni; bez datuma — kalendar |
| `/neradni_period` | `[od] [do] [razlog]` | Period neradnih dana; obaveštava klijente o zatvaranju |
| `/radni_dan` | `<datum> <od> <do>` | Vanredni radni dan |
| `/izmeni_dan` | `<datum> <od> <do>` | Menja radno vreme za konkretan datum |
| `/raspored_override` | — | Kalendar sa oznakama izuzetaka (🔴 neradni / 🟢 radni) |
| `/obrisi_izuzetak` | `<datum>` | Briše izuzetak rasporeda |

### 2.6 Import / export

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/import` | — (interaktivno) | Import zaposlenih/rasporeda, promocija ili usluga iz CSV/JSON (uz potvrdu) |
| `/import_termini` | — (interaktivno) | Import termina iz CSV/JSON (validacija konflikata) |
| `/export` | `[employees\|promotions\|services] [csv\|json]` | Eksport podataka |
| `/template_csv` | — | Šalje CSV predložak za popunjavanje |
| `/template_json` | — | Šalje JSON predložak |
| `/import_log` | — | Istorija importa zaposlenih (poslednjih 10) |
| `/ponisti_import` | `<id_importa>` | Poništava import zaposlenih |
| `/import_termini_log` | — | Istorija importa termina |
| `/ponisti_import_termina` | `<id_importa>` | Poništava import termina |

### 2.7 Promocije

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/promocija` | `<naslov>` | Čarobnjak: period → tip umanjenja → vrednost → usluge → potvrda |
| `/obrisi_promociju` | `[id]` | Briše promociju; bez ID-a prvo lista sve |

### 2.8 Izveštaji i backup

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/dnevni_izvestaj` | — | Dnevni izveštaj (termini, novi klijenti, prihod, no-shows) — šalje se i ka father sistemu |
| `/backup` | — | Kreira backup baze i šalje ti ga kao dokument |

### 2.9 Rezervacije (vlasnik)

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/otkazi` | `<šifra>` | Otkazivanje po šifri (klijent koristi isto; meni koristi interaktivni tok) |

---

## 3. Child bot — komande klijenata

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/start` | — | Pozdrav + meni klijenta |
| `/otkazi` | `<šifra>` | Otkazuje termin po šifri (uz proveru roka za otkazivanje) |
| `/help` | — | Pomoć |

> Klijent najčešće koristi samo meni (dugmići) — komande su rezervne.

---

## 4. Godfather bot — komande (tvoj globalni bot)

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/start` | — | Lista svih komandi Godfather bota |
| `/dashboard` | — | Globalna statistika sistema (broj father-a, child botova, termina, prihod, pending feature request-ovi) |
| `/fathers` | `[stranica]` | Lista registrovanih father-a (10 po stranici) sa statusima |
| `/father` | `<id>` | Detalji o jednom father-u + njegov poslednji izveštaj |
| `/reports` | `[dana]` (podrazumevano 30) | Poslednji sistemski izveštaji |
| `/analytics` | `[dana]` (podrazumevano 30) | Zbirna analitika sistema |
| `/features` | `[stranica]` | Feature request-ovi koji nisu implementirani (5 po stranici) |
| `/templates` | — | Spisak dostupnih šablona |
| `/template` | `<ime>` | Detalji konkretnog šablona |
| `/alert` | — | Lista "tihih" father-a (nisu poslali izveštaj 24h) |
| `/toggle_father` | `<id>` | Uključi/isključi father (traži potvrdu) |
| `/propagiraj` | `<template>` | Propagira šablon na sve botove (traži potvrdu) |
| `/cancel` | — | Prekida interaktivni tok |

---

## 5. Kako `/start` odlučuje ko si ti

Bot na osnovu tvog Telegram ID-a i zapisa u bazi razlikuje **vlasnika**, **zaposlenog** i **klijenta**:

- **Vlasnik** — tvoj Telegram ID (iz `owner_id` u config-u) → meni vlasnika.
- **Zaposleni** — aktivan zapis zaposlenog sa tvojim Telegram ID-em (aktiviran preko pozivnog linka `/start zaposleni_<kod>`) → meni zaposlenog.
- **Klijent** — svi ostali → meni klijenta.
