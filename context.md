# Moj Bot Sistem — Kontekst

> **Referentni dokument.** Detaljna arhitektura, data modeli i funkcionalnosti.
> **Plan realizacije (uloge, sprintovi, testovi, rizici)** nalazi se u `plan.md`.

## Vizija
Svaki mali privrednik ima svoj Telegram chatbot koji omogućava klijentima da zakazuju termine, a privrednik dobija automatski .ics kalendarski fajl za svaki zakazan termin.

## Arhitektura — Tri nivoa

```
TI
  └── GODFATHER BOT (globalna analitika + template management + feature propagation)
       ├── Father Bot 1 (do 20 child botova — lokalna analitika + backup)
       │    ├── Child Bot 1
       │    ├── Child Bot 2
       │    └── ...
       ├── Father Bot 2 (do 20 child botova)
       │    └── ...
       └── Father Bot N
            └── ...
```

### Godfather Bot (globalni, tvoj centralni dashboard)

Godfather je treći nivo koji postaje relevantan tek kada sistem preraste 20-40 child botova. On **ne komunicira direktno sa child botovima** — uvek ide preko Father-a.

```
GODFATHER BOT (jedan, tvoj bot)
│
├── GLOBALNA ANALITIKA
│   ├── Sumira podatke sa svih Father Botova
│   ├── Detektuje globalne trendove
│   │   └── "60% child botova u kategoriji 'frizer' ima zahtev za masažom"
│   │   └── "3 različita Father-a su prijavila potrebu za online_payment"
│   ├── Cross-Father analiza
│   │   └── "Isti klijent je blokiran na 2 različita child bota"
│   └── Template optimizacija
│       └── "Frizer template je ažuriran — 12 child botova koristi staru verziju"
│
├── TEMPLATE MANAGEMENT
│   ├── Čuva master template-e po delatnostima (frizer.toml, zubar.toml...)
│   ├── Ažurira template-e kad ti odobriš
│   └── Propagira izmene na sve Father-e
│
├── FEATURE PROPAGATION
│   ├── Prima FeatureRequest-e od svih Father-a (agregirane)
│   ├── Predlaže ti: "Dodaj group_booking u sistem?"
│   ├── Ako odobriš → ažurira template + šalje svim Father-ima
│   └── Father-i dalje propagiraju svojim child botovima
│
├── FATHER BOT ORKESTRACIJA
│   ├── Kreira novog Father-a kad jedan dostigne limit
│   ├── Prati status svih Father-a (ali ne heartbeat-uje)
│   ├── Preuzima Father-a ako padne (ima pristup njegovim tokenima)
│   └── Taskovi (npr. "backupiraj sve baze") → delegira Father-ima
│
└── TVOJ DASHBOARD
    ├── Pregled svih botova u sistemu (hiljade)
    ├── Filter po delatnosti, Father-u, statusu
    ├── Predlozi za unapređenje (automatski)
    └── Jedna komanda → propagira na sve
```

### Godfather — pravila
- Godfather **ne heartbeat-uje** Father-e (isti princip samostalnosti)
- Godfather **ne komunicira direktno** sa child botovima
- Godfather **ne čuva backup child baza** (to radi Father)
- Godfather **samo sumira i orkestrira**
- Ti si jedini korisnik Godfather bota
- Godfather postaje aktivan tek kad ima 2+ Father-a (do tada si ti "godfather")

### Father Bot (centralni, tvoj) — Analitičar i Backup
Father Bot nije mikro-menadžer. On ne heartbeat-uje child botove svakih 30s, ne restartuje ih i ne diše im za vratom. Njegova vrednost je u **uvidima, analizi i mogućnosti proširenja**.

```
FATHER BOT (jedan, tvoj bot)
│
├── ANALITIKA I UVidi
│   ├── Prima dnevne izveštaje od child botova
│   │   └── "Šta su korisnici tražili a nema u ponudi"
│   │   └── "Koji termini su najtraženiji"
│   │   └── "Koji klijenti otkazuju"
│   ├── Analizira trendove i daje tebi kvalitetne predloge
│   └── Detektuje šta bi trebalo unaprediti
│
├── REGISTAR I BACKUP
│   ├── Spisak svih child botova (token, firma, vlasnikov ID)
│   ├── Backup child baza (periodično)
│   └── Zna stanje svakog bota (ali ne diše mu za vratom)
│
├── PREUZIMANJE (samo kad treba)
│   ├── Ako child bot više nije u funkciji → preuzima njegov token
│   │   (ima pristup tokenima, ali ih ne koristi dok ne zatreba)
│   └── Omogućava kontinuitet dok se child ne popravi
│
└── PROŠIRENJE FUNKCIONALNOSTI
    ├── Može da doda novu funkcionalnost child botu
    │   (npr. "dodaj opciju za grupno zakazivanje")
    └── Ti odlučuješ šta se prosleđuje child botovima
```

### Child Bot (po jedan za svakog privrednika) — Potpuno samostalan
Child bot je **sam sebi gazda**. Sam vodi raspored, zakazuje, šalje .ics, čuva podatke.

Jedina veza sa ocem: **jednom dnevno pošalje izveštaj**:
- "Ove nedelje 5 klijenata je tražilo termin subotom, a nemam subotu"
- "3 klijenta su otkazala jer im 09:00 ne odgovara, tražili su 07:00"
- "2 klijenta su pitala da li radim vikendom"
- "Evo backup moje baze"

```
CHILD BOT (potpuno samostalan)
│
├── Upravlja rasporedom i zakazivanjem
├── Loguje šta korisnici traže van ponude
├── Jednom dnevno šalje ocu:
│   ├── Izveštaj o upitima i trendovima
│   ├── Statistiku termina
│   └── Backup baze
└── Nema heartbeat, nema stalnu vezu sa ocem
```

## Osnovni koncept (Child Bot)
- **Jedan bot po instanci** — svaki privrednik dobija svoj bot token
- **Dvostrana komunikacija** — unutar istog bota i vlasnik i klijenti
- **Vlasnik** se identifikuje preko Telegram ID (u config-u)
- **Klijent** je svako drugi ko piše botu
- **Raspored i usluge se ne menjaju kroz chat** — unapred definisani
  - Moguće je dodavati nove vrste usluga po potrebi (proširenje, ne izmena)

## Tehnologije
- **Backend:** Python (python-telegram-bot v20+)
- **Baza:** PostgreSQL preko SQLAlchemy (asinhroni driver — asyncpg)
  - Jedan PostgreSQL server (lokalni Docker container)
  - Svaki child bot ima sopstvenu **šemu** (schema) unutar iste PostgreSQL baze
  - Father Bot i Godfather imaju posebne šeme za registar, backup i analitiku
  - SQLAlchemy omogućava lak prelazak na drugu bazu ako ikad zatreba
- **Deployment baze:** Docker Compose — `docker compose up -d postgres` (jedna komanda)
- **Kalendar:** icalendar biblioteka za .ics generisanje
- **Višejezičnost:** JSON fajlovi (sr.json, en.json + lako dodavanje)
- **Komunikacija child → father:** HTTP REST API na localhost
- **Komunikacija father → godfather:** HTTP REST API na localhost

## Meni komandi — posebno za vlasnika, posebno za klijenta

Svaki bot na `/` prikazuje meni sa dostupnim komandama. Telegram API (`setMyCommands`) podržava **scopes** — različite komande za različite korisnike.

### Implementacija
U `python-telegram-bot` v20+:
```python
from telegram import BotCommand, BotCommandScopeChat, BotCommandScopeAllPrivateChats

# Komande za vlasnika
await bot.set_my_commands(
    commands=[
        BotCommand("termini", "Pregled zakazanih termina"),
        BotCommand("statistika", "Pregled broja klijenata i termina"),
        BotCommand("dodaj_usluga", "Dodaje novu uslugu u ponudu"),
        BotCommand("obrisi_usluga", "Uklanja uslugu iz ponude"),
        BotCommand("moji_klijenti", "Lista svih klijenata"),
        BotCommand("mesecni_izvestaj", "Mesečni izveštaj"),
        BotCommand("blokiraj", "Blokira klijenta"),
        BotCommand("odblokiraj", "Uklanja blokadu"),
        BotCommand("lista_blokiranih", "Pregled blokiranih"),
        BotCommand("neradni_dan", "Obeležava dan kao neradni"),
        BotCommand("radni_dan", "Dodaje vanredni radni dan"),
        BotCommand("klijent", "Istorija klijenta"),
        BotCommand("moji_klijenti", "Lista svih klijenata"),
    ],
    scope=BotCommandScopeChat(owner_id)
)

# Komande za klijente
await bot.set_my_commands(
    commands=[
        BotCommand("start", "Zakaži termin / Informacije"),
        BotCommand("otkazi", "Otkaži termin"),
    ],
    scope=BotCommandScopeAllPrivateChats()
)
```

### Rezultat

**Vlasnik vidi** kad kucne `/`:
```
/termini — Pregled zakazanih termina
/statistika — Pregled broja klijenata i termina
/dodaj_usluga — Dodaje novu uslugu u ponudu
/blokiraj — Blokira klijenta
/neradni_dan — Obeležava dan kao neradni
/klijent — Istorija klijenta
... (sve vlasničke komande)
```

**Klijent vidi** kad kucne `/`:
```
/start — Zakaži termin / Informacije
/otkazi — Otkaži termin
```

Čisto i ne zbunjuje klijente gomilom komandi koje ih se ne tiču.

## Tokovi

### Vlasnik (prema Telegram ID iz config-a)
| Komanda | Opis |
|---------|------|
| `/start` | Prikaz informacija o firmi i uslugama |
| `/termini` | Pregled zakazanih termina |
| `/otkazi <id>` | Otkaži termin (šalje notifikaciju klijentu) |
| `/statistika` | Pregled broja klijenata i termina |
| `/dodaj_usluga <naziv> <trajanje> <cena>` | Dodaje novu uslugu u ponudu |
| `/obrisi_usluga <naziv>` | Uklanja uslugu iz ponude |
| `/neostvareni_zahtevi` | Pregled šta su klijenti tražili a nema |
| `/obavesti_klijente <usluga>` | Ručno šalje notifikaciju svima koji su pitali za tu uslugu |
| `/klijent <telegram_id>` | Pregled istorije klijenta |
| `/klijent_pretraga <ime>` | Pretraga klijenata po imenu |
| `/moji_klijenti` | Pregled svih klijenata |
| `/mesecni_izvestaj [mesec]` | Mesečni izveštaj o poslovanju |
| `/blokiraj <telegram_id>` | Blokira klijenta da zakazuje termine |
| `/odblokiraj <telegram_id>` | Uklanja blokadu klijentu |
| `/lista_blokiranih` | Pregled svih blokiranih klijenata |

*Raspored i usluge se ne podešavaju kroz chat — unapred su definisani u config-u ili bazi.*
*/dodaj_usluga i /obrisi_usluga su jedine izmene ponude kroz chat — ne menjaju radno vreme ni konfiguraciju.*

## Postupanje sa neponuđenim uslugama

Klijent može da pita za uslugu koju bot ne nudi. Sistem ima **tri koraka**:

### 1. Detekcija i odgovor klijentu
Bot prepoznaje da klijent traži nešto van ponude (slobodan tekst, ne poklapa se sa postojećim uslugama).

**Bot odgovara klijentu:**
> "Trenutno ne nudimo [usluga]. Hvala na interesovanju — obavestićemo vas ako se nešto promeni."

Bez ponude "nečeg sličnog", bez "konsultativnog termina", bez pokušaja mapiranja. Ako nije u ponudi — ne može da se zakaže.

### 2. Logovanje i izveštaj vlasniku
Bot beleži svaki takav upit u tabelu `UnmetDemand`:
- Šta je klijent tražio (raw text)
- Datum i vreme
- Opcioni kontakt klijenta

**Na dnevnom nivou**, bot vlasniku šalje:
> "Ove nedelje 3 klijenta su pitala za masažu."
> "2 klijenta su tražila subotnje termine (ne radite subotom)."

### 3. Proširenje ponude — vlasnik odobrava
Ako vlasnik odluči da doda novu uslugu, **bot ima kapacitet da sam proširi ponudu**:

1. Vlasnik kaže botu: `/dodaj_usluga Masaža 60 1500`
2. Bot dodaje uslugu u bazu (Service tabela)
3. Bot automatski obaveštava sve klijente koji su pitali za tu uslugu:
   > "Dobra vest! Salon Ana sada nudi masažu. Zakažite termin → [link]"
4. Bot u sledećem dnevnom izveštaju javlja **Father Bot-u**:
   > "Dodata nova usluga: Masaža (60min, 1500 RSD)"

**Father Bot evidentira** proširenje u svojoj bazi i može da analizira:
- Koje usluge su najčešće dodavane
- Koje delatnosti imaju najviše neponuđenih zahteva
- Predlog: "Primetio sam da 3 tvoja child bota imaju zahtev za masažom — možda da uvedeš kao opciju?"

### Data model — neponuđene usluge

```
UnmetDemand (neponuđeni zahtev)
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - client_message: str (šta je klijent napisao)
  - detected_service: str (botov pokušaj prepoznavanja, npr. "masaža")
  - client_name: str (opciono)
  - client_telegram_id: int (opciono, za notifikaciju)
  - created_at: datetime
  - notified_at: datetime (kada je klijent obavešten o novoj usluzi, NULL ako nije)
```

### Proširenje — komande za vlasnika

| Komanda | Opis |
|---------|------|
| `/dodaj_usluga <naziv> <trajanje> <cena>` | Dodaje novu uslugu u ponudu |
| `/obrisi_usluga <naziv>` | Uklanja uslugu iz ponude |
| `/neostvareni_zahtevi` | Pregled šta su klijenti tražili a nema |
| `/obavesti_klijente <usluga>` | Ručno šalje notifikaciju svima koji su pitali za tu uslugu |

Ovo su jedine izmene ponude kroz chat — samo dodavanje/uklanjanje usluga, bez menjanja radnog vremena ili konfiguracije.

### Father Bot obaveštavanje
U dnevnom izveštaju, child bot uključuje:
```
{
  "new_services": ["Masaža (60min, 1500 RSD)"],
  "unmet_demands": [
    {"service": "masaža", "count": 3},
    {"service": "subota", "count": 2}
  ]
}
```

Father Bot čuva istoriju proširenja i može da ti (vlasniku sistema) predloži:
- "Child bot 'Salon Ana' je dodao masažu — ostali frizeri možda imaju isti zahtev?"

## Template sistem — delatnosti sa unapred definisanim parametrima

Umesto da svaki vlasnik definiše sve parametre od nule, uvodimo template-e po delatnostima.

### Struktura

```
child_bot/templates/
├── frizer.toml
├── zubar.toml
├── advokat.toml
├── automehanicar.toml
├── masaza.toml
├── konsultant.toml
├── instruktor.toml
├── kucni_majstor.toml
└── generic.toml  # podrazumevani
```

### Kreiranje bota po template-u

```bash
./scripts/create_bot.sh "Salon Ana" --template frizer --token "123:ABC" --owner 5718409587
```

### Template format

```toml
# frizer.toml
name = "Frizer"

[defaults]
booking_type = "fixed"
buffer_min = 10
cancel_deadline_min = 120
max_per_day = 12
location_type = "fixed"
show_price = true
collect_phone = "optional"
extra_questions = []
recurring_enabled = false
booking_horizon_weeks = 4     # maksimalno 4 nedelje unapred

[features]
multi_user = false            # podrazumevano isključeno, vlasnik uključuje
online_payment = false
reschedule_allowed = false
recurring = false

[reminders]
enabled = true
remind_at = ["24h", "2h"]
```

```toml
# zubar.toml
name = "Zubar"

[defaults]
booking_type = "fixed"
buffer_min = 15
cancel_deadline_min = 240     # 4h pre termina
max_per_day = 8
location_type = "fixed"
show_price = true
collect_phone = "true"
extra_questions = ["Razlog posete?"]
recurring_enabled = true
booking_horizon_weeks = 12

[features]
multi_user = true             # često više doktora
online_payment = true
reschedule_allowed = false
recurring = true

[reminders]
enabled = true
remind_at = ["48h", "24h", "2h"]
```

### Godfather i template-ovi

- Godfather čuva **master kopiju** svih template-ova
- Kada ažuriraš template (npr. dodaš novi feature), Godfather propagira na sve Father-e
- Svaki Father proverava da li njegovi child botovi treba da dobiju update
- **Ti odobravaš, Godfather izvršava**

### Predlog na osnovu delatnosti

Kada se kreira child bot bez template-a (generic), Godfather može da predloži:
> "Primetio sam da 'Salon Ana' ima booking_type=fixed, buffer=10min, cene po usluzi — ovo odgovara frizer template-u. Želiš li da ga primenim?"

## Samodetekcija ograničenja — child bot predlaže proširenje Father Bot-u

Child bot ne čeka samo klijentske zahteve. On **samostalno detektuje** kada njegove mogućnosti nisu dovoljne i predlaže Father Bot-u da se sistem proširi.

### Primeri

| Scenario | Šta bot detektuje | Šalje ocu |
|----------|------------------|-----------|
| Klijent traži grupno zakazivanje ("termin za 3 osobe") | "Klijenti pokušavaju da zakažu grupu — nemam tu opciju" | "Feature request: group_booking" |
| Klijent traži podsetnik ("podseti me dan pre") | "Nudim samo .ics, klijent želi i automatski podsetnik" | "Feature request: reminders" |
| Više klijenata pita za online plaćanje | "payment se ponavlja u porukama" | "Feature request: online_payment" |
| Klijent traži da promeni termin | "Ne podržavam izmenu termina kroz chat — samo otkazivanje" | "Feature request: reschedule" |
| Vlasnik često ručno menja radno vreme | "Vlasnik često pita za promenu rasporeda — možda treba podrška" | "Feature request: schedule_change" |

### Kako funkcioniše

1. **Detekcija** — bot analizira klijentove poruke koje ne pripadaju nijednom postojećem flow-u
2. **Klasifikacija** — bot pokušava da prepozna o kom feature-u se radi (group_booking, reminders, payment...)
3. **Logovanje** — čuva u posebnoj tabeli `FeatureRequest`
4. **Slanje ocu** — u dnevnom izveštaju prosleđuje predloge za proširenje

```
FeatureRequest (predlog za proširenje)         ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - feature_key: str (npr. "group_booking")
  - description: str (botov opis)
  - trigger_message: str (šta je klijent napisao)
  - frequency: int (koliko puta se pojavilo)
  - created_at: datetime
  - last_seen_at: datetime
```

### Izveštaj ocu — format

```json
{
  "new_services": ["Masaža (60min, 1500 RSD)"],
  "unmet_demands": [
    {"service": "masaža", "count": 3}
  ],
  "feature_requests": [          ← NOVO
    {
      "feature": "group_booking",
      "description": "Klijenti pokušavaju da zakažu termin za više osoba",
      "frequency": 5
    },
    {
      "feature": "reminders",
      "description": "Klijenti traže podsetnik dan pre termina",
      "frequency": 3
    }
  ]
}
```

### Father Bot reaguje

- Evidentira zahtev u `FeatureRequestLog`
- Kada prikupi dovoljno podataka, tebi predlaže:
  > "3 child bota su prijavila potrebu za group_booking. Želiš li da dodaš tu funkcionalnost?"
- Ako ti odobriš, Father Bot razvija feature i prosleđuje ga child botovima (Faza 5)

### Data model — Godfather baza (PostgreSQL — šema)

```
Šema: godfather

FeatureRequestLog (zahtevi za proširenje)      ← NOVO
  - id: int (PK)
  - bot_id: int (FK → BotRegistry)
  - feature_key: str (npr. "group_booking")
  - description: str
  - frequency: int
  - first_reported: datetime
  - last_reported: datetime
  - status: str (pending / approved / rejected / implemented)
```

## Univerzalni sistem — podrška za sve uslužne delatnosti
Sistem mora biti generički da podrži **bilo koju uslužnu delatnost**: frizer, advokat, servis, konsultant, doktor, instruktor, masaža, beauty salon...

### Parametri koji se definišu po botu (u config-u)

| Parametar | Opis | Primeri |
|-----------|------|---------|
| `booking_type` | Kako se zakazuje termin | `fixed` (fiksno trajanje) ili `open` (otvoreno) |
| `default_duration` | Podrazumevano trajanje termina (min) | `60` |
| `buffer_min` | Pauza između termina (min) | `15` (ili `0`) |
| `max_per_day` | Maksimalan broj termina dnevno | `10` (ili bez limita) |
| `location_type` | Gde se održava usluga | `fixed` (lokal), `field` (terenski), `both` (oboje), `online` |
| `show_price` | Da li prikazivati cenu klijentu | `true` / `false` |
| `collect_phone` | Da li tražiti telefon klijenta | `true` (obavezno) / `false` (opciono) / `no` (ne traži) |
| `extra_questions` | Dodatna pitanja pri zakazivanju | `["Opis problema?", "Marka vozila?"]` |
| `categories` | Kategorije usluga | `["Savetovanje", "Sastanak"]` |
| `reminders_enabled` | Da li bot šalje podsetnike | `true` / `false` |
| `remind_at` | Kada slati podsetnik (pre termina) | `["24h", "2h"]` |
| `cancel_deadline_min` | Rok za otkazivanje (min pre termina) | `120` (2h) |
| `booking_horizon_weeks` | Koliko unapred klijent sme da zakazuje | `4` (ili `0` = bez limita) |
| `multi_user` | Da li ima zaposlenih | `true` / `false` |
| `recurring_enabled` | Da li su ponavljajući termini uključeni | `true` / `false` |
| `reschedule_allowed` | Da li klijent može da menja termin | `true` / `false` |
| `online_payment` | Da li je online plaćanje dostupno | `true` / `false` |

### Tipovi termina
- **fixed** — svaka usluga ima fiksno trajanje (npr. šišanje 30min, farbanje 90min)
  - Bot deli dan u slotove i nudi samo slobodne
- **open** — klijent dolazi kad stigne, nema fiksnih slotova (npr. automehaničar)
  - Bot samo vodi redosled i beleži "dolazim u X" bez garancije tačnog vremena
  - I dalje šalje .ics kao podsetnik

### Ponašanje po tipu usluge (primeri)

| Delatnost | booking_type | Trajanje | Buffer | Lokacija | Napomena |
|-----------|-------------|----------|--------|----------|----------|
| Frizer | fixed | 30-90min | 10min | fixed | Cene po usluzi |
| Advokat | fixed | 60min | 15min | fixed | Opis problema obavezan |
| Automehaničar | open | — | 0min | fixed | "Donesite auto u 10h" |
| Masaža | fixed | 60min | 15min | fixed | Opcija "muški/ženski terapeut" |
| Konsultant | fixed | 30min | 5min | online | Link za Zoom |
| Kućni majstor | open | — | 15min | field | Adresa klijenta |
| Instruktor vožnje | fixed | 45min | 10min | field | Polazak sa parkinga |

### Data model — proširenje

```
Service (usluga)
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - name: str
  - description: str (opciono)
  - duration_min: int
  - price: float (opciono)
  - category: str (za grupisanje)
  - booking_type: str (fixed / open)  ← NOVO

Appointment (termin)
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - service_id: int (FK → Service)
  - client_name: str
  - client_phone: str (opciono)
  - client_telegram_id: int (opciono)
  - start_time: datetime
  - end_time: datetime (NULL za open booking)
  - status: str (confirmed / cancelled)
  - ics_path: str
  - created_at: datetime
  - extra_data: text (JSON - odgovori na extra_questions)  ← NOVO
  - location: str (adresa za field servis)  ← NOVO
```

### Config fajl — struktura

```toml
[bot]
token = "123456:ABC..."
owner_id = 5718409587

[business]
name = "Frizerski Salon Ana"
timezone = "Europe/Belgrade"
language = "sr"
booking_type = "fixed"
buffer_min = 10
max_per_day = 12
location_type = "fixed"
location_address = "Kneza Miloša 10, Beograd"
show_price = true
collect_phone = "optional"
extra_questions = []
cancel_deadline_min = 120
booking_horizon_weeks = 4
multi_user = false
recurring_enabled = false
reschedule_allowed = false
online_payment = false

[locations]                                    # ← NOVO — više lokacija
"Centar" = { address = "Kneza Miloša 10, Beograd" }
"Novi Beograd" = { address = "Bulevar Mihajla Pupina 5, Beograd" }

[reminders]
enabled = true
remind_at = ["24h", "2h"]

[services.fixed]
"Šišanje" = { duration = 30, price = 800 }
"Farbanje" = { duration = 90, price = 2500 }
"Pranje" = { duration = 20, price = 500 }

[services.open]
"Dolazak majstora" = { description = "Pregled i popravka na licu mesta" }

[schedule]
monday = "09:00-17:00"
tuesday = "09:00-17:00"
wednesday = "09:00-17:00"
thursday = "09:00-15:00"
friday = "09:00-17:00"
saturday = "closed"
sunday = "closed"
```

### Bot upravlja rasporedom
- **Bot je taj koji vodi računa o rasporedu** — ne vlasnik kroz chat komande
- Vlasnik samo jednom definiše radno vreme i usluge (unapred, prilikom kreiranja bota)
- Bot automatski:
  - Izračunava slobodne slotove na osnovu rasporeda i već zakazanih termina
  - Sprečava duplo zakazivanje (conflict detection)
  - Registruje termin i za vlasnika i za klijenta
  - Generiše i šalje .ics fajl obema stranama
  - Vodi evidenciju o svim terminima
- **Vlasnik ne menja raspored kroz chat** — za izmenu se kreira novi config ili novi bot

### Klijent (bilo ko)
1. `/start` → "Dobrodošli u [ime firme]. Želite da zakažete termin?"
2. Bira uslugu → Bira datum → Bira slobodan vremenski slot
3. Unosi ime i opciono telefon
4. Potvrđuje termin
5. Prima .ics fajl + poruku sa potvrdom i **jedinstvenim kodom za otkazivanje**
6. Vlasnik dobija .ics + notifikaciju

### Klijent — otkazivanje termina

Klijent može da otkaže svoj termin na **dva načina**:

| Metoda | Kako radi | Uslov |
|--------|-----------|-------|
| **Preko Telegrama** | Klijent pošalje `/otkazi` botu, bot prikaže njegove termine, klijent izabere koji otkazuje | Klijent je rezervisao preko Telegrama (client_telegram_id postoji) |
| **Preko koda za otkazivanje** | Klijent pošalje `/otkazi <kod>` gde je kod jedinstveni identifikator koji je dobio u poruci potvrde | Uvek radi (čak i ako nema Telegram ID) |

**Flow za Telegram klijente:**
1. Klijent: `/otkazi`
2. Bot: "Vaši termini: [1] Šišanje 15.07. u 10h — pritisnite za otkazivanje"
3. Klijent izabere termin
4. Bot: "Termin otkazan. Vlasnik je obavešten."
5. Vlasnik dobija notifikaciju: "Klijent [ime] je otkazao termin: Šišanje 15.07. u 10h"

**Flow za klijente bez Telegrama (samo telefon):**
1. Klijent šalje `/otkazi ABC123` (kod iz potvrde)
2. Bot potvrđuje: "Želite da otkažete termin Šišanje 15.07. u 10h? (da/ne)"
3. Klijent potvrdi
4. Termin otkazan

**Data model — Appointment izmena:**
```
Appointment (termin)
  - ...
  - cancellation_code: str (unique, generisan pri kreiranju)  ← NOVO
```

**Ograničenja:**
- Klijent može otkazati samo svoje termine (identifikacija preko Telegram ID ili koda)
- Klijent **ne može** da menja termin — samo otkazuje (ponovo zakazuje ako želi)
- Vlasnik određuje rok za otkazivanje (opciono, npr. "najkasnije 2h pre termina")

## Blokada klijenata

Vlasnik može da blokira klijenta koji ne poštuje obaveze (nedolazak, kašnjenje, otkazivanje u poslednjem trenutku...).

### Kako funkcioniše

1. **Blokiranje** — vlasnik pošalje `/blokiraj <telegram_id>` (ili ručno doda u bazu za klijente bez Telegrama)
2. **Provera pri zakazivanju** — pre nego što klijent uopšte krene u proces zakazivanja, bot proverava da li je blokiran
3. **Odgovor blokiranom klijentu:**
   > "Nažalost, trenutno nismo u mogućnosti da primimo vašu rezervaciju. Molimo vas da kontaktirate vlasnika direktno."
4. **Obaveštavanje vlasnika** — bot beleži svaki pokušaj blokiranog klijenta da zakaže termin

### Data model

```
Blacklist (blokirani klijenti)                ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - client_telegram_id: int (opciono, NULL ako nema Telegram)
  - client_name: str (opciono)
  - client_phone: str (opciono)
  - reason: str (razlog blokade, npr. "nedolazak 3 puta")
  - blocked_at: datetime
  - unblocked_at: datetime (NULL dok traje blokada)
  - attempts_after_block: int (broj pokušaja zakazivanja nakon blokade)
```

### Komande za vlasnika

| Komanda | Opis |
|---------|------|
| `/blokiraj <telegram_id> [razlog]` | Blokira klijenta |
| `/odblokiraj <telegram_id>` | Uklanja blokadu |
| `/lista_blokiranih` | Pregled svih blokiranih (sa razlogom i brojem pokušaja) |

### Obaveštavanje Father Bot-a

U dnevnom izveštaju child bot šalje:
```json
{
  "blocked_clients": {
    "total_blocked": 2,
    "new_blocks": 1,
    "attempts_after_block": 3
  }
}
```

Father Bot analizira:
- "Child bot 'Salon Ana' ima 2 blokirana klijenta — jedan je pokušao 3 puta da zakaže uprkos blokadi"

## Praznici i izuzeci — privremene izmene rasporeda

Vlasnik mora moći da označi izuzetke u radnom vremenu bez menjanja osnovnog config-a.

### Primeri

| Situacija | Kako vlasnik to radi |
|-----------|---------------------|
| "Ne radim 15.08. (Državni praznik)" | `/neradni_dan 2026-08-15` |
| "Bolovanje — ne radim 3 dana" | `/neradni_period 2026-07-20 2026-07-22` |
| "Radim subotu samo ovog vikenda" | `/radni_dan 2026-07-26 10:00 15:00` |
| "Danas radim kraće" | `/izmeni_dan 2026-07-19 08:00 13:00` |

### Kako funkcioniše

1. Vlasnik šalje komandu za izuzetak
2. Bot čuva u tabeli `ScheduleOverride`
3. Pri izračunavanju slobodnih termina, bot prvo proverava `ScheduleOverride` pa tek onda osnovni `Schedule`
4. Izuzetak može biti: ne radi / radi vanredno / radi kraće

### Data model

```
ScheduleOverride (izuzeci rasporeda)          ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - date: date (konkretan datum)
  - type: str ("closed" / "working" / "shortened")
  - start_time: time (NULL ako je closed)
  - end_time: time (NULL ako je closed)
  - reason: str (opciono, "praznik", "bolovanje"...)
  - created_at: datetime
```

### Komande za vlasnika

| Komanda | Opis |
|---------|------|
| `/neradni_dan <datum>` | Obeležava dan kao neradni |
| `/neradni_period <od> <do>` | Obeležava period kao neradni |
| `/radni_dan <datum> <od> <do>` | Dodaje vanredni radni dan |
| `/izmeni_dan <datum> <od> <do>` | Menja radno vreme za konkretan dan |
| `/raspored_override` | Pregled svih izuzetaka |

### Ograničenja
- Izuzetak važi samo za jedan datum (ne ponavlja se)
- Ne može biti u prošlosti (bot odbija)
- Ako klijent već ima termin na dan koji postaje neradni, bot obaveštava vlasnika:
  > "Imate 2 termina zakazana za 15.08. — preneo sam ih na sledeći radni dan."

## Podsetnici — automatsko obaveštavanje klijenata

Bot može automatski da podseti klijenta pred termin. Ovo smanjuje nedolaske (no-show).

### Kako funkcioniše

1. **Podešavanje** — vlasnik definiše u config-u (ili kroz chat) kada i kako bot podseća
2. **Slanje** — bot proverava svakih N minuta da li ima termina za koje treba poslati podsetnik
3. **Sadržaj** — poruka sadrži uslugu, vreme, lokaciju i kod za otkazivanje

### Config parametri

```toml
[reminders]
enabled = true
remind_at = ["24h", "2h"]        # Kada šalje podsetnik (pre termina)
channel = "telegram"              # telegram / both (telegram + ako nema Telegram, ništa)
cancel_if_no_telegram = false     # Ako klijent nema Telegram, ne šalje ništa
```

### Ponašanje

| Klijent ima Telegram | Klijent nema Telegram |
|---------------------|----------------------|
| Šalje podsetnik na Telegram | Ne šalje ništa (nema kanala) |
| Poruka sadrži: "Podsetnik: Šišanje sutra u 10h. Kod za otkaz: ABC123" | — |

### Flow podsetnika

1. Bot skenira Appointment koji počinju za 24h i 2h (ili po config-u)
2. Za svaki termin proverava da li je podsetnik već poslat (`reminder_sent_at`)
3. Ako nije, šalje poruku i beleži vreme slanja
4. Ako klijent otkaže, podsetnik se ne šalje

### Data model — Appointment izmena

```
Appointment (termin)
  - ...
  - reminder_sent_at: datetime (NULL dok se ne pošalje)  ← NOVO
```

### Father Bot analiza
- "Koliko klijenata nije dobilo podsetnik (nemaju Telegram)"
- "Da li podsetnici smanjuju nedolaske?"

## Multi-user — zaposleni sa sopstvenim rasporedom

Vlasnik može da doda zaposlene koji imaju sopstveni raspored i usluge. Klijent bira kod koga želi da zakaže termin.

### Kako funkcioniše

1. **Vlasnik dodaje zaposlenog:**
   > `/dodaj_zaposlenog Milena @milena_tg`
   > Bot: "Milena dodata. Pošalji joj raspored (npr. pon-čet 09-17) ili koristi glavni raspored."
2. **Zaposleni može imati:**
   - Sopstveni raspored (ako vlasnik definiše)
   - Ili koristi glavni raspored firme (podrazumevano)
   - Opciono: sopstvene usluge (npr. "Milena ne radi farbanje")
3. **Klijent pri zakazivanju:**
   - Ako ima 1+ zaposlenih → bot pita: "Želite da zakažete kod? (Marko / Milena / Bilo ko)"
   - Ako "Bilo ko" → bot dodeljuje prvom slobodnom
   - Ako nema zaposlenih → klijent ne vidi izbor (single-user režim)
4. **Zaposleni dobija notifikaciju:**
   > "Imate novi termin: Šišanje — Petar Petrović, 15.07. u 10h"
5. **Zaposleni nema pristup vlasničkim komandama** — samo vidi svoje termine

### Data model

```
Employee (zaposleni)                            ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - name: str
  - telegram_id: int (opciono)
  - phone: str (opciono)
  - active: bool
  - use_owner_schedule: bool (true = koristi glavni raspored)
  - created_at: datetime

EmployeeSchedule (raspored zaposlenog)          ← NOVO
  - id: int (PK)
  - employee_id: int (FK → Employee)
  - day: int (0=ponedeljak ... 6=nedelja)
  - start_time: time
  - end_time: time

EmployeeService (usluge koje zaposleni pruža)   ← NOVO
  - id: int (PK)
  - employee_id: int (FK → Employee)
  - service_id: int (FK → Service)
  # Ako prazno → zaposleni radi sve usluge

Appointment (termin)
  - ...
  - employee_id: int (FK → Employee, NULL ako single-user) ← IZMENA
```

### Komande za vlasnika

| Komanda | Opis |
|---------|------|
| `/dodaj_zaposlenog <ime> [@telegram]` | Dodaje zaposlenog |
| `/ukloni_zaposlenog <id>` | Uklanja zaposlenog |
| `/lista_zaposlenih` | Pregled svih zaposlenih |
| `/raspored_zaposlenog <id>` | Pregled/podešavanje rasporeda zaposlenog |

### Ograničenja
- Ako vlasnik ne doda nijednog zaposlenog → single-user režim (klijent ne vidi izbor)
- Zaposleni ne može da blokira klijente, dodaje usluge, menja config
- Zaposleni vidi samo svoje termine (ne i termine drugih zaposlenih)

## Istorija klijenata — vlasnik vidi kompletnu sliku

Vlasnik može da vidi istoriju svakog klijenta pre nego što donese odluku (blokada, lojalnost, itd.).

### Komande za vlasnika

| Komanda | Opis |
|---------|------|
| `/klijent <telegram_id>` | Pregled istorije klijenta |
| `/klijent_pretraga <ime>` | Pretraga klijenata po imenu |
| `/moji_klijenti` | Lista svih klijenata (sa brojem dolazaka) |

### Izgled istorije klijenta

```
Klijent: Marko Marković
Telegram: @marko_m
Telefon: +381 6X XXX XXXX

Termini:
  1. Šišanje — 10.07.2026. 10:00 ✅ došao
  2. Farbanje — 12.07.2026. 14:00 ❌ nije došao
  3. Šišanje — 15.07.2026. 11:00 ✅ došao

Ukupno: 3 termina | 2 dolaska | 1 nedolazak (33%)
Potrošeno: 4.100 RSD
Status: aktivan
```

### Data model

```
ClientHistory (istorija klijenta)             ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - client_telegram_id: int (opciono)
  - client_name: str
  - client_phone: str (opciono)
  - total_visits: int
  - total_no_shows: int
  - total_cancelled: int
  - total_spent: float
  - first_visit: datetime
  - last_visit: datetime
  - notes: str (opciono, vlasnikove beleške)
```

**Napomena:** `ClientHistory` se ne vodi kao posebna tabela — računa se iz `Appointment` podataka (ili cache-uje radi brzine). Vlasnik ne unosi podatke ručno, bot sve izračunava automatski.

### Ponašanje
- Bot automatski markira termin kao "no-show" ako klijent nije došao, a nije otkazao
- Vlasnik može ručno da označi: `/oznaci_dolasci <id> no-show` (ako klijent nije došao)
- Ovo utiče na statistiku klijenta i može biti osnova za blokadu

## Onboarding — kako vlasnik dobija svog bota

### Proces

1. **Ti kreiraš bota** preko @BotFather na Telegramu → dobijaš token
2. **Popunjavaš template** (ili biraš delatnost):
   ```bash
   ./scripts/create_bot.sh "Salon Ana" --template frizer --token "123:ABC" --owner 5718409587
   ```
3. **Skripta automatski:**
   - Kreira config.toml sa tokenom i template parametrima
   - Inicijalizuje SQLite bazu
   - Pokreće child bota (ili dodaje u systemd)
   - Registruje bota kod Father Bot-a (ili direktno kod Godfather-a ako postoji)
4. **Vlasnik dobija poruku:**
   > "Vaš bot @salon_ana_bot je spreman! Pošaljite /start da podesite usluge i raspored."
5. **Vlasnik testira:**
   - Šalje `/start` → vidi meni
   - Bot ga prepoznaje po Telegram ID → vlasničke komande su aktivne
   - Vlasnik podešava usluge: `/dodaj_usluga Šišanje 30 800`
   - Vlasnik podešava raspored kroz komande za izuzetke ili config
6. **Ti si tu za podršku** — pratiš prvih par dana kroz Father/Godfather dashboard

### Delivery opcije

| Opcija | Kako |
|--------|------|
| **Vlasnik ima Telegram** | Pošalješ mu link @ime_bota, on otvori i bot ga prepozna po Telegram ID |
| **Vlasnik nema Telegram** | (retko) Instalira Telegram, dodaš ga u sistem |
| **Promocija bota** | Vlasnik šalje link @ime_bota svojim klijentima |

### Data model — registracija

```
BotDeployment (istorija deploy-a)              ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner ili BotRegistry)
  - bot_token: str
  - template_used: str (npr. "frizer")
  - deployed_at: datetime
  - deployed_by: int (tvoj Telegram ID)
  - status: str ("pending" / "active" / "error")
  - notes: str (opciono)
```

## Data Model

### Child Bot Baza (PostgreSQL — šema po botu)

Svaki child bot ima sopstvenu PostgreSQL šemu (npr. `child_bot_1`, `child_bot_2`, ...). Sve šeme su na istom serveru, ista baza, ista lozinka — samo različita `schema` u SQLAlchemy connection string-u.

```
Owner (vlasnik)
  - telegram_id: int (PK)
  - business_name: str
  - timezone: str (npr. "Europe/Belgrade")
  - language: str (npr. "sr")

Service (usluga)
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - name: str
  - description: str (opciono)
  - duration_min: int
  - price: float (opciono)
  - category: str (opciono, za grupisanje usluga)
  - booking_type: str (fixed / open)        ← NOVO
  - added_at: datetime                      ← NOVO (datum dodavanja usluge)

Schedule (raspored)
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - day: int (0=ponedeljak ... 6=nedelja)
  - start_time: time
  - end_time: time

ScheduleOverride (izuzeci rasporeda)          ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - date: date
  - type: str ("closed" / "working" / "shortened")
  - start_time: time (NULL ako closed)
  - end_time: time (NULL ako closed)
  - reason: str (opciono)
  - created_at: datetime

Appointment (termin)
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - service_id: int (FK → Service)
  - client_name: str
  - client_phone: str (opciono)
  - client_telegram_id: int (opciono, za notifikacije)
  - start_time: datetime
  - end_time: datetime (NULL za open booking)   ← NOVO
  - status: str (confirmed / cancelled / no_show) ← IZMENJENO (dodato no_show)
  - cancellation_code: str (unique, 8 karaktera) ← NOVO
  - ics_path: str (putanja do .ics fajla)
  - created_at: datetime
  - reminder_sent_at: datetime (NULL dok se ne pošalje) ← NOVO
  - extra_data: text (JSON)                     ← NOVO
  - location: str (opciono)                     ← NOVO

UnmetDemand (neponuđeni zahtev)             ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - client_message: str
  - detected_service: str (botova procena)
  - client_name: str (opciono)
  - client_telegram_id: int (opciono)
  - created_at: datetime
  - notified_at: datetime (NULL dok se ne doda usluga)

Blacklist (blokirani klijenti)                ← NOVO
  - id: int (PK)
  - owner_id: int (FK → Owner)
  - client_telegram_id: int (opciono)
  - client_name: str (opciono)
  - client_phone: str (opciono)
  - reason: str
  - blocked_at: datetime
  - unblocked_at: datetime (NULL dok traje blokada)
  - attempts_after_block: int
```

### Father Bot Baza (PostgreSQL — šema)

```
Šema: father
BotRegistry (registar child botova)
  - id: int (PK)
  - bot_token: str (unique)
  - business_name: str
  - owner_telegram_id: int
  - status: str (active / inactive / error)
  - created_at: datetime
  - last_report_at: datetime

DailyReport (dnevni izveštaj child bota)
  - id: int (PK)
  - bot_id: int (FK → BotRegistry)
  - report_date: date
  - total_clients: int
  - new_clients_today: int
  - total_appointments: int
  - appointments_today: int
  - cancelled_today: int
  - client_requests: text (JSON - šta su korisnici tražili)
  - insights: text (JSON - botovi predlozi/zapažanja)
  - db_backup_path: str (putanja do backup baze)

AnalyticsAggregate (agregirana analitika)
  - id: int (PK)
  - bot_id: int (FK → BotRegistry)
  - period: str (daily / weekly / monthly)
  - period_start: date
  - period_end: date
  - data: text (JSON - agregirani podaci)

ExtensionLog (istorija proširenja)           ← NOVO
  - id: int (PK)
  - bot_id: int (FK → BotRegistry)
  - service_name: str
  - duration_min: int
  - price: float (opciono)
  - added_at: datetime
  - source: str ("owner" / "father")
  - note: str (opciono)
```

## Plan razvoja (faze)

### Faza 1 — Child Bot Engine
- [x] Struktura projekta i fajlova
- [x] SQLite baza i modeli (child bot) — Owner, Service, Schedule, ScheduleOverride
- [x] Bot engine sa osnovnim komandama
- [x] Prepoznavanje vlasnika (po Telegram ID)
- [x] Definisanje usluga i rasporeda (unapred, ne kroz chat)
- [x] Blacklist model i provera pri zakazivanju

**Cross-platform .ics:** Android i iOS različito tretiraju .ics fajlove u Telegramu.
- **Android** → Telegram nudi otvaranje u Google Calendar → radi glatko
- **iOS** → .ics se često ne otvara direktno, ili prikaže "maybe" umesto "confirmed"

**Strategija za maksimalnu kompatibilnost:**
1. `.ics` sa VEVENT, ORGANIZER (email), ATTENDEE (PARTSTAT=ACCEPTED), X-APPLE-* tagovima
2. Uvek uz .ics šaljemo i **tekstualni rezime** sa datumom, vremenom, lokacijom, imenom usluge
3. iOS fallback: poruka sa tekstom + link ka Google Calendar-u (format: `https://calendar.google.com/calendar/render?action=TEMPLATE&text=...`)
4. `VALARM` (podsetnik) radi na obe platforme
5. Testirati na oba OS-a pre puštanja u produkciju

- [x] Prikaz usluga i slobodnih termina (sa uvažavanjem ScheduleOverride)
- [x] Biranje datuma i vremenskog slota
- [x] Potvrda termina
- [x] Generisanje jedinstvenog cancellation_code
- [x] Slanje potvrde sa kodom za otkazivanje
- [x] Generisanje .ics fajla
- [x] Slanje .ics i klijentu i vlasniku
- [x] Klijentsko otkazivanje (/otkazi — preko Telegram ID i koda)
- [x] Provera cancel_deadline_min pre otkazivanja

### Faza 3 — Child Bot inteligencija
- [x] Logovanje korisničkih upita (UnmetDemand — šta traže van ponude)
- [x] Prepoznavanje usluge iz klijentovog slobodnog teksta (detected_service)
- [x] Odgovor klijentu: "ne nudimo, ali beležimo"
- [x] Komande za vlasnika: `/dodaj_usluga`, `/obrisi_usluga`, `/neostvareni_zahtevi`
- [ ] `/obavesti_klijente` — obaveštavanje klijenata kada se doda usluga
- [ ] Automatsko obaveštavanje klijenata kada se doda usluga koju su tražili
- [ ] FeatureRequest — samodetekcija ograničenja i slanje predloga Father Bot-u
- [x] Automatski podsetnici (reminders) — provera i slanje
- [x] Izračunavanje istorije klijenata (ClientHistory iz Appointment-a)
- [x] Komande: `/klijent`, `/moji_klijenti`, `/oznaci_dolazak`
- [ ] `/klijent_pretraga` — pretraga klijenata po imenu
- [x] Praćenje no-show i automatsko označavanje
- [x] Generisanje dnevnog izveštaja (statistika + uvidi + novousluge + unmet_demands + block_stats)
- [x] Backup baze (priprema za slanje ocu)

### Faza 4 — Father Bot
- [x] Father Bot engine (registar, analitika)
- [x] Prijem i analiza izveštaja od child botova
- [x] Dashboard/pregled svih botova
- [x] Backup sistem (čuvanje child baza)
- [x] Preuzimanje child bota (token takeover)
- [x] Automatsko slanje mesečnog izveštaja vlasnicima

### Faza 5 — Multi-user i template sistem
- [x] Template sistem — kreiranje template fajlova po delatnostima
- [x] Multi-user — Employee, EmployeeSchedule, EmployeeService modeli
- [x] Komande: `/dodaj_zaposlenog`, `/ukloni_zaposlenog`, `/lista_zaposlenih`
- [x] Komanda: `/raspored_zaposlenog`
- [x] Klijent bira zaposlenog pri zakazivanju
- [x] Više lokacija — klijent bira lokaciju
- [x] Booking horizon — vlasnik definiše koliko unapred
- [x] Smart guidance — bot vodi korisnika korak po korak za konfiguraciju i korišćenje
- [ ] Bulk import — vlasnik uploaduje CSV/JSON fajl za masovno dodavanje zaposlenih i rasporeda
- [ ] Recurring termini (opcioni, po template-u)
- [ ] Online plaćanje — placeholder
- [ ] Izmena termina od strane klijenta (opciono)
- [x] Deployment skripta (create_bot.sh)
- [x] Onboarding proces (delimično)
- [ ] Admin panel (ti vidiš sve botove i analitiku)

### Faza 6 — Godfather Bot (skaliranje)
- [ ] Godfather engine (globalni dashboard)
- [ ] Template management — master template-ovi i propagacija
- [ ] Feature propagation — Godfather → Father → Child
- [ ] Cross-Father analitika i predlozi
- [ ] Father Bot orkestracija (kreiranje, takeover)
- [x] PostgreSQL modeli (SystemReport, FeatureRequestLog)

## Arhitektura (predložena struktura)

```
moj_bot_sistem/
│
├── godfather_bot/             # Godfather Bot (globalna analitika + template management)
│   ├── bot.py                 # Engine + handleri
│   ├── models.py              # Modeli (FeatureRequestLog, TemplateVerzija, BotRegistry)
│   ├── config.toml            # Token + podešavanja
│   └── templates/             # Master template-ovi (propagiraju se na Father-e)
│       ├── frizer.toml
│       ├── zubar.toml
│       ├── advokat.toml
│       ├── automehanicar.toml
│       ├── masaza.toml
│       ├── konsultant.toml
│       ├── instruktor.toml
│       ├── kucni_majstor.toml
│       └── generic.toml
│
├── father_bot/                # Father Bot (analitika + backup + template proxy)
│   ├── bot.py                 # Engine + handleri
│   ├── models.py              # Modeli (BotRegistry, DailyReport, Analytics)
│   ├── config.toml            # Token + podešavanja
│   ├── templates/             # Lokalna kopija template-ova (od Godfather-a)
│   └── backups/               # Backup child baza
│
├── child_bot/                 # Child Bot engine (osnova za svakog bota)
│   ├── bot.py                 # Engine + handleri
│   ├── models.py              # Modeli (Owner, Service, Schedule, Appointment, Employee...)
│   ├── db.py                  # Baza operacije
│   ├── scheduler.py           # Logika rasporeda i slobodnih termina
│   ├── ics_utils.py           # .ics generisanje
│   ├── reporter.py            # Generiše dnevni izveštaj za oca
│   └── config.toml            # Token + vlasnikov ID
│
├── prevodi/                   # Zajednički prevodi
│   ├── sr.json
│   └── en.json
│
├── scripts/
│   ├── create_bot.sh          # Kreira novog child bota (sa --template opcijom)
│   ├── deploy_father.sh       # Kreira novog Father bota
│   └── run.sh                 # Pokreće odgovarajućeg bota
│
├── requirements.txt
└── README.md
```

## Napomene
- Projekat startuje u `ai-workspace/development/moj_bot_sistem/`
- Kada se razvije, prebacuje se u `moj-llm-framework/projects/moj_bot_sistem/`
- Sva dokumentacija i planovi ostaju u ovom fajlu
- Pre svake faze, konsultovati `pravila.md` i `framework-struktura.md`
- Raspored i usluge se definišu unapred, ne menjaju se kroz chat
- Moguće je dodavati nove kategorije usluga bez izmene osnovnog flow-a
- **Child bot je potpuno samostalan** — otac ne heartbeat-uje, ne restartuje, ne diše mu za vratom
- **Father Bot je analitički sloj** — prima dnevne izveštaje, daje tebi uvide, čuva backup
- **Father Bot preuzima samo kad child umre** — ima pristup tokenima za takeover
- **Baza podataka:** PostgreSQL (jedan server, šeme po botu). Deployment: `docker compose up -d postgres`

## Mesečni izveštaj za vlasnika bota

Pored dnevnih izveštaja (koje child bot šalje Father-u), vlasnik bota dobija **jednom mesečno** sumarni izveštaj o poslovanju.

### Format izveštaja

```
📊 MESEČNI IZVEŠTAJ — Salon Ana
Period: Jul 2026

📈 STATISTIKA
  Ukupno termina: 48
  Otkazano: 5 (10.4%)
  Nedolazaka: 2 (4.2%)
  Novih klijenata: 12
  Ukupno klijenata: 37

💰 PRIHOD
  Ostvareno: 38.400 RSD
  Prosek po terminu: 800 RSD
  Najprofitabilnija usluga: Farbanje (12 termina, 30.000 RSD)

🗓 NAJBUSNIJI DANI
  Pon: 10 termina
  Pet: 9 termina
  Sre: 8 termina

👤 NAJLOJALNIJI KLIJENTI
  Marko M. — 5 dolazaka
  Jelena K. — 4 dolaska

🚫 BLOKIRANI KLIJENTI
  Nenad P. — 2 nedolaska (blokiran 15.07.)

💡 PREDLOG
  Klijenti su pitali 3 puta za masažu — razmislite o dodavanju usluge.
  Subotom imate 2 zahteva — možda da otvorite subotom?
```

### Kada i kako se šalje
- **Prvog dana u mesecu** za prethodni mesec
- Šalje ga **Father Bot** vlasniku na Telegram (ne child bot)
- Ako vlasnik želi, može i ručno: `/mesecni_izvestaj 2026-07`
- Izveštaj se generiše iz dnevih reporta koje je child bot slao tokom meseca

### Data model

```
MonthlyReport (mesečni izveštaj)               ← NOVO
  - id: int (PK)
  - owner_telegram_id: int (FK → Owner)
  - bot_id: int (FK → BotRegistry)
  - year: int
  - month: int
  - total_appointments: int
  - cancelled: int
  - no_shows: int
  - new_clients: int
  - total_revenue: float
  - busiest_day: str (npr. "ponedeljak")
  - top_service: str
  - generated_at: datetime
  - sent_at: datetime (NULL dok se ne pošalje)
```

### Komande za vlasnika

| Komanda | Opis |
|---------|------|
| `/mesecni_izvestaj [mesec]` | Prikazuje mesečni izveštaj |
| `/statistika` | Pregled broja klijenata i termina (brzi pregled) |

### Father Bot uloga
- Father Bot čuva sve dnevne izveštaje i na kraju meseca ih agregira
- Ako ima Godfather-a → Father šalje Godfather-u koji generiše izveštaj
- Izveštaj se šalje automatski, vlasnik ne mora ništa da traži

## Sumarni izveštaj sistema — tebi (vlasniku sistema)

Pored pojedinačnih izveštaja za svakog vlasnika bota, dobijaš **sumarni izveštaj za sve botove** na nivou: mesec, kvartal, pola godine, godina.

### Ko generiše
- **Bez Godfather-a:** Father Bot generiše za svoje child botove
- **Sa Godfather-om:** Godfather agregira podatke sa svih Father-a

### Format izveštaja

```
📊 SISTEMSKI IZVEŠTAJ — Jul 2026

🏢 PREGLED SISTEMA
  Aktivnih botova: 15
  Novih botova u periodu: 2
  Ukupno child botova svih vremena: 18

📈 GLOBALNA STATISTIKA
  Ukupno termina: 327
  Otkazano: 38 (11.6%)
  Nedolazaka: 15 (4.6%)
  Ukupno klijenata: 241
  Novih klijenata: 67

💰 PRIHOD (svi botovi)
  Ostvareno: 284.500 RSD
  Prosek po botu: 18.967 RSD
  Najprofitabilniji bot: Salon Ana (38.400 RSD)

🏅 TOP 5 BOTOVA PO TERMINIMA
  1. Salon Ana — 48 termina
  2. Advokat Janković — 35 termina
  3. Petar Frizer — 31 termin
  4. Auto Servis — 28 termina
  5. Masaža San — 24 termina

📊 PO DELATNOSTIMA
  Frizeri (5 botova): 142 termina, 96.500 RSD
  Advokati (3 bota): 78 termina, 124.000 RSD
  Servisi (4 bota): 67 termina, 42.000 RSD
  Ostalo (3 bota): 40 termina, 22.000 RSD

📈 TRENDOVI (u odnosu na prethodni period)
  Termini: +12% 📈
  Novi klijenti: +8% 📈
  Otkazivanja: -3% 📉
  Nedolasci: +2% 📈

💡 PREDLOZI (na osnovu FeatureRequest-a)
  3 bota su prijavila potrebu za group_booking
  2 bota imaju zahteve za online_payment
  Frizer template: 12 botova koristi staru verziju (v1.2 → v1.3)

🔄 BOTOVI KOJI TREBAJU PAŽNJU
  ⚠️ Salon Lepota — 7 nedolazaka (30%!)
  ⚠️ Auto Servis — 20 dana bez ijednog termina
  ❌ Stari Majstor — nema izveštaj 5 dana (mogao je pasti)
```

### Periodika

| Period | Kada se šalje | Sadržaj |
|--------|--------------|---------|
| **Mesečno** | 1. u mesecu | Statistika, prihod, top botovi, trendovi |
| **Kvartalno** | 1. januar, april, jul, oktobar | Isto + poređenje sa prošlim kvartalom + template predlozi |
| **Polugodišnje** | 1. jul, 1. januar | Isto + dugoročni trendovi, preporuke za širenje |
| **Godišnje** | 1. januar | Kompletna godina + plan za sledeću + skaliranje (da li treba novi Father?) |

### Komande

| Komanda | Opis |
|---------|------|
| `/sistem_mesec [mesec]` | Mesečni sistemski izveštaj |
| `/sistem_kvartal [godina-kvartal]` | Kvartalni izveštaj |
| `/sistem_godina [godina]` | Godišnji izveštaj |

Ovo su komande za **tebe** (vlasnika sistema) na Godfather Bot-u (ili Father Bot-u ako nema Godfather-a).

### Data model — Godfather baza (PostgreSQL — šema)

```
Šema: godfather

SystemReport (sistemski izveštaj)              ← NOVO
  - id: int (PK)
  - period: str ("monthly" / "quarterly" / "half_yearly" / "yearly")
  - year: int
  - month: int (NULL za yearly)
  - quarter: int (NULL za monthly/yearly)
  - total_bots: int
  - new_bots: int
  - total_appointments: int
  - total_cancelled: int
  - total_no_shows: int
  - total_clients: int
  - total_revenue: float
  - top_bots: text (JSON — top 5 botova)
  - by_category: text (JSON — statistika po delatnostima)
  - trends: text (JSON — trendovi u odnosu na prethodni period)
  - generated_at: datetime
  - sent_at: datetime (NULL dok se ne pošalje)
```

### Kako funkcioniše

1. **Godfather/Father** na kraju perioda pokreće agregaciju
2. Uzima podatke iz `DailyReport` + `MonthlyReport` svih child botova
3. Generiše `SystemReport`
4. Šalje tebi na Telegram
5. Čuva za poređenje sa sledećim periodom (trendovi)

## Infrastruktura i skaliranje

### Komunikaciona arhitektura

Sistem ima **dva potpuno odvojena komunikaciona kanala**:

**Kanal 1 — Telegram API (spoljni):**
```
Telegram server ◄── polling ──► Child Bot
```
Svaki child bot vuče poruke od Telegram servera preko polling-a. Ovo je **jedina konekcija koja izlazi napolje** sa tvog računara.

**Kanal 2 — Bot → Bot (interni):**
```
Child Bot ── POST http://localhost:8001 ──► Father Bot
Father Bot ── POST http://localhost:8002 ──► Godfather
```
Sva interna komunikacija ide preko **HTTP REST API na localhost-u**. Nema interneta, nema SSL-a, nema tunela.

**Polling vs Webhook za Telegram API:**

| | Polling | Webhook |
|---|---|---|
| **Kompleksnost** | Niska — radi odmah | Srednja — treba SSL + javna adresa |
| **Kašnjenje** | 1-2s | Trenutno |
| **Home server** | ✅ Radi bez problema | Treba tunnel (ngrok/Cloudflare) |
| **Limit po botu** | Neograničeno | Neograničeno |
| **Preporuka** | ✅ Za start i srednji nivo | Za produkciju sa 100+ botova |

### Hardverske opcije po nivou skaliranja

| Nivo | Hardver | RAM | Cena | Max botova |
|------|---------|-----|------|------------|
| **Start** | Raspberry Pi 4 | 4GB | ~60€ | 20-30 botova |
| **Mali** | Mini PC N100 (Beelink, Minisforum) | 16GB | ~200€ | 80-100 botova |
| **Srednji** | Stari laptop + Linux | 16GB | ~0€ | 100-150 botova |
| **Veliki** | Mini PC (100 lokalno) + VPS (150 cloud) | 32GB | ~200€ + 5€/mes | 250+ botova |
| **Ozbiljno** | 2x VPS (Hetzner) | 16GB | ~20€/mes | 500+ botova |

### Procena resursa po botu (polling)

| Resurs | Po botu | 10 botova | 50 botova | 250 botova |
|--------|---------|-----------|-----------|------------|
| RAM | ~40 MB | 400 MB | 2 GB | 10 GB |
| CPU (idle) | < 1% | 2-5% | 10-15% | 30-50% |
| Disk (dan) | ~5 MB | 50 MB | 250 MB | 1.25 GB |
| TCP konekcije | 1 | 10 | 50 | 250 |

**Limit kućnog interneta:** Download nije problem (polling koristi zanemarljiv bandwidth). Upload je bitan samo ako šalješ .ics fajlove, slike ili koristiš webhook umesto polling-a. Sa 20/10 Mbps konekcijom možeš bez problema voditi 200+ botova.

### Arhitektura za 250+ botova — Worker Pool

Za više od 50 botova ne koristiš 250 zasebnih Python procesa. Koristiš **asyncio worker pool**:

```
┌───────────── SERVER ─────────────────────────┐
│                                                │
│  ┌────────────────────────────────────────┐    │
│  │  Worker Pool 1 (asyncio, 1 proces)     │    │
│  │  ├── Bot task 1                        │    │
│  │  ├── Bot task 2                        │    │
│  │  ├── ...                               │    │
│  │  └── Bot task 50     ← 50 botova po workeru │
│  └────────────────────────────────────────┘    │
│  ┌────────────────────────────────────────┐    │
│  │  Worker Pool 2 (asyncio, 1 proces)     │    │
│  │  └── Bot task 51-100                   │    │
│  └────────────────────────────────────────┘    │
│  ┌────────────────────────────────────────┐    │
│  │  ... do 5 worker-a = 250 botova        │    │
│  └────────────────────────────────────────┘    │
│                                                │
│  Father Bot (agregira izveštaje)               │
│  Godfather (dashboard + analitika)             │
└────────────────────────────────────────────────┘
```

### Logovanje i debugging

Trostepeni sistem logovanja:

```
CHILD BOT (lokalno):
├── bot.log — svaka komanda, greška, restart
├── access.log — ko je pisao, šta je tražio
├── error.log — samo stack trace-ovi
└── Rotacija: 7 dana, kompresija

FATHER BOT (agregira):
├── Child javlja SAMO kad padne (nema heartbeat-a)
├── Čuva poslednjih 100 log linija po child botu
└── Ako child ne pošalje dnevni izveštaj → Father zna da je nešto crklo

GODFATHER (tebi):
├── Dashboard: "⚠️ Salon Ana — error pre 2h, restartovan automatski"
├── "❌ Stari Majstor — nema izveštaj 5 dana, verovatno mrtav"
└── /log <bot_id> → prikaže poslednjih 20 linija
```

Implementacija: Python `logging` sa `RotatingFileHandler`, svaki log ima `correlation_id` za praćenje jedne korisničke sesije.

### Security — Token storage

Tokeni se nikada ne čuvaju u čistom tekstu na disku:

```
1. CHILD BOT:
   config.toml sadrži token u enkriptovanom obliku:
   [bot]
   token = "enc:AES256:7a8b==..."

   Ključ za dekripciju: BOT_MASTER_KEY u environment varijabli

2. FATHER BOT:
   Tokeni child botova u bazi su enkriptovani.
   Father drži MASTER_KEY u env varijabli (BOT_MASTER_KEY).
   Token je u čistom tekstu samo u RAM memoriji dok se koristi.

3. GODFATHER:
   NE čuva tokene child botova.
   Zna samo koji Father ima koji token.
   Ako treba takeover → traži token od Father-a (enkriptovani).
```

### SMS notifikacije (opciono)

Klijent bez Telegrama ne dobija podsetnik. Rešenje — modularni notification provider:

```toml
[notifications]
telegram = true
sms = false                 # vlasnik uključuje ako želi
sms_provider = "infobip"    # ili "twilio"
sms_api_key = "enc:..."
sms_from = "Salon Ana"
email = false
```

Prioritet slanja: Telegram → SMS → Email. SMS košta (~0.03€ po poruci) — vlasnik odlučuje da li plaća.

### Database arhitektura

Jedan PostgreSQL server (lokalni Docker container) — svi botovi dele isti server, ali rade u izolovanim **šemama**:

```
PostgreSQL server (localhost:5432)
│
├── schema: child_bot_1     ← Child Bot 1 (svoje tabele)
├── schema: child_bot_2     ← Child Bot 2
├── ...
├── schema: child_bot_N     ← Child Bot N
├── schema: father          ← Father Bot (registar + backup + izveštaji)
└── schema: godfather       ← Godfather (sistemski izveštaji + template-ovi)
```

```python
# SQLAlchemy connection — jedan driver za sve botove
DATABASE_URL = "postgresql+asyncpg://user:pass@localhost:5432/moj_bot_sistem"
```

**Zašto PostgreSQL od starta:**
- Concurrent access — više child botova istovremeno šalje izveštaje Father-u
- Složeni agregati — Godfather generiše sistemske izveštaje upitom preko svih šema
- Backup — `pg_dump` cela baza, jedna komanda
- Skaliranje — PostgreSQL lako radi na RPi 4 (4GB RAM)
- Bez migracije — ne moraš kasnije da prebacuješ podatke sa SQLite

**Deployment:**
```yaml
# docker-compose.yml
services:
  postgres:
    image: postgres:16
    environment:
      POSTGRES_DB: moj_bot_sistem
      POSTGRES_USER: bot
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - pgdata:/var/lib/postgresql/data
    ports:
      - "5432:5432"
    restart: always
```

```bash
# Jedna komanda = baza spremna
docker compose up -d postgres
```

**Benchmark (RPi 4, 4GB RAM):**
| Scenario | SQLite | PostgreSQL |
|----------|--------|------------|
| 1 child bot, 1 upit | 0.5ms | 1ms (nešto sporije zbog TCP) |
| 10 child botova, istovremeni upiti | ✅ Dobro | ✅ Odlično |
| 50 child botova, istovremeni upiti | ⚠️ Zaključavanje | ✅ Bez problema |
| Agregacija preko svih botova (sistemski izveštaj) | ❌ Ručno spajanje fajlova | ✅ SQL upit preko šema |

### Auto-restart i monitoring

```bash
# systemd servis — restartuje automatski ako padne
[Service]
ExecStart=/usr/bin/python3 /home/bot/bot.py
Restart=always
RestartSec=10
```

Svaki child bot, Father i Godfather rade kao zasebni systemd servisi. Ako padnu — restartuju se za 10 sekundi. Ako padnu 3 puta uzastopno — Godfather dobija obaveštenje.

### Preporučeni setup od starta

```
Kućni računar (RPi 4 ili stari laptop):
├── 1x Father Bot (HTTP API server, port 8001)
├── Nx Child Bot (polling, svaki u systemd-u)
├── SQLite baze (lokalno)
└── Tailscale (VPN za remote pristup sa telefona)
```

**Tailscale** se preporučuje od starta — besplatan je za ličnu upotrebu i omogućava ti da pristupiš serveru sa bilo kog mesta bez otvaranja portova na ruteru.

## Kompletna analiza — šta smo pokrili, šta smo propustili

### Pokriveno ✅

| Oblast | Status |
|--------|--------|
| Tri nivoa arhitekture (Godfather + Father + Child) | ✅ Detaljno definisano |
| Godfather — globalna analitika, template management, feature propagation | ✅ |
| Child Bot potpuno samostalan (bez heartbeat-a) | ✅ Jasno na svim nivoima |
| Father Bot kao analitički sloj + backup | ✅ Definisan |
| Univerzalni parametri (booking_type, buffer, lokacija...) | ✅ 18 parametara |
| Fixed i open booking tipovi | ✅ |
| Template sistem po delatnostima (frizer, zubar, advokat...) | ✅ 9 template-ova |
| Data model — Child baza (Owner, Service, Schedule, Appointment, Employee...) | ✅ 10 tabela (PostgreSQL šema) |
| Data model — Father baza (Registry, Report, Analytics, ExtensionLog...) | ✅ 5 tabela (PostgreSQL šema) |
| Data model — Godfather baza (SystemReport, TemplateVersion...) | ✅ PostgreSQL šema |
| Klijentski flow zakazivanja | ✅ 6+ koraka |
| Vlasničke komande | ✅ 15+ komandi |
| Meni komandi (scope — posebno za vlasnika, posebno za klijenta) | ✅ |
| Generisanje .ics fajla | ✅ |
| Slanje potvrde i koda za otkazivanje | ✅ |
| Klijentsko otkazivanje (Telegram + kod) | ✅ |
| Neponuđene usluge (UnmetDemand) | ✅ Detekcija, log, raport |
| Proširenje ponude na zahtev vlasnika | ✅ |
| Samodetekcija ograničenja → FeatureRequest → Father → Godfather | ✅ |
| Blokada klijenata (Blacklist) | ✅ |
| Praznici i izuzeci (ScheduleOverride) | ✅ |
| Automatski podsetnici (reminders) | ✅ |
| Istorija klijenata (ClientHistory) | ✅ |
| Multi-user — zaposleni sa sopstvenim rasporedom | ✅ |
| Više lokacija — klijent bira lokaciju | ✅ U config-u |
| Booking horizon — vlasnik definiše koliko unapred | ✅ |
| Recurring termini — opcioni, po template-u | ✅ |
| Online plaćanje — napomena (zavisi od Telegram API-ja) | ✅ |
| Izmena termina — opciona, vlasnik uključuje | ✅ |
| Onboarding proces — od kreiranja do prvog termina | ✅ |
| Komunikacija child → father → godfather (dnevni izveštaj) | ✅ Format definisan |
| Godfather analitika i predlozi | ✅ |
| Faze plana (1-6) | ✅ 6 faza, detaljni zadaci |
| Struktura projekta | ✅ |
| **Infrastruktura i skaliranje** | ✅ |
| Komunikaciona arhitektura (Telegram polling + Bot→Bot HTTP) | ✅ Dva kanala, jasno razdvojena |
| Hardverske preporuke (RPi → mini PC → VPS) | ✅ Po nivou skaliranja |
| Worker Pool arhitektura za 250+ botova | ✅ |
| Logovanje i debugging (trostepeni sistem) | ✅ Rešenje definisano |
| Security — enkripcija tokena | ✅ AES256 + env ključ |
| SMS notifikacije (modularni provider) | ✅ Opciono, vlasnik bira |
| Database skaliranje (SQLite → PostgreSQL) | ✅ SQLAlchemy, lak prelazak |
| Auto-restart (systemd) | ✅ |
| Remote pristup (Tailscale) | ✅ Preporuka |

### Potencijalno propušteno ⚠️ — sa predloženim rešenjima

| Stavka | Rešenje | Kada se implementira |
|--------|---------|---------------------|
| **Logovanje i debugging** | Trostepeni sistem: child (lokalni logovi sa rotacijom) → Father (agregira anomalije) → Godfather (dashboard: "⚠️ bot pao pre 2h") | Faza 1 (mora od prvog dana) |
| **Security — token storage** | AES256 enkripcija tokena u config.toml. Master ključ u env varijabli. Token u čistom tekstu samo u RAM memoriji. | Faza 1 (mora pre prvog deploy-a) |
| **SMS notifikacije** | Modularni notification provider: Telegram → SMS (Infobip/Twilio) → Email. Vlasnik bira da li plaća SMS. | Faza 4+ (samo ako vlasnici traže) |
| **Skaliranje — PostgreSQL** | ✅ **REŠENO:** PostgreSQL od starta. Jedan Docker container, šeme po botu. Nema migracije kasnije. | Faza 1 (rešeno) |

### Preporuka

Trenutni obuhvat je **dovoljan za Fazu 1 (prvi Child Bot)**. Sve stavke iz ⚠️ su infrastrukturne i rešavaju se u Fazi 4-5 po potrebi.

**Prvi Child Bot će pokriti:** single-user, fixed/open booking, .ics, podsetnike, UnmetDemand, FeatureRequest, blokade, istoriju klijenata, praznike/izuzetke, meni po scope-u.

Multi-user, template sistem, Godfather, onboarding script i više lokacija dolaze u kasnijim fazama — ali su sada definisani u konceptu.
