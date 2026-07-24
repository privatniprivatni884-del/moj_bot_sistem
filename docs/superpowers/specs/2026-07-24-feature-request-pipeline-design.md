# Feature Request Pipeline — Design Spec

## Problem

Child bot detektuje kada klijent traži nešto što bot ne podržava (npr. "Mogu li platiti
karticom?", "Zakaži za dvoje"). Ovi zahtevi se loguju u child-ovu `feature_requests` tabelu,
ali nikada ne stižu do Father Bota — vlasnik nema uvid, Father ne može da agregira trendove.

## Cilj

Uspostaviti pipeline: Child → Father → Godfather.  
Child vodi sopstvenu statistiku. Father periodično preuzima i agregira. Godfather prikuplja
od svih Father-a.

## Postojeće komponente

### Child (src/models/child.py)
- `FeatureRequest`: `owner_id`, `request_type`, `description`, `is_sent_to_father`
- `log_feature_request()` (src/services/feature_request.py) — čuva u child DB
- `_detect_feature_request()` (src/handlers/unmet_demand.py) — prepoznaje obrasce

### Godfather (src/models/godfather.py)
- `FeatureRequestLog`: `father_bot_id`, `child_bot_id`, `request_type`, `description`, `is_implemented`
- `POST /api/feature-request` endpoint — već postoji

## Novi model — Father

U `father` šemu dodati:

```python
class FeatureRequest(Base):
    __tablename__ = "feature_requests"
    __table_args__ = {"schema": FATHER_SCHEMA}

    id: int (PK)
    child_bot_id: str
    request_type: str          # "online_payment", "group_booking", itd.
    description: str
    times_requested: int       # broj puta traženo, default 1
    first_requested_at: datetime
    last_requested_at: datetime
    is_sent_to_godfather: bool # da li je prosleđeno Godfather-u
```

## Flow: Pull (primarni)

1. **Father background loop** — novi `_feature_request_pull_loop`, svakih 3600s (1h)
2. Za svaki aktivan child bot u `BotRegistry`:
   - Izvedi schema name iz `bot_id` (isti obrazac kao backup: `bot_id.replace("-", "_")`)
   - `SET search_path TO <child_schema>`
   - Query: `SELECT * FROM feature_requests WHERE is_sent_to_father = FALSE`
   - Za svaki red:
     - UPSERT u Father-ovu `feature_requests` tabelu:
       - Ključ: `(child_bot_id, request_type)`
       - Ako postoji → `times_requested += 1`, `last_requested_at = max(last, fr.created_at)`
       - Ako ne postoji → INSERT
     - UPDATE child-ov original: `is_sent_to_father = TRUE`
3. Reset `search_path` na `father`

## Flow: Push (fallback)

1. Nakon `log_feature_request()` u child-u, child pokušava HTTP POST:
   - URL: `http://<father_host>:8001/api/feature-request`
   - Body: `{ child_bot_id, request_type, description, bot_id }`
2. Father endpoint:
   - Prima payload
   - UPSERT u Father-ovu `feature_requests` tabelu (isti ključ)
   - Vraća 200 OK
3. Ako push ne uspe (Father nedostupan) → child ništa ne radi; pull će pokupiti kasnije

## Agregacija

Father-ova tabela je agregirana po `(child_bot_id, request_type)`:
- `times_requested` se incrementuje
- `last_requested_at` se ažurira na `max(last, nova.created_at)`
- `description` ostaje originalni (prvi put); agregacija se vidi kroz `times_requested`

## Slanje ka Godfather-u

- Postojeći `POST /api/feature-request` na Godfather-u prima od Father-a
- Father šalje:
  - Kad se desi novi feature request (push)
  - Ili periodično za bulk unsent
- Godfather čuva u `FeatureRequestLog` sa `father_bot_id` i `child_bot_id`

## Testovi

- Pull loop: mock child schema, verifikuj UPSERT + is_sent_to_father update
- Push: mock HTTP, verifikuj poziv i payload
- Agregacija: dupli request istog tipa → times_requested = 2
- Fallback: push fail → pull kasnije pokupi
