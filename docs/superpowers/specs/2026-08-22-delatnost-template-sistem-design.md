# Dizajn: Delatnost / Template sistem

**Datum:** 2026-08-22
**Status:** Odobreno (vlasnik), u implementaciji
**Povezano:** F6-7 Cross-Father analitika (završeno V1), F6-9 Izvoz izveštaja (backlog)

## 1. Svrha

Template je **oznaka delatnosti** (frizer, zubar, masaža...) čija se konfiguracija propagira na
botove koje korisnici otvaraju za svoju delatnost. Ovaj dokument je referentni opis sistema:
šta je template, kako se kategorizacija prenosi kroz ceo sistem, kako se delatnost prikazuje
čoveku, i koja su pravila za buduće izmene — da buduće funkcionalnosti imaju jedan tačan
izvor istine o tome kako sistem radi.

## 2. Terminologija i model podataka

| Pojam | Značenje | Primer | Pravila |
|---|---|---|---|
| `template_id` | Kanonički ključ delatnosti; ime TOML fajla u `templates/` | `frizer` | Nikad se ne menja nakon kreiranja. Njime se sve povezuje (config, DB, forward, analitika). |
| `name` | Naziv delatnosti za prikaz čoveku; polje u `[bot]` sekciji template-a | `Frizer` | Može se slobodno menjati bez uticaja na sistem. Živi samo u template TOML-u. |

Fallback lanac prikaza: `name → template_id → "Nepoznat"`. Prikaz nikad ne puca zbog
nedostajućeg polja — pada na ID, pa na tekst "Nepoznat".

## 3. Lanac kategorizacije (postojeće ponašanje, dokumentovano kao referentni)

```
templates/<id>.toml ──create_bot──▶ child config [bot] template="<id>"
                                    + father BotRegistry.template="<id>"
child feature request ──forward──▶ godfather feature_request_logs.template="<id>"
                                    └─ F6-7 analitika grupiše po <id>
```

Ključne tačke u kodu:

1. **Kreiranje bota** — `src/services/bot_publisher.py` (`create_bot`): upisuje
   `template="<id>"` u child config I beleži `template` u father `BotRegistry`.
2. **Registracija** — `src/father/routes/bots.py`: `BotRegistry` upis/ažuriranje čuva `template`.
3. **Prosleđivanje predloga** — `src/services/godfather_forwarder.py`: svaki feature request
   obogaćuje `template` vrednošću pročitanom iz father `BotRegistry` po `child_bot_id`.
4. **Cross-father analitika (F6-7)** — `src/godfather/feature_requests.py`
   (`get_cross_category_analytics`): grupiše pending zahteve po `template`; prikaz na
   `/features` web stranici ("Po kategorijama").
5. **Propagacija na postojeće botove** — `/propagiraj <template>` (Telegram) i
   `POST /api/propagate-template` pozivaju `propagate_template` (`src/godfather/services.py`),
   koja kroz `merge_template_additive` (`src/profile_loader.py`) dodaje servise, raspored i
   lokacije postojećim konfigima bez prepisivanja. Skalarni ključevi se prenose isključivo
   preko whitelist-e `_MERGEABLE_SCALARS`. **Zaštitno pravilo:** polje `name` ne sme nikad
   biti dodato u `_MERGEABLE_SCALARS` — time bi se naziv delatnosti švercovao u child
   konfige i prekršilo pravilo iz sekcije 2 da `name` živi samo u template-u.

**Nepromenljivo pravilo:** `template_id` je jedina veza kroz ceo lanac. `name` nikad ne putuje
dalje od template fajla — ne upisuje se u child konfige, ne šalje kroz forward, ne skladišti u DB.

## 4. Prikaz (izmene uvedene ovim dizajnom)

| Mesto | Pre | Posle |
|---|---|---|
| `/template <id>` (godfather Telegram) | padalo na "Nepoznat" jer `[bot].name` nije postojao | prikazuje `name` iz TOML-a (fallback na ID) |
| `/templates` lista (Telegram) | vraćalo ID pod labelom `name` | prikazuje `Naziv (id)` |
| Web UI `/templates` stranica | naslov kartice = ID (`t.name`) | naslov = naziv delatnosti, ID u opisu |
| Web UI dropdown-i (`create_bot.html`, `publish_profile.html`) | ID u listi izbora | naziv delatnosti (ID ostaje vrednost forme) |
| API `GET /api/templates` i `/api/templates/{name}` | bez naziva | automatski uključuju novo polje `display_name` |
| `/features` web (F6-7) | grupiše po ID-ju | bez izmene (opciono mapiranje ID→naziv kasnije) |
| child konfigi, DB kolone, forward | `template_id` | bez ikakve izmene |

Izmene u kodu:

1. **Template fajlovi** — svih 11 dobilo `name` polje u `[bot]`:
   `frizer→Frizer`, `zubar→Zubar`, `masaza→Masaža`, `depilacija→Depilacija`,
   `fitness_trener→Fitness trener`, `kozmeticki_salon→Kozmetički salon`,
   `manikir_pedikir→Manikir i pedikir`, `piercing→Piercing`, `profesor→Profesor`,
   `sminka→Šminka`, `tetovaza→Tetovaža`.
2. **Formatter** — `src/godfather/telegram/formatters.py` (`format_template_detail`):
   fallback lanac `data["name"] → bot["name"] → bot["template"] → "Nepoznat"`.
3. **Servis** — `src/godfather/services.py` (`get_template_list`): uz postojeća polja dodaje
   `display_name` (čitano iz `[bot].name`, fallback na ID); postojeće polje `name` ostaje
   kao ID radi kompatibilnosti pozivalaca.
4. **Formatter liste** — `format_templates` prikazuje `display_name` uz ID.
5. **Web UI** — `templates.html` (naslov kartice), `create_bot.html` i `publish_profile.html`
   (tekst opcija u dropdown-ovima) prelaze sa `t.name` (ID) na `display_name`; vrednost forme
   i dalje šalje ID.
6. **Warning pri učitavanju (NOVO ponašanje)** — `load_template` ili `get_template_list`
   loguju warning kada template nema `[bot].name`. Ovo je novo ponašanje koje implementacija
   uvodi — danas ne postoji nikakva validacija tog polja.

## 5. Pravila za buduće izmene

- **Nova delatnost** = novi `templates/<id>.toml` sa obaveznim `template` i `name` poljima.
  Nedostajuće `name` polje → warning u log pri učitavanju (ne greška, fallback na ID).
- **Promena `name`** — slobodna, bez migracija i bez uticaja na lanac.
- **Promena `template_id`** — zabranjena; ruši vezu sa postojećim child botovima,
  BotRegistry redovima i istorijom feature request-a.
- **Buduće funkcionalnosti po delatnostima** (npr. F6-9 izvoz izveštaja, filtriranje
  analitike) vezuju se na `template_id`; za prikaz koriste mapiranje `id → name` iz template-a.
- Template-i sa praznim/nedostajućim `name` prikazuju ID — nikad "Nepoznat" dok god ID postoji;
  "Nepoznat" je poslednja odbrana za pokvaren/nevalidan unos.
- `name` se nikad ne dodaje u `_MERGEABLE_SCALARS` (vidi sekciju 3, tačka 5).

## 6. Testiranje

- Jedinicni testovi: fallback lanac u `format_template_detail` (sa `name`, bez `name`,
  potpuno prazan bot); `get_template_list` vraća `display_name`; `format_templates` prikaz.
- Svi postojeći template testovi prolaze neizmenjeni (novi `name` ključ ne kvari parsiranje).
- Svi 11 template-a validirani TOML parserom posle unosa polja.

## 7. Šta ovaj dizajn NE pokriva (svesno van opsega)

- Kategorije/delatnosti u web UI kao prvi klasni entitet (filteri, stranice).
- DB tabelu delatnosti — YAGNI dok ne bude potrebe za opisima/metadata višeg nivoa.
- Propagaciju `name` u child konfige — child botovi nose samo `template_id`.
