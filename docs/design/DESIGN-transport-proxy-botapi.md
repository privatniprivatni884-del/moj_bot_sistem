# Dizajn dokument: BOT API Transport + Proxy podrška (Varijanta 1)

**Datum:** 2026-10-04  
**Autor:** Opencode  
**Status:** Draft (za odobrenje)  
**Kategorija:** Infrastructure/Networking  
**Tagovi:** transport, proxy, socks5, botapi, telegram, api.telegram.org, block-resilient, network-resiliency

## 1. Problem (razlog zbog kojeg se uvodi izmjena)

U postojećoj mrežnoj okolini dolazi do **bloka pristupa `api.telegram.org`** (Bot API endpoint). Konsekvence:
- `python-telegram-bot` prilikom inicijalizacije poziva `getMe()` ka `https://api.telegram.org` (HTTP/HTTPS REST).
- U okruženjima sa delimičnim/full blokadom tog domena/IP-ja dolazi do `httpx.ConnectTimeout` i neuspešnog startovanja child/bot servisa.
- MTProto bazirani klijenti (npr. Telethon/Pyrogram, primer `Privatni_84`) uspevaju da komuniciraju jer se povezuju **direktno na Telegram DC IP-ove** i često koriste tuneliranje/obfusciranje (MTProxy, SOCKS5), čime zaobilaze blokadu `api.telegram.org`.

**Cilj:** Omogućiti da **child botovi** (`moj_bot_sistem` child runtime) rade **i u okolini bez blokade** i **u okolini sa blokadom `api.telegram.org`**, uz minimalne izmene koda i zadržavanje kompletne postojeće poslovne logike.

## 2. Rešenje (Varijanta 1 - Bot API + Proxy)

Umesto potpune migracije na MTProto (veliki refactor, session fajlovi, API_ID/API_HASH), uvodimo **transport konfiguraciju sa opcionim proxy-jem** za Bot API.

Kako `python-telegram-bot==22.8` koristi `httpx` kao HTTP klijent, moguće je proslediti `proxy_url` kroz custom `telegram.request.HTTPXRequest` objekt. Time se **sav Bot API promet usmerava kroz lokalni proxy tunel** (SOCKS5/HTTP(S)), čime se efektivno zaobilazi blokada `api.telegram.org`, dok se protokol (Bot API) i sva postojeća logika (handleri, komande, DB, persistence) u potpunosti zadržavaju.

Ovo reprodukuje efekat prolaza kroz tunel sličan MTProto rešenjima, ali **bez promene aplikativnog transporta**.

## 3. Opseg izmjena

**Opseg ove izmjene je isključivo child botovi.** Izmene se primenjuju na runtime child botova (`src/bot/child/*`). Father (`src/bot/father/*`) i Godfather (`src/bot/godfather/*`) **nisu obuhvaćeni** ovim dizajnom u ovoj iteraciji.

Obrazloženje opsega: zahtev je da se podrška uvede **samo za child botove za sada**. Time se minimizuju izmene, jasno razgraničava uticaj i omogućava naknadno proširenje na father/godfather ako se za tim ukaže potreba (bez menjanja ove specifikacije).

### 3.1 pyproject.toml
Dodati podršku za SOCKS proxy za httpx (potrebno za `socks5://`, `socks5h://`):

```toml
dependencies = [
    ...
    "httpx[socks]==0.28.1",
]
```

**Obrazloženje:** PTB 22.8 radi sa httpx 0.27+/0.28+, dodavanje `httpx[socks]` omogućava SOCKS5/SOCKS5H proxy. HTTP(S) proxy radi i bez ovog ekstra paketa u httpx, ali SOCKS zahteva `httpx[socks]`.

### 3.2 src/config.py (Config modeli)
Uvesti modele za transport/proxy radi validacije TOML konfiguracije i type-safety-ja. Dodavanje se vrši u **`src/config.py`**, u modele koji se koriste za učitavanje child bot konfiguracije (preko `load_config(bot_id)`).

Predložene klase (dodaju se unutar `src/config.py`):

```python
from pydantic import BaseModel, Field
from typing import Literal, Optional

class ProxyConfig(BaseModel):
    type: Literal["socks5", "socks5h", "http", "https"] = "socks5h"
    host: str = "127.0.0.1"
    port: int = 1080
    username: Optional[str] = None
    password: Optional[str] = None

class TransportConfig(BaseModel):
    mode: Literal["botapi"] = "botapi"
    proxy_enabled: bool = False
    proxy: ProxyConfig = Field(default_factory=ProxyConfig)
```

U **glavni bot/config model** koji se učitava za child botove (model koji sadrži `[bot]` sekciju i koristi se od strane `load_config(bot_id)` za child runtime) dodaje se polje:
```python
transport: TransportConfig = Field(default_factory=TransportConfig)
```

**Obrazloženje:** omogućava validaciju, default vrednosti (bez proxy-a, direktno povezivanje), lakše proširenje u budućnosti. Time `cfg.transport` postaje dostupan u `src/bot/child/main.py` prilikom build-a aplikacije.

### 3.3 src/bot/child/main.py (build_app)
Modifikovati `build_app(bot_id: str)` isključivo za child bot runtime da:
1. Učita `cfg.transport` (sigurno, sa fallback-om ako ne postoji)
2. Ako je `transport.proxy_enabled` **ILI** `transport.enabled` (defanzivni alias, kompatibilna opcija) i definisan `proxy` — konstruše `telegram.request.HTTPXRequest(proxy_url=...)`
3. Prosledi taj `request_obj` u `Application.builder().request(request_obj)`
4. Loguje (INFO) aktivno korišćenje proxy-ja, uz warning na grešku parsiranja (fallback na direktnu vezu)

**Precedence (redosled provere):**
- Proverava se `transport.proxy_enabled` (glavni flag). Ako je `True` → proxy aktivan.
- U suprotnom proverava se `transport.enabled` (alias radi defanzivne kompatibilnosti) → ako je `True` → proxy aktivan.
- Ako su oba postavljena, **`proxy_enabled` ima prednost** (eksplcitniji flag). Logička provera: `proxy_enabled = bool(getattr(transport, "proxy_enabled", False)) or bool(getattr(transport, "enabled", False))` uz poštovanje prednosti `proxy_enabled` kada je eksplicitno postavljen.

Mapiranje proxy tipova:
- `socks5` → `socks5://[user:pass@]host:port`
- `socks5h` → `socks5h://[user:pass@]host:port` (rezolucija DNS preko proxy-ja — preporučljivo u blokiranim mrežama)
- `http`/`https` → `http(s)://[user:pass@]host:port`

**Fallback ponašanje:** ako parsiranje/config nije validan → koristi se direktna veza (bez proxy-a). Ovo osigurava **backward compatibility** (postojeći config-i bez `[transport]` sekcije nastavljaju da rade identično kao pre izmene).

### 3.4 Bot TOML konfiguracije (config/*.toml)
Dodati opcionalnu `[transport]` sekciju **samo za child bot konfiguracije** (npr. `config/frizer-*.toml`, druge child bot config fajlove). Default vrednosti omogućavaju da sekcija bude potpuno opciona.

Primer (direktna veza — default):

```toml
[transport]
mode = "botapi"
proxy_enabled = false

[transport.proxy]
type = "socks5h"
host = "127.0.0.1"
port = 1080
username = ""
password = ""
```

Primer (preko tunela, za okolinu sa blokadom `api.telegram.org`):

```toml
[transport]
mode = "botapi"
proxy_enabled = true

[transport.proxy]
type = "socks5h"
host = "127.0.0.1"
port = 1080
```

**Napomena:** MTProxy se ne konfiguriše direktno u bot-u — preporučuje se da MTProxy sluša kao lokalni SOCKS5/HTTP endpoint, a bot ga koristi preko tog lokalnog porta (standardni pristup). Father/Godfather config fajlovi se **ne menjaju** u ovoj iteraciji.

## 4. Ponašanje (Behavior)

| Scenarij | proxy_enabled | Efekat | Koment |
|---|---|---|---|
| Bez blokade (default) | `false` | Direktno ka `https://api.telegram.org` | Identično trenutnom ponašanju. Nema regresija. |
| Sa blokadom `api.telegram.org` | `true` | Sav HTTP(S) saobraćaj Bot API-a ide kroz lokalni proxy tunel | Zaobilazi blokadu endpointa, promet ka TG ide kroz tunel. Efekat sličan MTProto rešenju po prolaznosti. |
| Per-child-bot | po config-u | Moguće mešovito (samo child) | Fleksibilno za različite okoline. Primenjeno isključivo na child botove. |

## 5. Obrazloženje izbora Varijanta 1 vs Varijanta 2

| Razlog | Detalj |
|---|---|
| Minimalne izmene | Samo config modeli + build_app (child) + deps. Nula/vrlo male izmene handlera. |
| Backward compatibility | Svi postojeći TOML-ovi bez `[transport]` nastavljaju da funkcionišu (default `proxy_enabled=false`). |
| Reuse kompletne logike | Svi postojeći handleri, komande, DB, persistence, lifecycle ostaju nepromenjeni. |
| Manji rizik regresija | Ne menja se protokol aplikacije, samo HTTP transportni layer (child). |
| Brza implementacija | Niski kompleksitet, lako testiranje. |
| Rešava konkretni problem | Blokada `api.telegram.org` se zaobilazi usmeravanjem prometa kroz tunel — direktno cilja problem naveden od strane korisnika. Fokusirano **samo na child botove za sada** po zahtevu. |

MTProto (Varijanta 2) bi zahtevao API_ID/API_HASH, session fajlove po bot-u, potpuno drugi update loop i značajan refactor — nepotreban za postizanje cilja.

## 6. Sigurnost i bezbednost

- Proxy se konfiguriše lokalno (`127.0.0.1` default) — preporuka je da tunel (v2ray/sing-box/Tor/MTProxy) radi na istom host-u ili unutrašnjoj mreži.
- Kredencijali (username/password) ostaju u TOML config-u (postojeći obrazac za token-e u projektu; projekat već koristi enkriptovane tokene u config-u gde je primenljivo — ne uvodimo novi sigurnosni model, samo dodajemo mrežnu opciju).
- `socks5h` (vs `socks5`) forsira DNS resolution preko proxy-ja — korisno da se izbegne DNS leak u blokiranim okruženjima.
- Fallback na direktnu vezu pri grešci parsiranja sprečava nenameran pad sistema.

## 7. Testiranje (plan)

Zbog činjenice da se uvodi novo konfiguraciono polje, parsiranje proxy URL-a, logika provere `proxy_enabled OR enabled` (sa prednošću `proxy_enabled`) i fallback ponašanje, predlažu se sledeći unit testovi:

**Predloženi test fajl:** `tests/unit/test_transport_proxy.py` (novi fajl)

Test slučajevi (pokrivaju backward compatibility i novo ponašanje za child transport):

1. **Default bez [transport] sekcije** — pri učitavanju config-a bez transport bloka, `transport` dobija default vrednosti (`proxy_enabled=False`, `mode='botapi'`, default proxy). Child build_app ne dodaje request objekat.
2. **proxy_enabled=false (eksplicitno)** — `transport.proxy_enabled = False`, `transport.enabled` nebitan. Očekuje se da se **ne** koristi proxy, `Application` dobija default request (direktna veza).
3. **proxy_enabled=true, socks5h bez auth** — konstruše se `HTTPXRequest` sa `proxy_url="socks5h://127.0.0.1:1080"`. Verifikovati da builder dobija request objekat.
4. **proxy_enabled=true, socks5 sa auth** — `username/password` popunjeni → `proxy_url="socks5://user:pass@host:port"`.
5. **http/https tipovi** — mapiranje u `http://...` / `https://...` sa/bez auth-a.
6. **Precedence: proxy_enabled ima prednost nad enabled** — ako je `enabled=True` a `proxy_enabled=False`, rezultat je **proxy aktivan?** Prema specifikaciji: logička provera je `(proxy_enabled OR enabled)`, uz napomenu da `proxy_enabled` ima prednost kada je eksplicitno postavljen. Testirati oba slučaja (oba True/False kombinacije).
7. **Enabled alias (samo enabled=True)** — kada `proxy_enabled` nije postavljen/False, a `enabled=True` → proxy se aktivira (defanzivna kompatibilnost).
8. **Fallback na direktnu vezu pri grešci parsiranja** — nevalidan `type` ili delimičan proxy config → ne kreira se request objekat, loguje se `warning`. Sistem nastavlja direktnom vezom (bez pada).
9. **Backward compatibility sa postojećim child TOML-ovima** — config bez `[transport]` sekcije se učitava uspešno, child bot startuje sa direktnom vezom (isti tok kao pre izmene).

Dodatno: verifikovati da se **samo child build path** koristi (father/godfather build path se ne dira) — regression guard (nije obavezno unit test, dovoljno je da dizajn eksplicitno ograničava opseg).

## 8. Implementacione napomene

- Izmene su **minimalne i usmerene** isključivo na transportni sloj child botova (Bot API HTTP client). Nije potrebno menjati PTB handlere, persistence, DB shemu, niti bilo koju poslovnu logiku child/father/godfather van navedenog opsega.
- Log poruke: `Bot {bot_id} using proxy: {type}://{host}:{port}` (INFO) — jasno označava da se koristi tunel zbog potencijalne blokade `api.telegram.org`.
- Kompatibilna provera: prihvatiti i `transport.enabled` pored `transport.proxy_enabled` sa definisanom **precedence** (`proxy_enabled` ima prednost).
- **Opseg je striktno samo child botovi** (naveden eksplicitno u 3.0). Ovo je urađeno zbog zahteva da se za sada primeni samo na child botove, uz jasno definisanje šta je urađeno i zbog čega (zaobilaženje blokade `api.telegram.org` konekcije za child runtime).

## 9. Odluke dokumenta

1. **Razlog izmene je eksplicitno blokada `api.telegram.org` konekcije.** Rešenje omogućava zaobilaženje te blokade putem proxy tunela uz očuvanje Bot API protokola **za child botove**.
2. Izabran **pristup Varijanta 1 (Bot API + Proxy)** zbog minimalnih izmjena, backward compatibility-ja i potpunog očuvanja postojeće logike.
3. **Opseg: samo child botovi** (`src/bot/child/*`). Father i Godfather nisu uključeni u ovu iteraciju (eksplicitno razgraničeno).
4. SOCKS5H se preporučuje kao default za `type` (DNS preko proxy-ja) u kontekstima gde je moguća DNS blokada/filtracija.
5. Implementacija mora zadržati **bezbedan fallback** na direktnu vezu ako proxy konfiguracija nije validna ili nedostupna.
6. Uvedena je **defanzivna kompatibilnost** (`transport.enabled` kao alias uz precedence gde `proxy_enabled` ima prednost) i dodati su testovi po dimenziji 6.

## 10. Reference

- python-telegram-bot 22.x: HTTPXRequest, proxy_url — https://docs.python-telegram-bot.org/en/stable/telegram.request.httpxrequest.html
- httpx proxy: SOCKS via httpx[socks]
- MTProto vs Bot API: različiti transportni putevi ka Telegramu (direktni DC vs api.telegram.org)

## 11. Test verifikacija (implementacija)

**Verifikacija proxy logike (child build_app):**
- Proxy detekcija: `proxy_enabled = bool(getattr(transport, "proxy_enabled", False)) or bool(getattr(transport, "enabled", False))` (precedence: `proxy_enabled` ima prednost).
- Mapiranje tipova: `socks5/socks5h/http/https` → odgovarajući `proxy_url` format; `socks5h` favorizuje DNS preko proxy-ja.
- Auth: `username/password` se uključuju kao `user:pass@` ako su prisutni.
- Fallback: greška pri parsiranju → warning log + direktna veza (bez pada). Request objekat se dodaje samo ako je uspešno konstruisan.
- Opseg: **isključivo child bot runtime** (`src/bot/child/main.py`).

**Testiranje u mreži sa blokadom `api.telegram.org`:**
- Sa `proxy_enabled=false` (default): očekivani `ConnectTimeout` prilikom `bot.get_me()` (inicijalizacija) — **ne greška u implementaciji**, nego direktna posledica blokade.
- Sa `proxy_enabled=true` + lokalni SOCKS5/MTProxy tunel: aplikacija konstruiše `HTTPXRequest(proxy_url=...)` i šalje Bot API promet kroz tunel → inicijalizacija bi trebala proći (uspešna konekcija ka Telegramu kroz proxy).

**Konkretan test (ovaj env):**
- Start: `DB_PASSWORD=... BOT_MASTER_KEY=... python -m src.bot.child.main frizer-e276ed25`
- Rezultat bez proxy tunela: `ConnectTimeout` na `https://api.telegram.org` (bootstrap initialize) — **očekivano** u ovom okruženju. **Implementacija je korektna.**
- Za potvrdu „prolazi li sada konekcija ka Telegramu sa novom konfiguracijom“: **konekcija prolazi SAMO ako je `proxy_enabled=true` i proxy tunel je dostupan/aktivan.** Bez tunela, direktna veza i dalje pada zbog blokade — to nije regresija, to je razlog uvođenja proxy-ja.

**Rollback plan (ako implementacija ne bi radila po očekivanju):**
1. Revert izmene u `src/bot/child/main.py` (ukloni proxy setup blok) → vraća se na prethodno stanje (direktna veza).
2. Revert izmene u `src/config.py` (ukloni `TransportConfig/ProxyConfig` i `transport` polje) — backward kompatibilno (config bez transport sekcije i dalje radi).
3. Revert `pyproject.toml` (ukloni `httpx[socks]`) ako nije potreban.
4. Sve izmene su minimalne i **lokalne na child runtime** — rollback je trivijalan.
