# Dizajn: centralni registar komandi i i18n (C2 + C5)

Datum: 2026-08-08
Status: odobreno za implementaciju

## Cilj

Ujednačiti imena svih komandi (child + godfather) po konvenciji `glagol_imenica`,
i napraviti infrastrukturu koja omogućava da se iste komande prepoznaju na više
jezika bez izmena koda. Ovo zatvara ciljeve C2 (ujednačiti imena + ekstenzibilnost
na druge jezike) i C5 (centralni registar komandi) iz `docs/vlasnik-childbot-dizajn.md`.

## Odluke (iz brainstorminga)

1. **Model jezika:** svaka komanda ima kanonski ID (npr. `add_service`) i ime po
   jeziku. Bot prepoznaje komandu na bilo kom aktivnom jeziku. Podrazumevani
   aktivni jezici: `sr` (srpski), `en` (engleski).
2. **Konvencija imena:** `glagol_imenica` (imperativ + imenica u akuzativu),
   npr. `dodaj_uslugu`, `obrisi_uslugu`, `lista_usluga`.
3. **Stara imena:** ostaju kao skriveni aliasi — rade, ali se ne prikazuju u `/help`.
4. **Obim:** child bot (53 komande) + godfather bot (13 komandi).
5. **Dubina i18n:** imena komandi + `/help` + meni (ReplyKeyboard). Poruke koje bot
   šalje ostaju srpski za sada (poseban, mnogo veći poduhvat).
6. **Pristup:** registar vodi registraciju handlera (data-driven). PTB-ovo parsiranje
   argumenata ostaje; `ConversationHandler`-i koegzistiraju.
7. **Jezik izlaza:** po korisniku, čuva se u `context.user_data["lang"]`
   (postojeća `DBPersistence`), uz `/jezik` komandu. Podrazumevano `sr`.
8. **Nepoznata komanda:** poruka u zasebnoj handler grupi (ne ometa konverzacije).

## Arhitektura

Novi paket `src/commands/` — jedini izvor istine o komandama:

```
src/commands/
├── __init__.py        # re-export: CommandSpec, registry, get_user_language, ...
├── registry.py        # CommandSpec dataclass + CommandRegistry (podaci + lookup + generisanje)
├── languages.py       # SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE, /jezik komanda i storage
├── spec_data.py       # definicije svih komandi kao CommandSpec lista
└── wiring.py          # register_commands(app, bot) — automatska registracija
```

### Model podataka

```python
@dataclass
class CommandSpec:
    id: str                       # kanonski, npr. "add_service"
    bot: Literal["child", "godfather", "both"]
    handler: Callable             # PTB callback (originalna fn, bez @require_owner)
    names: dict[str, str]         # {"sr": "dodaj_uslugu", "en": "add_service"}
    aliases: list[str] = []       # stara imena, skrivena: ["dodaj_usluga"]
    owner_only: bool = False
    category: str                 # za /help grupisanje, npr. "usluge"
    help: dict[str, str]          # {"sr": "...", "en": "..."} kratak opis
    hidden: bool = False          # interno, ne ide u /help (npr. cancel fallback)
```

Pravila:
- `sr` i `en` ključevi u `names` uvek postoje. Dodavanje novog jezika = novi ključ,
  bez izmena koda (npr. `"de"`, `"fr"`).
- Aliasi se ne prikazuju u `/help` ali rade.
- `owner_only=True` umesto ručnog `@require_owner` (uklanja se iz handler fajlova).
- `hidden=True` za `cancel`-tip komandi (fallback, nije u /help).

### Registracija (menja `src/bot/child/main.py` i `src/godfather/telegram/__init__.py`)

- `register_commands(application, "child")` iterira spec-ove filtrirane po `bot`,
  uzima sva imena (sr + en + aliasi) i registruje jedan `CommandHandler([...], fn)`.
- `owner_only=True` → automatski `@require_owner` omot.
- `/raspored_zaposlenog` prelazi sa `filters.Regex` na običan `CommandHandler`.
- `cancel`/`propagiraj`/`toggle_father` ostaju `ConversationHandler` ulazne tačke;
  imena se čitaju iz registra (`registry.names("cancel")`) — nema duplog hardkoda.
- Nepoznata komanda: `MessageHandler(filters.COMMAND, cmd_unknown)` u `group=10`
  (ne ometa specifične komande ni konverzacije iz grupe 0).

### Runtime tok

```
/ime_na_bilo_kom_jeziku → PTB CommandHandler (registrovan za sva imena)
  → require_owner (ako owner_only) → originalni handler
```

## Jezik po korisniku i `/jezik`

- Resolucija: `get_user_language(context)` → `context.user_data.get("lang", "sr")`.
- Storage: `context.user_data["lang"]` — postojeća `DBPersistence` (`user_data=True`)
  čuva automatski. Nema nove DB tabele, nema migracije.
- Nova komanda u registru: `id: language`, sr: `jezik`, en: `language`, kategorija `sistem`.
  - `/jezik` → prikaz aktivnih jezika; `/jezik en` → postavlja engleski.
  - Validacija protiv `SUPPORTED_LANGUAGES`; nepoznat jezik → poruka sa listom.
  - Potvrda ostaje srpski.
- Jezik menja samo izlaz `/help` i menija. Imena komandi rade u svim aktivnim jezicima.

## `/help` i meni

- `/help` (id: `help`, sr: `pomoc`, en: `help`) čita registar, filtrira `hidden=False`,
  grupiše po `category`, prikazuje na korisnikovom jeziku. Owner kategorije samo za
  owner-a. Izvorni tekst kroz `registry.help_text(lang, is_owner)` (čista funkcija).
- Meni: zamena `_child.MENU_HANDLERS` hardkoda. `registry.build_menu(lang, is_owner)`
  → dugmad po kategorijama. `on_menu_text` prevodi tekst dugmeta → kanonski ID preko
  inverznog indeksa registra. Posle `/jezik` meni se regeneriše.
- Kategorije: `sistem`, `usluge`, `klijenti`, `blacklist`, `zaposleni`, `raspored`,
  `promo`, `profil`, `uvoz` (child); `botovi`, `izvestaji` (godfather).
- Godfather nema ReplyKeyboard meni — samo `/help`.

## Tabela imena (odobrena)

Kolone: `trenutno | id | sr | en | alias`.

### Sistem
| start | start | start | start | — |
| health | health | health | health | — |
| help / pomoc | help | pomoc | help | — |
| otkazi / cancel | cancel | otkazi | cancel | — |
| online_placanje | online_payment | online_placanje | online_payment | — |
| setup | setup | podesavanje | setup | setup |
| backup | backup | rezervna_kopija | backup | backup |

### Usluge (owner)
| dodaj_usluga | add_service | dodaj_uslugu | add_service | dodaj_usluga |
| lista_usluga | list_services | lista_usluga | list_services | — |
| obrisi_usluga | remove_service | obrisi_uslugu | remove_service | obrisi_usluga |

### Klijenti (nisu owner)
| klijent | client | klijent | client | — |
| moji_klijenti | my_clients | moji_klijenti | my_clients | — |
| oznaci_dolazak | mark_arrival | oznaci_dolazak | mark_arrival | — |
| klijent_pretraga | client_search | klijent_pretraga | client_search | — |
| neostvareni_zahtevi | unmet_requests | neostvareni_zahtevi | unmet_requests | — |

### Blacklist (owner)
| blokiraj | block | blokiraj | block | — |
| odblokiraj | unblock | odblokiraj | unblock | — |
| lista_blokiranih | list_blocked | lista_blokiranih | list_blocked | — |

### Zaposleni (owner)
| dodaj_zaposlenog | add_employee | dodaj_zaposlenog | add_employee | — |
| ukloni_zaposlenog | remove_employee | ukloni_zaposlenog | remove_employee | — |
| lista_zaposlenih | list_employees | lista_zaposlenih | list_employees | — |
| dodaj_uslugu_zaposlenom | add_employee_service | dodaj_uslugu_zaposlenom | add_employee_service | — |
| povezi_usluge | link_services | povezi_usluge | link_services | — |

### Raspored (owner)
| raspored_zaposlenog | employee_schedule | raspored_zaposlenog | employee_schedule | — |
| radni_dan | working_day | radni_dan | working_day | — |
| neradni_dan | non_working_day | neradni_dan | non_working_day | — |
| neradni_period | non_working_period | neradni_period | non_working_period | — |
| izmeni_dan | modify_day | izmeni_dan | modify_day | — |
| raspored_override | schedule_override | raspored_override | schedule_override | — |
| obrisi_izuzetak | delete_override | obrisi_izuzetak | delete_override | — |

### Promo (owner)
| promocija | promotion | promocija | promotion | — |
| obrisi_promociju | remove_promotion | obrisi_promociju | remove_promotion | — |
| obavesti_klijente | notify_clients | obavesti_klijente | notify_clients | — |

### Profil (nisu owner)
| profil | profile | profil | profile | — |
| popunjenost | profile_completeness | popunjenost_profila | profile_completeness | popunjenost |

### Uvoz/Izvoz (owner)
| import | import | uvoz | import | import |
| export | export | izvoz | export | export |
| import_log | import_log | uvoz_log | import_log | import_log |
| ponisti_import | cancel_import | ponisti_uvoz | cancel_import | ponisti_import |
| template_csv | template_csv | sablon_csv | template_csv | template_csv |
| template_json | template_json | sablon_json | template_json | template_json |
| import_termini | import_appointments | uvoz_termina | import_appointments | import_termini |
| import_termini_log | import_appointments_log | uvoz_termina_log | import_appointments_log | import_termini_log |
| ponisti_import_termina | cancel_appointments_import | ponisti_uvoz_termina | cancel_appointments_import | ponisti_import_termina |

### Godfather (trenutno bez owner gate)
| dashboard | dashboard | pregled | dashboard | — |
| fathers | fathers | lista_botova | fathers | — |
| father | father | izaberi_bota | father | — |
| reports | reports | izvestaji | reports | — |
| analytics | analytics | analitika | analytics | — |
| features | features | funkcije | features | — |
| templates | templates | sabloni | templates | — |
| template | template | sablon | template | — |
| alert | alert | upozorenje | alert | — |
| toggle_father | toggle_father | promeni_rezim | toggle_father | toggle_father |
| propagiraj | propagate | propagiraj | propagate | propagiraj |
| start | start | start | start | — |
| cancel (fallback, hidden) | cancel | otkazi | cancel | — |

## Edge case-ovi

1. Nepoznata komanda → lokalizovana poruka u `group=10`, ne ometa konverzacije.
2. Konverzacije čitaju imena iz registra (nema duplog hardkoda).
3. `verify_commands.py` i docs čitaju iz registra — nema duplog izvora istine.
4. Limit 400 linija: `main.py` se skraćuje, `spec_data.py` je deklarativan.
5. `@require_owner` se uklanja iz handler fajlova; gate ide u registar/wiring.
6. Godfather bez owner gate: samo dokumentovano u registru; kasnije se dodaje flag.

## Testiranje (TDD)

1. `tests/unit/test_command_registry.py` — jedinstveni ID-evi, sr/en uvek postoje,
   lookup ime→ID, aliasi, help_text, build_menu.
2. `tests/unit/test_command_wiring.py` — registracija, owner gate, grupa za nepoznatu.
3. `tests/unit/test_language.py` — default sr, `/jezik`, validacija, persist.
4. `tests/unit/test_help.py` — kategorije, owner vs klijent, jezik.
5. `tests/unit/test_unknown_command.py` — lokalizovana poruka.
6. Postojeći testovi (1779) — usklađivanje preimenovanih komandi; aliasi čuvaju
   stare testove gde je moguće.
7. `verify_commands.py` test se update-uje na registar.
8. Gate: ceo suite zelen, pokrivenost ≥90%, ruff čist, `check_house_rules.sh` 7/7.

## Migracija (svaki korak = zaseban commit)

1. `src/commands/` (registry + languages + spec_data + wiring) + testovi.
2. Child `main.py` na `register_commands`; testovi se usklađuju.
3. Godfather na registar (uključujući `ConversationHandler` imena iz registra).
4. Uklanjanje `@require_owner` iz handler fajlova.
5. `/help`, meni, `/jezik`, nepoznata komanda.
6. `verify_commands.py` + docs.
7. Finalna verifikacija + code review pre merge-a.

Po zahtevu korisnika: posle svake izmene prikazati pregled "početak → kraj".

## Van opsega

- Prevod svih poruka bota (ostaje srpski; poseban cilj).
- Per-command detaljne specifikacije ponašanja (delom u `docs/vlasnik-childbot-dizajn.md`).
- Owner gate za godfather komande.
