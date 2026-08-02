# TestPlan za Usluge

> ⚠️ **OBAVEZAN DEO PROCEDURE** — svaki test se OBAVEZNO belezi u `test-log.md` sa datumom, statusom, problemom i resenjem. Bez toga se test ne smatra zavrsenim. Ovo je kljucni deo procesa razvoja i odrzavanja sistema.

Plan testiranja za sistem od 3 bota (Child, Father, Godfather).
Svaki test se loguje sa datumom, statusom, problemima i resenjima.

## Struktura

- `/test-log.md` — glavni dnevnik svih testova, hronoloski
- `/test-checklist.md` — lista svih mogucih testova za pracenje napretka
- `/test-detalji/` — folder sa detaljnim opisima pojedinacnih testova

## Botovi

| Bot | Port | Uloga |
|-----|------|-------|
| Child (Telegram) | - | @SalonLepote_bot, direktno komunicira sa klijentima |
| Father | 8001 | HTTP API, upravlja child botovima, salje izvestaje Godfatheru |
| Godfather | 8002 | HTTP API + Web UI, centralni nadzor |
