# F6-8: Father Bot orkestracija (limit, spawn, health, takeover) — Dizajn

Datum: 2026-08-23
Status: Realizovano (2026-08-23, main) (grana `feat/f6-8-orchestracija`)
Odluka: Pristup A — orkestrator živi u godfather procesu.

## Kontekst i problem

Danas postoji tačno jedan father (`father1`, port 8001, šema `father`) sa
hardkodovanim konstantama:

- `FATHER_API_URL = "http://127.0.0.1:8001"` (`src/services/registry_client.py:17`) —
  svi childovi udaraju na isti URL bez obzira na konfig.
- Father je single-instance: `FATHER_PORT` hardkodiran, šema `FATHER_SCHEMA`
  hardkodirana (`src/bot/father.py`), DB config se čita iz `config/config.toml`.
- Limit broja botova po fatheru NE POSTOJI nigde.
- Takeover endpoint postoji u fatheru (`POST /api/takeover/{bot_id}`,
  `src/father/routes/bots.py:321`) ali ga niko ne poziva.
- Ako father padne, childovi nastavljaju da rade (offline-safe), ali niko ne
  preuzima koordinaciju i nema oporavka topologije.

Cilj: godfather sam upravlja populacijom fathera — bira fathera pri kreiranju
bota, kreira novog kad se dostigne limit, prati zdravlje i preusmerava botove
kad father padne.

## Odluke (dogovoreno sa vlasnikom)

| Pitanje | Odluka |
|---|---|
| Opseg | Puna trilogija: limit+spawn, health monitoring, takeover |
| Takeover semantika | Re-parent: kopiraj redove drugom fatheru, ažuriraj child TOML-ove; child procesi se ne diraju |
| Kreiranje novog fathera | Godfather spawn-uje subprocess (radi i na WSL-u bez systemd-a) |
| Liveness | Aktivni ping `/health` primarno; `last_report_at` starenje samo kao sekundarni prikaz |

## 1. Preduslov — child `[father]` konfig sekcija

Novi model u `src/config.py`:

```python
class FatherConfig(BaseModel):
    api_url: str = "http://127.0.0.1:8001"
```

`Config` dobija `father: FatherConfig = Field(default_factory=FatherConfig)` —
postojeći TOML-ovi bez `[father]` sekcije rade nepromenjeni.

`src/services/registry_client.py`: funkcije koje komuniciraju sa fatherom
(`register_with_father`, `send_analytics_to_father`, agregacija i event forward)
dobijaju parametar `father_api_url: str | None = None`; `None` pada na današnju
konstantu. Živi pozivalac je samo `register_with_father`
(`src/bot/child/startup.py:80`) — on prosleđuje `cfg.father.api_url`; ostale
funkcije modula danas nemaju pozivaoce (dead-code kandidati, van opsega).
Fallback konstanta se uklanja dupliranje: `registry_client` importuje default
vrednost iz `src.config.FatherConfig` (jedan izvor istine).

## 2. Father multi-instance

`src/bot/father.py`:

- `main(argv)` parsira `--father-id` (default `father1`), `--port`
  (default `8001`), `--schema` (default `father`). Defaulti = današnje ponašanje,
  pa systemd `father-bot` unit ostaje netaknut. `create_app` zadržava
  pozivanje bez argumenata (`create_app()` ≡ `create_app("father1", 8001,
  "father")`) — postojeći testovi (`tests/unit/test_father_engine.py`) rade
  nepromenjeni.
- `create_app(father_id, port, schema)` — `_init_db` gradi `db_cfg` sa datim
  `db_schema`, `init_schema(engine, schema)` i filtriranje tabela po šemi već
  postoje (`src/bot/father.py:58-60`), samo se parametrizuju.

`FatherRegistry` (godfather šema, `src/models/godfather.py`) dobija kolone:
`port: Integer | None`, `schema_name: String(63) | None`,
`managed_by: String(20)` ("static"|"orchestrator", default "static"),
`fail_count: Integer` default 0. Postojeći `father1` registruje se kao static.

Alembic migracija za nove kolone (postgres).

## 3. Limit + izbor fathera pri kreiranju bota

- `GodfatherConfig.max_bots_per_father: int = 10` (godfather TOML).
- Novi `src/godfather/orchestrator.py::pick_father(db_cfg)` → aktivni father
  (`is_active`, status != dead/failed) sa najmanje botova ispod limita;
  vraća `(father_id, api_url, db_schema)` ili `None`.
- `create_bot` (`src/services/bot_publisher.py`) pre upisa BotRegistry reda:
  `pick_father()`; upis ide u **njegovu** šemu; child TOML dobija
  `[father] api_url = <taj url>`. Bez odluke o fatheru upis se ne dešava.
  `create_config` (`scripts/create_bot.py:19`) dobija parametar
  `extra_sections: dict | None = None` koji se merge-uje u TOML pre upisa —
  publisher prosleđuje `{"father": {"api_url": ...}}`.
- Ako je `pick_father()` vratio `None` → sinhron
  `await spawn_father()` → ponovni izbor. Ako i spawn ne uspe → greška kreiranja
  bota (jasna poruka, bez delimičnog stanja).

## 4. Spawner

`orchestrator.spawn_father(db_cfg)`:

1. Nađe prvi slobodan port od 8001 nadole (bind probe na 127.0.0.1).
2. `schema_name = father_id` (npr. `father2`).
3. INSERT `FatherRegistry(status="starting", managed_by="orchestrator",
   port=..., schema_name=...)`.
4. `asyncio.create_subprocess_exec(sys.executable, "-m", "src.bot.father",
   "--father-id", fid, "--port", str(port), "--schema", schema)`.
5. Poll `/health` do 15s → 200 ⇒ `status="active"`; timeout/exit ⇒
   cleanup: ubi proces ako živ, obriši red, vrati grešku.

Restart politika (u health loopu): managed father čiji je proces mrtav a status
je `active` se restartuje, max 3 restarta / 10 min; prekoračenje ⇒
`status="failed"` (alert u log).

**Shutdown godfathera:** `on_cleanup` šalje SIGTERM svim spawnovanim
(`managed_by="orchestrator"`) father procesima i čeka do 5s, zatim SIGKILL;
`status` se postavlja na `"stopped"` u registru. Static fatheri se ne diraju.
Posle restarta godfathera health loop prvim pingom koriguje stanje mrtvih
instanci (`dead`).

## 5. Health loop + takeover

Background asyncio task startovan iz godfather `create_app` (isti obrazac kao
postojeće pozadinske petlje):

- Svake 30s ping svakog fathera sa statusom active/starting:
  `GET {api_url}/health`, timeout 5s.
- Uspeh ⇒ `fail_count = 0`; neuspeh ⇒ `fail_count += 1`.
- `fail_count >= 3` ⇒ `status = "dead"` ⇒ **takeover flow**:
  1. Izbor cilja: najzdraviji aktivni father ispod limita; ako nema —
     `spawn_father()` prvo.
  2. Kopiraj BotRegistry redove palog fathera (bot_id, token_encrypted,
     owner_telegram_id, template, status) u ciljevu šemu (idempotentno po
     bot_id — preskoči postojeće).
  3. Ažuriraj `config/<bot_id>.toml` `[father].api_url` na cilj.
  4. Pali: `status="dead"`, `child_bot_count=0`; cilj: `child_bot_count` update.
  5. Log alert sa sumarijom.
- Uspešan health check nakon `dead` ne vraća starog fathera automatski —
  on ostaje `dead` do ručne intervencije (jednostavnost, izbegnut flip-flop).
- `last_report_at` starenje: samo prikaz (status/dashboardski tekst), bez akcije.

**Dokumentovano ograničenje:** radni child procesi zadržavaju stari URL do
sledećeg restarta — novi father ionako ima kopirane redove, tako da registracija
pri restartu uspeva. Child botovi su offline-safe pa im rad ne puca u međuvremenu.

## 6. Edge slučajevi

- PG down tokom spawna → spawn cleanup briše red; create_bot vraća grešku.
- Nema živog fathera za takeover → spawn novog pre kopiranja; ako i to padne →
  botovi ostaju na dead fatheru, alert.
- Child TOML bez `[father]` → default konstanta (kompatibilnost).
- Port sudar (drugi proces na portu) → bind probe preskače zauzet port.
- Ručni father (static) se NE restartuje ni ne spawn-uje umesto njega — samo mu
  se meri zdravlje; takeover važi i za njega (kopiranje redova), ali se proces
  ne dira.

## 7. Testiranje

- Unit (SQLite): `pick_father` (prazno/pod limitom/preko), spawn (mock
  subprocess + mock health), health tranzicije fail_count→dead, takeover
  kopiranje redova + TOML update, restart politika brojanja.
- Integration (ATTACH obrazac iz F5-10): dva father instance nad istim SQLite
  fajlom; kreiranje bota prelazi na drugog fathera nakon punjenja limita;
  end-to-end takeover flow sa "mrtvim" (ugašenim) fatherom.

## Van opsega

- Telegram interfejs za orkestraciju (komande tipa /fathers, /takeover).
- Migracija radnih child procesa bez restarta (reload/SIGHUP).
- Auto-recovery dead fathera.
