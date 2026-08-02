# Father → Godfather Data Forward

> Datum: 2026-07-27
> Status: Specifikacija

---

## 1. Opis

Father Bot trenutno prima podatke od child botova (dnevni izveštaji, feature requestovi), ali ih nikada ne prosleđuje Godfather Bot-u. Ova specifikacija definiše mehanizam za forward-ovanje podataka iz Father-a u Godfather, sa API-first, DB-fallback strategijom.

---

## 2. Podaci koji se forward-uju

### System Report (agregirani)

| Polje | Izvor (Father) | Odredište (Godfather) |
|-------|---------------|----------------------|
| `father_id` | Father-ov identifikator | `SystemReport.father_id` |
| `total_bots` | COUNT iz `BotRegistry` | `SystemReport.total_bots` |
| `active_bots` | COUNT WHERE `is_active=true` | `SystemReport.active_bots` |
| `total_appointments` | SUM iz `DailyReport` (today) | `SystemReport.total_appointments` |
| `total_revenue` | SUM iz `DailyReport` (today) | `SystemReport.total_revenue` |
| `total_clients` | SUM unique clients (today) | `SystemReport.total_clients` |
| `trends` | JSON string sa trendovima | `SystemReport.trends` |

**Frekvencija:** Svakih 3600s (1h), pokreće background task u Father Bot-u.

### Feature Request

| Polje | Izvor (Father) | Odredište (Godfather) |
|-------|---------------|----------------------|
| `father_id` | Father-ov identifikator | `FeatureRequestLog.father_bot_id` |
| `child_id` | Child bot ID | `FeatureRequestLog.child_bot_id` |
| `request_type` | `FeatureRequest.request_type` | `FeatureRequestLog.request_type` |
| `description` | `FeatureRequest.description` | `FeatureRequestLog.description` |

**Frekvencija:** Na prilivu — čim Father primi FeatureRequest od child bota.

---

## 3. Strategija API-first, DB-fallback

```
1. Pokušaj HTTP POST ka Godfather API-ju
   - Timeout: 3 sekunde
   - Header: X-API-Key = BOT_MASTER_KEY
2. Ako uspe → loguj "forwarded via API", označi kao poslato
3. Ako ne uspe (timeout, connection refused, 5xx):
   → Direktan INSERT u godfather SQL šemu (isti PostgreSQL, drugi schema)
4. Ako i DB fail-uje → loguj grešku, ne gubi podatke (ostaju u Father bazi)
```

---

## 4. Fajl struktura

### `src/services/godfather_client.py`

HTTP klijent za komunikaciju sa Godfather API-jem.

```
async def post_system_report(father_id, total_bots, active_bots, total_appointments,
                              total_revenue, total_clients, trends="") -> bool
async def post_feature_request(father_id, child_id, request_type, description) -> bool
```

Interno: koristi `aiohttp.ClientSession`, targetira `GODFATHER_API_URL` (default `http://127.0.0.1:8002`).

### `src/services/godfather_forwarder.py`

Business logika za forward-ovanje.

```
async def forward_system_report(app) -> dict  — agregira + šalje + vraća status
async def forward_pending_feature_requests(app) -> list[dict] — šalje neposlate + vraća listu statusa
```

Agregacija: čita `DailyReport` i `BotRegistry` iz father šeme, formira SystemReport, šalje.
Feature requests: čita `FeatureRequest` gde je `is_sent_to_godfather=False`, šalje, markira kao poslato.

### `src/father/routes/forwarder.py`

Endpointi za ručno pokretanje:

| Endpoint | Method | Opis |
|----------|--------|------|
| `/api/forward/system-report` | POST | Ručno pokreće forward system report-a |
| `/api/forward/feature-requests` | POST | Ručno pokreće forward pending feature request-a |

### `src/database.py` — novi helper

```
def get_godfather_sessionmaker(cfg: DatabaseConfig) -> async_sessionmaker
```

Koristi isti database URL, ali targetira `schema="godfather"`.

---

## 5. Konfiguracija

Dodati u `config.toml` (Father-ov config):

```toml
[godfather]
api_url = "http://127.0.0.1:8002"
api_key = "${BOT_MASTER_KEY}"
db_schema = "godfather"
forward_interval_seconds = 3600
```

---

## 6. Model promene

- `FeatureRequest.is_sent_to_godfather` — već postoji, sada se koristi (bio mrtav kod)

---

## 7. Testovi

### Unit testovi

| Test | Opis |
|------|------|
| `test_post_system_report_success` | HTTP 200 → vraća True |
| `test_post_system_report_failure` | HTTP 500 → vraća False (pada na DB fallback) |
| `test_post_system_report_timeout` | Timeout → vraća False |
| `test_post_feature_request_success` | HTTP 200 → vraća True |
| `test_forward_system_report_aggregates` | Proverava da li agregira DailyReport-ove ispravno |
| `test_forward_pending_feature_requests` | Šalje samo one sa `is_sent_to_godfather=False` |
| `test_forward_marks_as_sent` | Posle uspešnog forward-a, markira `is_sent_to_godfather=True` |
| `test_ne_šalje_prazan_report` | Ako nema podataka, ne šalje |

### Integracioni testovi

| Test | Opis |
|------|------|
| `test_db_fallback_inserts_directly` | Kada API padne, podaci se upisuju direktno u godfather šemu |
| `test_postojeca_father_ruta_ne_puca` | Regresija — `/api/report` i dalje radi |

---

## 8. Kriterijum "DONE"

- [ ] `godfather_client.py` — HTTP klijent sa timeout-om i error handling-om
- [ ] `godfather_forwarder.py` — agregacija + forward logika
- [ ] Background task u Father-u (forward svakih 3600s)
- [ ] Feature request forward na prilivu
- [ ] DB fallback (direktan INSERT u godfather šemu)
- [ ] `get_godfather_sessionmaker()` helper
- [ ] Endpointi za ručno pokretanje (`/api/forward/*`)
- [ ] `is_sent_to_godfather` se koristi (prestaje biti mrtav kod)
- [ ] Svi testovi prolaze
- [ ] `context.md` ažuriran
- [ ] Backlog ažuriran
