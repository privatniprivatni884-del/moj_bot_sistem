# Backlog — Father Bot kao AI fallback za child botove

> Father je **backend API** koga child bot konsultuje kad ne prepozna poruku ili treba pomoć.

## Osnovna ideja

Kad bilo ko (vlasnik ili klijent) napiše nešto u chat child bota što bot **nema ugrađeno** (nema CommandHandler za to), child bot prosleđuje poruku Father-u. Father analizira poruku i vraća odgovor.

```
Klijent: "Koji je danas dan?"
                  ↓
          Child Bot ne prepoznaje
          (nema handler za "koji je danas dan")
                  ↓
          Father: "Danas je 30. jul 2026. Kako vam mogu pomoći?"
                  ↓
          Child Bot: "Danas je 30. jul 2026. Kako vam mogu pomoći?"

---

Vlasnik: "Da li ima novih usluga?"
                  ↓
          Child Bot ne prepoznaje
                  ↓
          Father (proverava usluge u bazi):
          "Trenutno imate: Šišanje (30min, 15€), Brada (15min, 10€).
           Želite li da dodate novu? /dodaj_uslugu"
                  ↓
          Child Bot: "Trenutno imate: Šišanje (30min, 15€), Brada (15min, 10€)..."

---

Klijent: "Koliko košta šišanje?"
                  ↓
          Father (proverava usluge):
          "Šišanje košta 15€ i traje 30min."
                  ↓
          Child Bot: "Šišanje košta 15€ i traje 30min."

---

Klijent: "Gde se nalazite?"
                  ↓
          Father (proverava lokacije):
          "Nalazimo se na adresi: Knez Mihailova 5, Beograd."
                  ↓
          Child Bot: "Nalazimo se na adresi: Knez Mihailova 5, Beograd."

---

Klijent: "Kako da dođem do vas?"
                  ↓
          Father nema podatke:
          "Nemam te informacije, potrudiću se da ih za vas dobavim!"
                  ↓
          Child Bot: "Nemam te informacije, potrudiću se da ih za vas dobavim!"
```

---

## Feature 1 (🎯 PRVI KORAK): Fallback handler + Father API

**Cilj:** Child bot prosleđuje neprepoznate poruke Father-u i vraća odgovor.

### 1a. Fallback handler u child botu

Dodati `MessageHandler(filters.TEXT & ~filters.COMMAND, fallback_handler)` kao POSLEDNJI handler u `build_app()`. Ova funkcija:

1. Prima neprepoznatu poruku
2. Šalje HTTP zahtev ka Father-u: `POST /fallback`
3. Prosleđuje: `{ "bot_id": "...", "text": "...", "user_id": ... }`
4. Prima odgovor od Father-a
5. Šalje ga vlasniku u chat

### 1b. Fallback endpoint u Father-u

`POST /fallback` prima poruku i analizira je:

- Ako je poruka na srpskom → prepoznaje nameru (setup pitanje, booking problem, itd.)
- Ako prepozna → vraća odgovor ili komandu
- Ako ne prepozna → "Žao mi je, nisam razumeo. Probajte /pomoc"

**Primeri:**
```
Vlasnik: "Kako da dodam zaposlenog?"
Father: "Koristite /dodaj_zaposlenog Ime [telegram_id]"

Vlasnik: "Ne radi zakazivanje"
Father: "Proveravam... Usluge: ✅ | Zaposleni: ✅ | Radno vreme: ❌
         Podesite radno vreme sa /radno_vreme"
```

**Prioritet:** 🔴 Visok
**Zavisnosti:** nema

---

## Feature 2: Health check svih child botova

**Cilj:** Father redovno proverava svaki child bot.

- Da li se bot prijavio u poslednjih N sati?
- Da li ima grešaka u poslednjem report-u?
- Da li su sve tabele kreirane?

Kad detektuje problem → vraća child bot-u koji obaveštava vlasnika prilikom sledeće poruke.

**Prioritet:** 🟡 Srednji
**Zavisnosti:** Feature 1

---

## Feature 3: Globalna statistika i izveštaji

**Cilj:** Father prikuplja podatke sa svih child botova.

- Koliko termina je zakazano po botu?
- Koje usluge se najviše traže?
- Ukupan prihod po botu i globalno?
- Broj klijenata, no-show, otkazivanja

Child bot: "Pokaži mi izveštaj" → Father: vraća podatke → Child bot prikazuje.

**Prioritet:** 🟡 Srednji
**Zavisnosti:** nema

---

## Feature 4: Automatska validacija konfiguracije

**Cilj:** Kad vlasnik doda nešto novo (uslugu, zaposlenog), child bot pita Father-a da validira.

- Da li je ime usluge validno?
- Da li je radno vreme konzistentno?
- Da li postoji konflikt u terminima?
- Da li fali neki obavezan korak?

**Prioritet:** 🟡 Srednji
**Zavisnosti:** Feature 1

---

## Feature 5: Automatska popravka

**Cilj:** Father može direktno da popravi neke probleme.

- Ako fali tabela → kreira je
- Ako je kolona pogrešnog tipa → migrira
- Ako search_path ne radi → ispravi

Child bot: "Možeš li da popraviš?" → Father: "Popravljeno ✅"

**Prioritet:** 🟢 Nizak
**Zavisnosti:** Feature 1, 4

---

## Arhitektura

```
┌──────────────────────────────────────────────────────────────┐
│                     Child Bot (Telegram)                      │
│  - Command handleri za prepoznate komande                    │
│  - Fallback handler (POSLEDNJI) → prosleđuje Father-u       │
│  - Šalje odgovor vlasniku                                    │
└────────────────────────┬─────────────────────────────────────┘
                         │ POST /fallback
                         │ { "bot_id": "...", "text": "...", "user_id": ... }
                         │ ← { "response": "...", "action": null }
┌────────────────────────▼─────────────────────────────────────┐
│                     Father (backend API)                       │
│  - Analizira poruku (AI ili rule-based)                      │
│  - Ako prepozna nameru → vraća odgovor + akciju              │
│  - Ako ne → "Probajte /pomoc"                                │
│  - Proverava stanje bota (setup, zdravlje)                   │
│  - Skuplja globalnu statistiku                               │
└──────────────────────────────────────────────────────────────┘
```

## Prvi korak

Feature 1: Dodati fallback handler u child bot + `/fallback` endpoint u Father. Ovo je preduslov za sve ostalo.
