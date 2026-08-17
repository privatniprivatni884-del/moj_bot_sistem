# Spec dizajna: Opis komande pri kliku u vlasničkom meniju

> **Status:** DRAFT — na potvrdi vlasnika pre implementacije.
> **Datum:** 2026-08-17
> **Rezultat brainstorm sesije:** Opcija A — uvodna poruka u prvoj poruci wizard-a,
> tekst iz postojećih `spec.help`.

---

## 1. Problem

Vlasnik koji klikne dugme u vlasničkom meniju (npr. "➕ Dodaj uslugu", "📋 Moji
klijenti") ne dobija objašnjenje šta komanda radi ni šta treba da uradi:

- Komanda sa parametrima → wizard odmah pita prvo polje ("Naziv usluge:") bez opisa.
- Komanda bez parametara → odmah ispisuje rezultat (listu/"Nema...") bez konteksta.
- Pojedine komande (npr. `/izmeni_dan`) → "Neispravan format." bez uputstva.

## 2. Cilj

Pri kliku na **svako** dugme vlasničkog menija, vlasnik prvo vidi kratku poruku
**šta komanda radi** i **šta da uradi** (sledeći korak), pa tek onda wizard/rezultat.
Tekst se uzima iz postojećih `spec.help["sr"]` — ne pišu se novi opisi.

## 3. Odluke (brainstorm sesija)

| # | Odluka | Zaključak |
|---|--------|-----------|
| D1 | Poruka na klik | "Opis + sledeći korak", pa tek onda wizard/polje |
| D2 | Izvor teksta | Postojeći `spec.help["sr"]` (prva linija = opis, `Uzima:` = korak, `Primer:` = primer) |
| D3 | Obim | Sve komande u vlasničkom meniju (i sa i bez parametara) |
| D4 | Prilagođavanje | Intro + prvo polje u istoj poruci (komande sa params); intro kao zasebna poruka pa rezultat (bez params) |

## 4. Arhitektura

### 4.1 Komponente

| Jedinica | Odgovornost | Zavisi od |
|----------|-------------|-----------|
| `src/handlers/command_wizard.py` | ulaz za sve meni klikove; dodaje intro poruku | `CommandSpec.help` |
| `_command_intro(spec)` | gradi tekst iz `spec.help["sr"]` | — |

**Jedino mesto izmene:** `src/handlers/command_wizard.py`. Ovo pokriva **sve**
sekcije vlasničkog menija jer je `start_command_wizard`/`_exec_command` jedini ulaz
za `cmdw:` dugmad (owner_menus.py:70-71). Meni (`owner_menus.py`) i
`spec_data_child.py` se **ne menjaju**.

### 4.2 Builder `_command_intro(spec) -> str`

Parsira `spec.help["sr"]` (primer za `add_service`, spec_data_child.py:99):
```
Dodaje novu uslugu u ponudu.
Uzima: <naziv> <trajanje_min> <cena> [opis]
Primer: /dodaj_uslugu Šišanje 30 1500
```
→
```
📌 Dodaje novu uslugu u ponudu.
Sledeći korak: <naziv> <trajanje_min> <cena> [opis]
Primer: /dodaj_uslugu Šišanje 30 1500
```
Pravila:
- 1. linija help-a → `📌 <opis>`.
- linija koja počinje `Uzima:` → `Sledeći korak: <ostatak>`.
- linija koja počinje `Primer:` → `Primer: <ostatak>`.
- Linije koje ne postoje se izostavljaju (npr. `lista_usluga` — samo opis).

### 4.3 Primena

**Komande sa parametrima (wizard):** u `_ask_field` (command_wizard.py:61), kad
je `state["step"] == 0`, prva poruka sadrži intro + prazan red + labelu prvog polja:
```
📌 Dodaje novu uslugu u ponudu.
Sledeći korak: <naziv> <trajanje_min> <cena> [opis]
Primer: /dodaj_uslugu Šišanje 30 1500

Naziv usluge:
```
Ostali koraci (`Trajanje (minuti):`, `Cena:`, ...) ostaju kao danas — intro se
dodaje samo za `step == 0`, tako da `cmdw:backstep` (koji ponovo poziva
`_ask_field` sa `step = len(params)-1`, command_wizard.py:148-149) ne ponavlja intro.

**Komande bez parametara (exec):** pre poziva handler-a, `_exec_command` šalje intro
kao zasebnu poruku (`reply_text`), pa handler ispisuje rezultat. Meni ostaje netaknut.

## 5. Tok

```
Vlasnik klikne "➕ Dodaj uslugu":
  → "📌 Dodaje novu uslugu u ponudu.\nSledeći korak: ...\nPrimer: ...\n\nNaziv usluge:"
  → korisnik unese naziv → "Trajanje (minuti):" → "Cena:" → "✅ Potvrdi / ◀️ Nazad / ❌ Odustani"

Vlasnik klikne "📋 Moji klijenti":
  → "📌 Prikazuje listu klijenata."
  → lista klijenata
```

## 6. Testovi

- `_command_intro`: sa `Uzima:` + `Primer:`; samo opis (bez `Uzima:`/`Primer:`);
  prazan help.
- Wizard: prva poruka sadrži intro + labelu prvog polja; druga polja bez intro-a.
- Exec: intro poruka pre rezultata; meni (originalna poruka) nepromenjen.
- Nema regresije za postojeće tokove (`cmdw:cancel`/`confirm`/`backstep`, run kroz
  `_run_command`).
- ruff čist; ceo suite zelen.

## 7. Van opsega

- Ne menjaju se labele dugmadi, `spec_data_child.py`, niti help tekstovi.
- `/izmeni_dan` i `/statistika` (pogrešne akcije iz meni-audita) — zaseban nalog.
- Komande koje koriste `/setup` wizard (`start_owner_wizard`) — zaseban tok, nije deo
  `cmdw:` menija.
