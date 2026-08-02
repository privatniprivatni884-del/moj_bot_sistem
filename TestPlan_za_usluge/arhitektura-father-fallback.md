# Arhitektura — Father Fallback System

> Potpuni dizajn sistema za prepoznavanje i obradu neprepoznatih poruka.

## 1. Klasifikacija poruka

Kad child bot dobije poruku koju ne prepoznaje, Father je klasifikuje u jednu od kategorija:

### A. Informativna pitanja (Father odgovara direktno)

| Tip | Primer | Izvor podataka |
|-----|--------|----------------|
| Datum/vreme | "Koji je danas dan?" | system |
| Opšte info | "Šta radiš?" | template |
| Ponavljanje | "Šta si rekao?" | ponovi poslednji odgovor |

### B. Biznis pitanja (Father odgovara iz DB)

| Tip | Primer | Izvor podataka |
|-----|--------|----------------|
| Cene | "Koliko košta šišanje?" | `services` tabela |
| Usluge | "Šta sve radite?" | `services` tabela |
| Radno vreme | "Radite li nedeljom?" | `schedule` tabela |
| Lokacija | "Gde se nalazite?" | `locations` tabela |
| Zaposleni | "Ko radi kod vas?" | `employees` tabela |

### C. Nepoznata pitanja (traži se pomoć vlasnika)

| Tip | Primer | Akcija |
|-----|--------|--------|
| Specifična pitanja | "Kako da dođem do vas?" | Obavesti vlasnika → sačuvaj odgovor |
| Žalbe | "Loša usluga!" | Prosledi vlasniku |
| Zahtevi | "Da li radite subotom?" | Ako nije u DB → pitaj vlasnika |
| Nešto van domena | "Koji je tvoj omiljeni film?" | "To je van mog domena" |

### D. Setup pitanja (vodi vlasnika kroz konfiguraciju)

| Tip | Primer | Akcija |
|-----|--------|--------|
| Kako da... | "Kako da dodam zaposlenog?" | "Koristite /dodaj_zaposlenog" |
| Nešto ne radi | "Ne mogu da zakažem termin" | Proveri setup → reci šta fali |

---

## 2. Potpuni flow

```
                        ┌──────────────────────────────┐
                        │       Stiže poruka            │
                        └────────────┬─────────────────┘
                                     │
                        ┌────────────▼─────────────────┐
                        │  Child Bot: Ima li handler?   │
                        └────────────┬─────────────────┘
                            YES ↓            ↓ NO
                        ┌──────────┐  ┌──────▼───────┐
                        │ Handler  │  │ Father API   │
                        │ odgovara │  │ POST /fallback│
                        └──────────┘  └──────┬───────┘
                                             │
                                ┌────────────▼────────────┐
                                │  Father klasifikuje:    │
                                │  A, B, C ili D?         │
                                └────────────┬────────────┘
                                             │
                    ┌────────────────────────┼────────────────────────┐
                    │                        │                        │
              ┌─────▼──────┐          ┌──────▼──────┐          ┌─────▼──────┐
              │ A ili B    │          │ C           │          │ D          │
              │ Father zna │          │ Father ne   │          │ Setup pit. │
              │ odgovor    │          │ zna         │          │            │
              └─────┬──────┘          └──────┬──────┘          └─────┬──────┘
                    │                        │                       │
              ┌─────▼──────┐          ┌──────▼──────────────┐  ┌────▼──────┐
              │ Child Bot  │          │ Child Bot:          │  │ Child Bot │
              │ šalje      │          │ "Nemam info,        │  │ šalje     │
              │ odgovor    │          │ potrudiću se..."    │  │ uputstvo  │
              └────────────┘          └──────┬──────────────┘  └───────────┘
                                             │
                                ┌────────────▼────────────┐
                                │  Father beleži pitanje   │
                                │  + obaveštava vlasnika   │
                                └────────────┬────────────┘
                                             │
                                ┌────────────▼────────────┐
                                │  Vlasnik odgovara:      │
                                │  "Nalazimo se u ..."    │
                                └────────────┬────────────┘
                                             │
                                ┌────────────▼────────────┐
                                │  Father čuva odgovor    │
                                │  u bazu znanja          │
                                └────────────┬────────────┘
                                             │
                                ┌────────────▼────────────┐
                                │  Sledeći put →          │
                                │  Father zna odgovor     │
                                └─────────────────────────┘
```

---

## 3. Baza znanja (Knowledge Base)

Nova tabela u child bot šemi:

```sql
CREATE TABLE knowledge_base (
    id SERIAL PRIMARY KEY,
    owner_id INTEGER REFERENCES owners(id),
    question TEXT NOT NULL,          -- originalno pitanje
    answer TEXT NOT NULL,            -- odgovor vlasnika
    keywords TEXT[],                 -- izvučeni ključni pojmovi
    usage_count INTEGER DEFAULT 0,   -- koliko puta je odgovor korišćen
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
```

Kad Father dobije nepoznato pitanje:
1. Prvo pretraži `knowledge_base` po ključnim rečima
2. Ako nađe → odgovara direktno
3. Ako ne nađe → "Nemam info" + obavesti vlasnika

---

## 4. API endpointi

### POST /fallback (Father → prima od child bota)

**Request:**
```json
{
  "bot_id": "frizer-e276ed25",
  "text": "Gde se nalazite?",
  "user_id": 5718409587,
  "user_type": "client"
}
```

**Response (kategorija A ili B — Father zna):**
```json
{
  "type": "answer",
  "text": "Nalazimo se na adresi Knez Mihailova 5, Beograd.",
  "confidence": 0.95
}
```

**Response (kategorija C — Father ne zna):**
```json
{
  "type": "unknown",
  "text": "Nemam te informacije, potrudiću se da ih za vas dobavim!",
  "question_id": 42
}
```

### POST /answer (Child bot → šalje vlasnikov odgovor)

**Request:**
```json
{
  "bot_id": "frizer-e276ed25",
  "question_id": 42,
  "answer": "Nalazimo se u Knez Mihailova 5, Beograd."
}
```

**Akcija:** Father čuva odgovor u `knowledge_base`.

### GET /pending-questions/{bot_id} (Child bot → proverava)

Vraća pitanja na koja vlasnik još nije odgovorio.

### POST /notify-owner (Father → child bot-u da obavesti vlasnika)

**Request:**
```json
{
  "bot_id": "frizer-e276ed25",
  "question_id": 42,
  "question": "Gde se nalazite?"
}
```

**Akcija:** Child bot šalje vlasniku:
```
❓ Klijent pita: "Gde se nalazite?"
Želite li da odgovorite?

Pošaljite odgovor kao reply na ovu poruku.
```

---

## 5. Integracija sa child bot-om

### Fallback handler (dodati kao POSLEDNJI handler u `build_app`)

```python
async def fallback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text
    user = update.effective_user

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "http://localhost:8001/fallback",
            json={
                "bot_id": context.bot_data.get("_bot_id"),
                "text": text,
                "user_id": user.id if user else None,
            },
            timeout=10,
        )
        result = resp.json()

    await update.message.reply_text(result["text"])
```

### Owner answer handler

Kad vlasnik odgovori na pitanje, child bot prepoznaje da je to reply na pitanje i šalje Father-u.

```python
async def owner_answer_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Proverava da li je ovo reply na pitanje iz baze znanja
    if update.message.reply_to_message:
        # Šalje Father-u
        async with httpx.AsyncClient() as client:
            await client.post(
                "http://localhost:8001/answer",
                json={
                    "bot_id": context.bot_data.get("_bot_id"),
                    "question_id": context.user_data.get("pending_question_id"),
                    "answer": update.message.text,
                },
            )
        await update.message.reply_text("Odgovor sačuvan! ✅ Sledeći put kad neko pita isto, bot će znati odgovor.")
```

---

## 6. Scenariji

### Scenario 1: Klijent pita za lokaciju (lokacija postoji u DB)

```
Klijent: "Gde se nalazite?"
         ↓
Child Bot: ne prepoznaje → Father
         ↓
Father: proverava locations tabelu → "Nalazimo se na adresi Knez Mihailova 5."
         ↓
Child Bot: "Nalazimo se na adresi Knez Mihailova 5."
```

### Scenario 2: Klijent pita za lokaciju (ne postoji u DB)

```
Klijent: "Gde se nalazite?"
         ↓
Child Bot: ne prepoznaje → Father
         ↓
Father: nema lokacije → "Nemam te informacije, potrudiću se..."
         ↓
Child Bot: "Nemam te informacije, potrudiću se da ih za vas dobavim!"
         ↓
Father: beleži pitanje (question_id=42)
         ↓
Vlasnik (sledeći put kad uđe u chat):
"❓ Klijent je pitao: 'Gde se nalazite?'
 Želite li da dodate lokaciju? (/dodaj_lokaciju Naziv Adresa)"
         ↓
Vlasnik: "/dodaj_lokaciju Salon KnezMihailova5"
         ↓
Father: čuva lokaciju → sledeći put zna odgovor
```

### Scenario 3: Vlasnik pita kako se nešto radi

```
Vlasnik: "Kako da podesim radno vreme?"
         ↓
Father: prepoznaje kao setup pitanje
         ↓
Child Bot: "Koristite /radno_vreme.
           Podesite dan po dan, npr: pon 09:00 17:00"
```

### Scenario 4: Neko pita nešto glupo

```
Klijent: "Koji je tvoj omiljeni film?"
         ↓
Father: ne prepoznaje ništa korisno
         ↓
Child Bot: "To pitanje je van mog domena.
           Možda vam mogu pomoći oko zakazivanja termina? 😊"
```

---

## 7. Implementacioni redosled

### Faza 1 (🎯 sada)
- Dodati `knowledge_base` tabelu u child model
- Dodati fallback handler u child bot
- Dodati `/fallback` endpoint u Father

### Faza 2
- Implementirati owner notification (kad Father ne zna)
- Dodati owner answer handler

### Faza 3
- Dodati pretragu po ključnim rečima (knowledge_base)
- Father sam uči iz vlasnikovih odgovora

### Faza 4
- AI integracija (Father koristi LLM da razume nameru)
- Automatska klasifikacija poruka
