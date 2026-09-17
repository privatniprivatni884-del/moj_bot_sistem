# Komande i meniji — vlasnički priručnik

> **Status:** sinhronizovano sa registrom komandi (verifikovano `scripts/verify_commands.py`).
> Ako neka komanda postoji u registru, a nije ovde — ili je ovde, a ne postoji u registru —
> skripta prijavljuje razliku. Redosled u dokumentu = redosled po ulozi, ne po važnosti.
>
> **Imena:** svaka komanda ima novo srpsko ime, englesko ime i (gde postoji) stari alias.
> Sva imena rade — koristiš bilo koje. Novo srpsko ime je u **boldovanoj** varijanti.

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
| 🧑‍🔧 Moj profil | Profil zaposlenog (usluge, raspored, Telegram ID) |

### 1.3 Meni klijenta

| Dugme | Šta radi |
|-------|----------|
| 📋 Usluge | Prikaz usluga (sa cenama i promocijama) |
| 📅 Zakaži termin | Tok zakazivanja |
| ❌ Otkaži termin | Otkazivanje po šifri |
| 📅 Moji termini | Pregled potvrđenih termina — pored svakog dugmad ✏️ (zahtev za izmenu) i 🔄 (ponovno zakazivanje istog termina) |
| ℹ️ Info | Informacije o salonu (adresa, telefon, radno vreme) |
| 🌐 Jezik | Promena jezika komandi i menija |

---

## 2. Child bot — komande vlasnika

> Komande ispod možeš kucati direktno u chat, ali su sve dostupne i kao **dugmići** u podmenijima.
> Komande bez argumenata izvršavaju se odmah, sa jednim argumentom prikazuju formu u jednoj poruci,
> a sa dva ili više pokreću čarobnjak (wizard) korak-po-korak — bot pita svako polje redom i traži potvrdu.

### 2.1 Postavke i pomoć

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/setup` = **`/podesavanje`** | — (čarobnjak korak po korak) | Vodič za podešavanje: usluge → zaposleni → radno vreme → lokacije |
| `/help` = **`/pomoc`** | — | Interaktivni meni pomoći prilagođen ulozi |
| `/pomoc_nivo` = `/help_level` | — | Uključi/isključi prikazivanje pomoći uz svaku komandu |
| `/health` | — | Tehnička provera da bot odgovara (vraća OK) |
| `/jezik` = `/language` | `[sr\|en]` | Promena jezika komandi i menija |
| **`/popunjenost_profila`** = `/profile_completeness` = `/popunjenost` | — | Checklist popunjenosti profila (vlasnik + zaposleni) sa ✅/❌ |
| `/profil` = `/profile` | `<naziv> (npr. frizer)` | Učitava šablon biznisa u config (dodaje usluge, raspored, lokacije) |
| **`/online_placanje`** = `/online_payment` | `[on\|off]` | Uključi/isključi online plaćanje; bez argumenta prikazuje status |
| **`/vlasnik_radnik`** = `/owner_worker` | — | Uključi/isključi radnički pogled za vlasnika; kad je uključen, vlasnički meni dobija radničke stavke (Moj raspored, Moji termini, Moje usluge). Dostupan i kao dugme u Podešavanja → Sistemsko |

### 2.2 Usluge

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| **`/dodaj_uslugu`** = `/add_service` = `/dodaj_usluga` | `<naziv> <trajanje_min> <cena> [opis]` | Dodaje uslugu; klijente koji su je tražili obaveštava da je sada dostupna |
| **`/obrisi_uslugu`** = `/remove_service` = `/obrisi_usluga` | `<id_usluge>` | Deaktivira uslugu (meko brisanje) |
| `/lista_usluga` = `/list_services` | — | Lista aktivnih usluga sa ID, trajanjem i cenom |

### 2.3 Zaposleni

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/dodaj_zaposlenog` = `/add_employee` | `<ime> [telegram_id]` | Dodaje zaposlenog; bez telegram_id generiše pozivni link za aktivaciju |
| `/ukloni_zaposlenog` = `/remove_employee` | `<id>` | Deaktivira zaposlenog |
| `/lista_zaposlenih` = `/list_employees` | — | Lista zaposlenih sa ID i Telegram ID |
| `/dodaj_uslugu_zaposlenom` = `/add_employee_service` | `<id_zaposlenog> <id_usluge>` | Povezuje uslugu sa zaposlenim |
| `/povezi_usluge` = `/link_services` | — (interaktivno) | Meni: izbor zaposlenog pa uključivanje/isključivanje njegovih usluga |
| `/raspored_zaposlenog` = `/employee_schedule` | `<id> [add <dan> HH:MM HH:MM \| remove <id>]` | Pregled i izmena nedeljnog rasporeda zaposlenog |

### 2.4 Klijenti

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/klijent` = `/client` | `<telegram_id>` | Profil klijenta (posete, potrošnja, telefon) |
| `/moji_klijenti` = `/my_clients` | — | Lista klijenata po poslednjoj poseti |
| `/klijent_pretraga` = `/client_search` | `<ime>` | Pretraga klijenata po imenu |
| `/oznaci_dolazak` = `/mark_arrival` | `<id_termina>` | Označava da je klijent došao |
| `/obavesti_klijente` = `/notify_clients` = `/obavesti` | `<naziv_usluge>` | Šalje poruku klijentima koji su tražili tu uslugu da je dostupna |
| `/neostvareni_zahtevi` = `/unmet_requests` | — | Poslednjih 20 neostvarenih zahteva klijenata |
| `/blokiraj` = `/block` | `<telegram_id> [razlog]` | Blokira klijenta (ne može da koristi bota) |
| `/odblokiraj` = `/unblock` | `<telegram_id>` | Skida blokadu |
| `/lista_blokiranih` = `/list_blocked` | — | Lista blokiranih sa razlozima |

### 2.5 Raspored i izuzeci

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/neradni_dan` = `/non_working_day` | `[datum] [razlog]` | Označava dan kao neradni; bez datuma — kalendar |
| `/neradni_period` = `/non_working_period` | `[od] [do] [razlog]` | Period neradnih dana; obaveštava klijente o zatvaranju |
| `/radni_dan` = `/working_day` | `<datum> <od> <do>` | Vanredni radni dan |
| `/izmeni_dan` = `/modify_day` | `<datum> <od> <do>` | Menja radno vreme za konkretan datum |
| `/raspored_override` = `/schedule_override` | — | Kalendar sa oznakama izuzetaka (🔴 neradni / 🟢 radni) |
| `/obrisi_izuzetak` = `/delete_override` | `<datum>` | Briše izuzetak rasporeda |

### 2.6 Import / export

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| **`/uvoz`** = `/import` | — (interaktivno) | Import zaposlenih/rasporeda, promocija ili usluga iz CSV/JSON (uz potvrdu) |
| **`/uvoz_termina`** = `/import_appointments` = `/import_termini` | — (interaktivno) | Import termina iz CSV/JSON (validacija konflikata) |
| **`/izvoz`** = `/export` | `[employees\|promotions\|services] [csv\|json]` | Eksport podataka |
| **`/sablon_csv`** = `/template_csv` | — | Šalje CSV predložak za popunjavanje |
| **`/sablon_json`** = `/template_json` | — | Šalje JSON predložak |
| **`/uvoz_log`** = `/import_log` | — | Istorija importa zaposlenih (poslednjih 10) |
| **`/ponisti_uvoz`** = `/cancel_import` = `/ponisti_import` | `<id_importa>` | Poništava import zaposlenih |
| **`/uvoz_termina_log`** = `/import_appointments_log` = `/import_termini_log` | — | Istorija importa termina |
| **`/ponisti_uvoz_termina`** = `/cancel_appointments_import` = `/ponisti_import_termina` | `<id_importa>` | Poništava import termina |

### 2.7 Promocije

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/promocija` = `/promotion` = `/akcija` | `<naslov>` | Čarobnjak: period → tip umanjenja → vrednost → usluge → potvrda |
| `/obrisi_promociju` = `/remove_promotion` | `[id]` | Briše promociju; bez ID-a prvo lista sve |

### 2.8 Izveštaji i backup

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/dnevni_izvestaj` = `/daily_report` | — | Dnevni izveštaj (termini, novi klijenti, prihod, no-shows) — šalje se i ka father sistemu |
| `/statistika` = `/statistics` | — | Statistika (dnevni izveštaj za vlasnika, bez slanja ka father sistemu) |
| **`/izvestaj_usluge`** = `/service_report` | `[dana]` (podrazumevano 30) | Izveštaj po uslugama: broj termina, prihod, otkazivanja i no-show, popunjenost po satu/danu |
| **`/izvestaj_raspored`** = `/schedule_report` | `[dana]` (podrazumevano 30) | Izveštaj rasporeda: zauzetost termina po danu i satu |
| **`/izvestaj_zaposleni`** = `/employee_report` | `[dana]` (podrazumevano 30) | Izveštaj po zaposlenima: broj termina, prihod, otkazivanja i no-show |

### 2.9 Rezervacije (vlasnik)

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/otkazi` = `/cancel` | `<šifra>` | Otkazivanje po šifri (klijent koristi isto; meni koristi interaktivni tok) |

### 2.10 Lokacije

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/dodaj_lokaciju` = `/add_location` | `<naziv> [adresa]` | Dodaje poslovnu lokaciju (npr. `/dodaj_lokaciju Salon Bulevar_1`) |
| `/lista_lokacija` = `/list_locations` | — | Lista aktivnih lokacija |
| `/obrisi_lokaciju` = `/remove_location` | `<naziv>` | Uklanja (deaktivira) lokaciju |

---

## 3. Child bot — komande klijenata

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/start` | — | Pozdrav + meni klijenta |
| `/otkazi` = `/cancel` | `<šifra>` | Otkazuje termin po šifri (uz proveru roka za otkazivanje) |
| `/help` = `/pomoc` | — | Pomoć |

> Klijent najčešće koristi samo meni (dugmići) — komande su rezervne.

---

## 4. Godfather bot — komande (tvoj globalni bot)

| Komanda | Argumenti | Svrha |
|---------|-----------|-------|
| `/start` | — | Lista svih komandi Godfather bota |
| **`/pregled`** = `/dashboard` | — | Globalna statistika sistema (broj father-a, child botova, termina, prihod, pending feature request-ovi) |
| **`/lista_botova`** = `/fathers` | `[stranica]` | Lista registrovanih father-a (10 po stranici) sa statusima |
| **`/izaberi_bota`** = `/father` | `<id>` | Detalji o jednom father-u + njegov poslednji izveštaj |
| **`/izvestaji`** = `/reports` | `[dana]` (podrazumevano 30) | Poslednji sistemski izveštaji |
| **`/analitika`** = `/analytics` | `[dana]` (podrazumevano 30) | Zbirna analitika sistema |
| **`/funkcije`** = `/features` | `[stranica]` | Feature request-ovi koji nisu implementirani (5 po stranici) |
| **`/sabloni`** = `/templates` | — | Spisak dostupnih šablona |
| **`/sablon`** = `/template` | `<ime>` | Detalji konkretnog šablona |
| **`/upozorenje`** = `/alert` | — | Lista "tihih" father-a (nisu poslali izveštaj 24h) |
| **`/promeni_rezim`** = `/toggle_father` | `<id>` | Uključi/isključi father (traži potvrdu) |
| **`/propagiraj`** = `/propagate` | `<template>` | Propagira šablon na sve botove (traži potvrdu) |
| **`/kreiraj_bot`** = `/create_bot` | wizard | Kreira child bot (template → bot_id → owner → token → hosting, traži potvrdu) |
| **`/publikuj_profil`** = `/publish_profile` | wizard | Publikuje profil bota (bot_id → template → owner → radnici, traži potvrdu) |
| `/profil` = `/profile` | `<bot_id>` | Pregled profila bota (vlasnik, radnici, usluge) |
| `/kb_review` | — | Pregled predloga za knowledge base (čeka na odobrenje) |
| `/otkazi` = `/cancel` | — | Prekida interaktivni tok |

---

## 5. Kako `/start` odlučuje ko si ti

Bot na osnovu tvog Telegram ID-a i zapisa u bazi razlikuje **vlasnika**, **zaposlenog** i **klijenta**:

- **Vlasnik** — tvoj Telegram ID (iz `owner_id` u config-u) → meni vlasnika.
- **Zaposleni** — aktivan zapis zaposlenog sa tvojim Telegram ID-em (aktiviran preko pozivnog linka `/start zaposleni_<kod>`) → meni zaposlenog.
- **Klijent** — svi ostali → meni klijenta.
