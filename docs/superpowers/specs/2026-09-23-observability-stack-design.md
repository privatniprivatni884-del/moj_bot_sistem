# Observability Stack: Metrics + Circuit Breaker + Timeout + Retry + Cost Budget (SI-6/7 v1-6, v1-7, v1-8, v1-10, v1-11, v1-15)

**Status:** 📋 Planirano  
**Prioritet:** Visok  
**Datum:** 2026-09-23  
**Autor:** Brainstorming session  
**Baziran na:** SI-6/7 Model Selection Optimizer (2026-09-03), SI-1 Per-Bot Cost Amendment (2026-08-31), SI-3 Proactive KB (2026-08-28), SI-3-v2 Quality Gates (2026-09-22), SI-5 v2 Multi-Armed Bandit (2026-09-02)

> **Van opsega (v1-9 — LLM judge fallback):** Nije uvrštena. Razlog, obim i odluke koje treba doneti zabeleženi su kao sledeća backlog stavka (⚠️ zavisna od ovog stacka): `backlog.md` → "SI-6/7-v1-9 LLM judge fallback (heuristic) — odložena (2026-09-23)".

---

## 1. Cilj

Unaprediti i centralizovati operativnu vidljivost i otpornost sistema u skladu sa SI-6/7 v1-6..v1-11:
- **Prometheus Metrics** - standardizovan set metrika kroz ceo sistem (pull + pushgateway)
- **Circuit Breaker v2** - HALF-OPEN stanje + recovery timeout + Prometheus export + alerting
- **Timeout / Deadline propagation** - konzistentno vremensko ograničenje kroz call chain
- **Retry Policy v2** - komponentno-specifični retry politici (KB, LLM, DB, HTTP, eval_gate)
- **Cost Budget** - per-variant + global dnevni limit sa alerting na sva tri kanala

---

## 2. Tehnička Arhitektura

### Opcija C: Hybrid (odobreno u brainstorming sesiji)

Centralni registry + config, implementacije gde se koriste.

```
src/father/observability/
├── __init__.py              # public exporti
├── metrics.py               # SHARED CollectorRegistry, definicije metrika, /metrics handler
├── pushgateway.py           # Pushgateway klijent za cron/batch job-ove
├── circuit_breaker.py       # CircuitBreaker v2 (Half-Open) + Prometheus export
├── retry.py                 # RetryPolicy + klasifikacija grešaka + async wrapper
├── timeout.py               # DeadlineContext propagacija
├── cost_budget.py           # Per-variant + global budget, alerting
└── alerts.py                # AlertNotifier: log + Alertmanager + Slack/Telegram
```

**Komponentne implementacije ostaju tamo gde se koriste** i samo importuju iz `observability`:
- `src/father/groq_client.py` — LLM client dobija timeout + retry + metrics hook
- `src/father/selfimprove/kb_retry.py` — zadržava poslovnu logiku, koristi `retry.get_policy("kb")`
- `src/crews/godfather/cost_tracker.py` — integriše `CostBudget`, exportuje cost metrike
- `src/crews/godfather/circuit_breaker.py` — migrira na v2 (ili dele)
- `src/father/selfimprove/bandit_allocator.py` — exportuje reward/allocation metrike
- `src/father/selfimprove/eval_gate.py` — exportuje eval gate metrike

---

## 3. Prometheus Metrics

### 3.1 Registry i endpoint

- **Shared `CollectorRegistry`** u `src/father/observability/metrics.py` (singleton).
- **Pull endpoint:** `GET /metrics` na postojeći aiohttp father app (port 8001) — `prometheus_client.generate_latest(REGISTRY)`, content-type `text/plain; version=0.0.4`.
- **Pushgateway:** za cron/batch (kratkotrajni) job-ove — `push_to_gateway(PUSHGATEWAY_URL, job=..., registry=REGISTRY)`.
- **Zavisnost:** `prometheus-client` u `pyproject.toml`.

### 3.2 Metrics Taxonomy

| Metric | Tip | Labels | Izvor |
|--------|-----|--------|-------|
| `llm_requests_total` | Counter | `agent_role, model, status` | LLM calls (groq_client, crews) |
| `llm_request_duration_seconds` | Histogram | `agent_role, model` | LLM latency (buckets incl. p50/p95/p99) |
| `llm_tokens_total` | Counter | `agent_role, model, direction` | token usage |
| `llm_cost_usd_total` | Counter | `agent_role, model` | AiCostLog write |
| `llm_errors_total` | Counter | `agent_role, model, error_type` | error klasifikacija |
| `circuit_breaker_state` | Gauge | `circuit_name` | 0=closed, 1=half_open, 2=open |
| `circuit_breaker_rejections_total` | Counter | `circuit_name, reason` | CB rejection |
| `circuit_breaker_recovery_probes_total` | Counter | `circuit_name, result` | half-open probes |
| `retry_attempts_total` | Counter | `component, classification` | retry wrapper |
| `retry_duration_seconds` | Histogram | `component` | vreme do uspeha |
| `timeout_exceeded_total` | Counter | `component, operation` | DeadlineExceeded |
| `cost_budget_exceeded_total` | Counter | `scope, experiment_id` | budget breach |
| `llm_daily_cost_usd` | Gauge | `scope, experiment_id` | CostTracker daily |
| `bandit_reward` | Histogram | `experiment_id, variant_id, reward_type` | bandit rewards |
| `bandit_allocation_ratio` | Gauge | `experiment_id, variant_id` | allocation share |
| `eval_gate_duration_seconds` | Histogram | `variant_id, gate_type` | eval gate latency |
| `eval_gate_pass_rate` | Gauge | `variant_id, gate_type` | eval gate kvalitet |
| `golden_set_coverage_ratio` | Gauge | `golden_set_name` | pokrivenost golden seta |
| `queue_depth` | Gauge | `queue_name` | AsyncQueue / DLQ / KB queue |
| `queue_processing_latency_seconds` | Histogram | `queue_name` | queue procesiranje |
| `dependency_latency_seconds` | Histogram | `dependency` | openrouter/db/redis |
| `dependency_errors_total` | Counter | `dependency, error_type` | unutrašnji dependency failures |
| `resource_cpu_usage_percent` | Gauge | `process` | `process_cpu_utilization` |
| `resource_memory_bytes` | Gauge | `process` | RSS |
| `db_connection_pool_usage` | Gauge | `pool_name` | SQLAlchemy pool |
| `llm_latency_percentile` | Summary | `agent_role, model` | p50/p95/p99 (sintetički) |

**Nije eksplicitno dodato:** HTTP requester latency za inbound zahteve (van scope-a; postojeći route metrika se ne menja).

---

## 4. Circuit Breaker v2 (Half-Open)

### 4.1 Stanja i tranzicije

```
CLOSED ──(threshold breach)──▶ OPEN ──(recovery_timeout)──▶ HALF_OPEN
  ▲                              │                              │
  │                              │                              │
  └────(probe success × N)───────┘        ┌──(probe failure)──▶ OPEN
                                            HALF_OPEN ─(probe success×N)──▶ CLOSED
```

### 4.2 API

```python
# src/father/observability/circuit_breaker.py
@dataclass
class CircuitBreakerConfig:
    rejection_threshold: float = 0.8
    error_threshold: float = 0.10
    cost_limit: float = 0.50
    window_size: int = 100
    half_open_probe_count: int = 3          # probes u HALF_OPEN
    half_open_success_threshold: int = 2    # na koliko success se vraća CLOSED
    recovery_timeout_seconds: int = 60      # OPEN → HALF_OPEN nakon ovog taimauta

class CircuitBreaker:
    # name je DEFAULT-OBAVEZAN ali keyword — NE sme biti prvi pozicioni param.
    def __init__(self, name: str | None = None, config: CircuitBreakerConfig | None = None, registry=None, *, circuit_name: str | None = None): ...
    # Backward-compat: CircuitBreaker(CircuitBreakerConfig()) (weekly_review.py:76 + 4 testa u
    # test_crews_circuit_breaker.py) MORA nastaviti da radi:
    #   - ako je prvi arg CircuitBreakerConfig → config=arg, name="default"
    #   - ako je prvi arg str → name=arg
    def allow(self) -> bool: ...                 # True ako je dozvoljen poziv; inače raises CircuitOpenError
    def record_decision(self, status: str) -> None: ...
    def record_cost(self, cost: float) -> None: ...
    def record_error(self) -> None: ...
    def record_success(self) -> None: ...
    def status(self) -> dict: ...                # state, reason, timeout_remaining
    def _emit_metrics(self) -> None: ...         # gauge + counters
```

**AMANDMAN (2026-09-23, design-gap-review nalaz #2):**
- Postojeći pozivni oblik `CircuitBreaker(CircuitBreakerConfig())` mora ostati kompatibilan — koristi ga `src/crews/godfather/weekly_review.py:76` (`CircuitBreaker(CircuitBreakerConfig())`, pozicioni!) i 4 testa u `tests/unit/test_crews_circuit_breaker.py` (initial/rejection/cost/error).
- Rešenje: prvi pozicioni parametar prima `CircuitBreakerConfig | str | None`; ako je `CircuitBreakerConfig` → prepisuje `config`, `name="default"`. Postojeći testovi ostaju green bez izmena.
- `name`/`circuit_name` rezolucija: `circuit_name or name or "default"` — koristi se za labelu `circuit_name`.

### 4.3 Prometheus export

- `circuit_breaker_state{circuit_name}` → 0/1/2 na svaku tranziciju
- `circuit_breaker_rejections_total{circuit_name, reason}` na svaki `CircuitOpenError`
- `circuit_breaker_recovery_probes_total{circuit_name, result}` na svaki half-open probe

### 4.4 Instance-и

| circuit_name | Lokacija | Config (env) |
|--------------|----------|--------------|
| `llm` | groq_client + crews | `CB_LLM_*` |
| `optimizer` | optimizer_ops | `CB_OPTIMIZER_*` |
| `eval_gate` | eval_gate | `CB_EVAL_GATE_*` |
| `kb` | proactive_kb / review_ops | `CB_KB_*` |

---

## 5. Timeout / Deadline Propagation

### 5.1 API

```python
# src/father/observability/timeout.py
class DeadlineExceeded(Exception): ...

class DeadlineContext:
    def __init__(self, deadline: float): ...          # absolute epoch
    @property
    def remaining(self) -> float: ...                  # max(0, deadline - now)
    def check(self) -> None: ...                       # raises DeadlineExceeded
    def child(self, margin: float = 1.0) -> "DeadlineContext": ...  # za downstream poziv

def asyncio_timeout(dc: DeadlineContext) -> asyncio.timeout:  # context manager wrapper
```

### 5.2 Ugradnja

- **LLM pozivi** (`chat_completion`): obmotani `asyncio.timeout(dc.remaining)`; timeout → klasifikovano kao transient, retry.
- **DB pozivi**: SQLAlchemy `pool_timeout` + timeouts po operaciji.
- **eval_gate**: `_judge_response` dobija DeadlineContext; kasni judge call ne blokira ceo gate.
- **Cron job-ovi**: deadline `now + timeout` na ulaz u job.

---

## 6. Retry Policy v2

### 6.1 API

```python
# src/father/observability/retry.py
@dataclass
class RetryPolicy:
    max_retries: int = 3
    base_delay: float = 1.0          # sekunde
    max_delay: float = 60.0          # sekunde
    exp_base: float = 2.0            # eksponencijalni expo
    jitter: bool = True              # full jitter
    timeout: float = 30.0            # sekunde, per-attempt

POLICIES: dict[str, RetryPolicy] = {
    "kb":       RetryPolicy(max_retries=3, base_delay=1.0,  max_delay=24*3600, exp_base=2, jitter=True),
    "llm":      RetryPolicy(max_retries=5, base_delay=2.0,  max_delay=120.0,  exp_base=2, jitter=True, timeout=30.0),
    "db":       RetryPolicy(max_retries=3, base_delay=0.5,  max_delay=10.0,   exp_base=2, jitter=True),
    "http":     RetryPolicy(max_retries=3, base_delay=1.0,  max_delay=30.0,   exp_base=2, jitter=True),
    "eval_gate":RetryPolicy(max_retries=2, base_delay=5.0,  max_delay=60.0,   exp_base=2, jitter=True),
}

def get_policy(component: str) -> RetryPolicy: ...
def classify_error(exc: BaseException) -> str: ...        # "transient" | "permanent"
def with_retry(fn, *, policy: RetryPolicy, ...): ...      # async wrapper (generator-style)
```

### 6.2 Klasifikacija grešaka

- **Transient:** network timeout, rate_limit, 429, 503, API temporary, DB lock, asyncpg OperationalError
- **Permanent:** validation, auth, schema, programming error, 400, 404, 422

Reuse postojeće klasifikacije iz `src/father/selfimprove/kb_retry.py` (nadograđena da pokrije LLM/HTTP).

### 6.3 Integracija

- **`chat_completion`**: `with_retry` + `DeadlineContext` + CB `llm`.
- **`kb_retry.py`**: poslovna logika ostaje; ali `should_retry`/`next_retry_delta` se konsoliduju sa `RetryPolicy`.
- **`eval_gate._judge_response`**: retry `eval_gate` politika.

---

## 7. Cost Budget

### 7.1 API

```python
# src/father/observability/cost_budget.py
class BudgetStatus(enum.Enum):
    OK = "ok"
    WARNING = "warning"            # >= 80% utrošeno
    EXCEEDED = "exceeded"

class CostBudget:
    def __init__(self, global_daily_limit_usd: float, variant_limits_usd: dict[int, float] | None = None): ...
    async def check_and_record(self, variant_id: int | None, cost_usd: float) -> BudgetStatus: ...
        # per-variant + global provera, update dnevne potrošnje u memoriji + AiCostLog
    async def daily_spend(self, scope: str) -> float: ...   # "global" | "variant:{id}"
```

- Config iz `optimizer_config` (reuse): `hard_budgets.max_cost` (per-interaction) + nova `cost_budget.global_daily_usd`, `cost_budget.variant_daily_usd`.
- **Ponašanje na EXCEEDED:** LLM/bandit/optimizer poziv se blokira (raises `BudgetExceeded`), job se prekida, alert se šalje.

**AMANDMAN (2026-09-23, design-gap-review nalaz #3):** `AiCostLog` VEĆ ima kolone `experiment_id` i `experiment_variant_id` (`src/models/father/ai_decision_models.py:79-80`), ali `CostTracker.log_call` ih trenutno NE piše. Da bi per-variant budget radio:
- Proširiti `CostTracker.log_call(..., experiment_id: int | None = None, experiment_variant_id: int | None = None)` i persistovati u postojeće kolone. **Nema nove migracije** — kolone postoje.
- `daily_spend("variant:{id}")` = `SELECT SUM(cost) FROM ai_cost_log WHERE experiment_variant_id = :id AND date(created_at)=today`; `daily_spend("global")` = postojeći `daily_total()` (bez filtera po botu/varijanti).

### 7.2 Alerting kanali

| Kanal | Mehanizam |
|-------|-----------|
| **Log** | structured JSON log (zahtevi: level=WARNING/ERROR) |
| **Alertmanager** | `POST {ALERTMANAGER_WEBHOOK_URL}` (slika postojeći pattern?) |
| **Webhook** | Slack webhook + Telegram bot (postojeći Telegram alerts pattern) |

---

## 8. Alerting (alerts.py)

```python
# src/father/observability/alerts.py
@dataclass
class Alert:
    name: str
    severity: str            # info | warning | critical
    summary: str
    labels: dict[str, str]
    annotations: dict[str, str]

class AlertNotifier:
    async def send(self, alert: Alert) -> None: ...
        # 1) structured log
        # 2) Alertmanager (ako konfigurisan)
        # 3) Slack webhook (ako konfigurisan)
        # 4) Telegram (reuse src/godfather/telegram/alerts.py)
```

**Kod eventi koji šalju alerte:**
- `LLMCostBudgetExceeded`
- `CircuitBreakerOpen`
- `eval_gate_duration` > max_latency
- `budget_warning_80pct`

---

## 9. Integracija sa postojećim modulima

| Komponenta | Change |
|------------|--------|
| `src/father/groq_client.py` | timeout + retry + CB(llm) + `llm_*` metrike + `DeadlineContext` |
| `src/father/selfimprove/kb_retry.py` | konsolidacija sa RetryPolicy; metrike retry |
| `src/crews/godfather/circuit_breaker.py` | migracija na v2 (Half-Open) + metrike; stare pozive updejti |
| `src/crews/godfather/cost_tracker.py` | integracija CostBudget; `llm_cost_usd_total`, `llm_daily_cost_usd` |
| `src/father/selfimprove/bandit_allocator.py` | `bandit_reward`, `bandit_allocation_ratio` |
| `src/father/selfimprove/eval_gate.py` | `eval_gate_duration_seconds`, `eval_gate_pass_rate`, `golden_set_coverage_ratio`; DeadlineContext + retry |
| `src/father/selfimprove/optimizer_ops.py` | CB(optimizer) pre auto_rollback/proposal generisanje |
| `src/father/routes/__init__.py` | `GET /metrics` (father app) |
| `src/father/scheduler.py` | Pushgateway push za cron job-ove (per-job push) |
| `pyproject.toml` | + `prometheus-client` |

**AMANDMAN (2026-09-23, design-gap-review nalazi #4 i #5):**

- **Naming klash (nalaz #4):** postoji `src/father/selfimprove/metrics.py` (outcome agregacija — facade nad `metrics_outcomes/metrics_costs/metrics_experiment`). Novi `src/father/observability/metrics.py` je u DRUGOм paketu → bez direktnog import klasha, ali sličan naziv može zbuniti. Odluka: `observability/metrics.py`++ sadrži isključivo Prometheus registry + definicije; agregacioni `selfimprove/metrics.py` se NE menja. U planu opisati granicu da bi future sesije znale da je observability metrika odvojena od business agregacije.

- **Pushgateway cron mapa (nalaz #5):** scheduler koristi `run_daily_at/run_hourly/run_every_minutes/run_monthly_at` pattern (`src/father/scheduler.py`). Cron job-ovi za Pushgateway (per-job `job="moj_bot_sistem:{job_name}"`):

| Job name | Cron | Izvor job-a |
|----------|------|-------------|
| `bandit_persist` | svakih 5 min | `cron_bandit_persist` |
| `bandit_cleanup` | daily 03:00 | `cron_bandit_cleanup` |
| `proactive_kb` | daily 03:00 | `cron_proactive_kb` |
| `cohort_reeval` | daily 03:30 | `cron_cohort_reeval` |
| `kb_review_expiry` | daily | `cron_kb_review_expiry` |
| `auto_rollback` | hourly | `run_auto_rollback_cron` |

  Push se vrši NA KRAJU job-а preko `push_to_gateway(...)`, i to samo ako je job uspešno završen (status gauge per job).

---

## 10. Environment Config

```env
# Prometheus
PUSHGATEWAY_URL=http://pushgateway:9091
PUSHGATEWAY_JOB_NAME=moj_bot_sistem
METRICS_ENABLED=true

# Circuit Breaker (llm)
CB_LLM_REJECTION_THRESHOLD=0.8
CB_LLM_ERROR_THRESHOLD=0.10
CB_LLM_COST_LIMIT=0.50
CB_LLM_HALF_OPEN_PROBES=3
CB_LLM_HALF_OPEN_SUCCESS=2
CB_LLM_RECOVERY_TIMEOUT_SECONDS=60
# Ostali circuit_breaker x N (optimizer, eval_gate, kb)

# Retry (per-component, env overrides POLICIES)
RETRY_LLM_MAX_RETRIES=5
RETRY_LLM_BASE_DELAY=2.0
RETRY_LLM_TIMEOUT=30.0
RETRY_KB_MAX_RETRIES=3
...

# Cost Budget
COST_BUDGET_GLOBAL_DAILY_USD=50.0
COST_BUDGET_VARIANT_DAILY_USD=5.0
COST_BUDGET_WARNING_THRESHOLD=0.8

# Alerting
ALERTMANAGER_WEBHOOK_URL=
SLACK_WEBHOOK_URL=
TELEGRAM_ALERT_BOT_TOKEN=
TELEGRAM_ALERT_CHAT_ID=
```

---

## 11. Migracija + Rollout

1. **Nema šema promene** (sve je in-memory + env + AiCostLog postojeći). — Implementacija bez DB migracije. (Izuzetak: `CostTracker.log_call` dobija 2 nova opciona parametra — ne kolone.)
2. **Dependency:** `prometheus-client` se dodaje u `pyproject.toml`.
3. **Feature flag:** `METRICS_ENABLED=true` (default on) — bezbedan jer je apend-only.
4. **CB v2:** backward-compat - zadržati `.status()`/.record_* API; stari pozivi rade (amandman #2: pozicioni `CircuitBreaker(CircuitBreakerConfig())` ostaje podržan).
5. **Rollout koraci:**
   - Task 1: `prometheus-client` + `metrics.py` registry + `GET /metrics`
   - Task 2: `timeout.py` (DeadlineContext) + ugradnja u groq_client
   - Task 3: `retry.py` + ugradnja u groq_client/kb_retry/eval_gate
   - Task 4: `circuit_breaker.py` v2 + migracija godfather CB + metrike
   - Task 5: `cost_budget.py` + CostTracker integracija
   - Task 6: `alerts.py` + alert rutine
   - Task 7: metrike u bandit/eval_gate/optimizer
   - Task 8: Pushgateway za cron
   - Task 9: testovi (unit + integration + e2e)

**AMANDMAN (2026-09-23, design-gap-review nalaz #6):** `/metrics` izložba kroz nginx.
- Trenutno nginx (`config/nginx/godfather.conf`) ima `location /api/kb/ → 127.0.0.1:8001` i `location / → 127.0.0.1:8002`; father `/metrics` (8001) NIJE eksternaho izložen.
- **Odluka:** Prometheus scrape je INTERNI (sa istog servisа na serveru, bez auth-a) → **ne dodaje se nginx blok**. Ako se kasnije zahteva eksterni dashboard → dodati `location = /metrics { proxy_pass http://127.0.0.1:8001; }`.
- Napomena: Prometheus scrape ne šalje `X-API-Key`; ne zaklanjati `/metrics` iza HMAC auth-a.

---

## 12. Test Plan

| Layer | Coverage |
|-------|----------|
| Unit: metrics | registry sadrži sve metrike; tipovi/labeli tačni; generate_latest radi |
| Unit: timeout | DeadlineContext remaining/child/check; DeadlineExceeded |
| Unit: retry | POLICIES per-component; classify_error transient/permanent; backoff+jitter; with_retry uspeh/iskipljenje |
| Unit: circuit_breaker | CLOSED→OPEN→HALF_OPEN→CLOSED/OPEN tranzicije; recovery_timeout; probe count |
| Unit: circuit_breaker (backward-compat) | `CircuitBreaker(CircuitBreakerConfig())` pozicioni oblik (postojeća 4 testa `test_crews_circuit_breaker.py`) ostaju green; `name="default"`; `CircuitBreaker("llm")` postavlja ime |
| Unit: cost_budget | per-variant + global; warning@80%; EXCEEDED blokira; metrike update |
| Unit: alerts | i log i AlertNotifier razgranavanje; Telegram šalje |
| Integration | `/metrics` vraća sve metrike u pravom formatu; pushgateway push |
| E2E | LLM poziv with timeout+retry+CB; cost breach → blokira + alert |

---

## 13. Success Criteria (Definition of Done)

- [ ] `GET /metrics` na father (8001) vraća sve definisane metrike u validnom Prometheus formatu; interni scrape (bez nginx bloka, bez X-API-Key)
- [ ] Circuit Breaker v2 radi Half-Open + recovery timeout; stari .status() API kompatibilan; pozicioni `CircuitBreaker(CircuitBreakerConfig())` i postojeća 4 testa ostaju green (amandman #2)
- [ ] DeadlineContext propagacija kroz LLM/eval_gate/Db; timeout definisano
- [ ] Retry: component-specific politike, classify_error, backoff+jitter; metrike
- [ ] Cost budget (per-variant + global): warning@80%, EXCEEDED blokira + alert na 3 kanala; per-variant se čita iz `AiCostLog.experiment_variant_id` (amandman #3)
- [ ] AlertNotifier loguje i šalje na Alertmanager/Slack/Telegram
- [ ] Bandit/eval_gate/optimizer metrike se emituju; `observability/metrics.py` jasno odvojen od `selfimprove/metrics.py` (amandman #4)
- [ ] Cron job-ovi pushaju metrike na Pushgateway sa per-job `job="moj_bot_sistem:{cron_job}"` (amandman #5)
- [ ] Test coverage ≥ 90% na novom kodu
- [ ] Ruff clean, mypy clean, suite green (bez novih regresija)

---

## 14. Open Questions (pre implementacije)

1. **Pushgateway per-job vs batched:** svaki cron job poseban job name ili jedan grupisani `moj_bot_sistem`? → **Predlog: per-job name** (`moj_bot_sistem:{job_name}`) radi lakšeg gap-a u Prometheus UI.
2. **CB v2 — naslediti ili zameniti godfather CB?** → **Naslediti** (extend postojeću klasu), da se ne lomi `weekly_review.py`.
3. **Histogram bucketi:** standardni (`1s,2.5s,5s,10s,30s,60s,120s`) za LLM latency? → **Da, default**.
4. **CostBudget perzistencija:** u memoriji (+AiCostLog kao izvor) — pri restartu se koristi `daily_spend()` iz DB. → **Izvlačenje iz DB** za tačnost nakon restart-a.

---

## 15. Reference / Mapiranje na načelni dizajn

| Odluka | Načelni dizajn / postojeća arhitektura | Obrazloženje |
|--------|----------------------------------------|--------------|
| Hybrid arhitektura (central registry + komponentne implementacije) | SI-6/7 plan §"Architecture" (2026-09-03): centralni optimizer config + komponentni moduli; postojeći pattern `optimizer_config.py` kao centralni config | Konsistencija sa SI-6/7 pristupom; implementacije ostaju gde se koriste |
| `prometheus-client` + pull `/metrics` + Pushgateway | SI-6/7 plan Phase 6 "Drift detection & metrics" (§1351-1446): `optimizer_metrics.py` + Prometheus + ROI | Zahtev već postoji u SI-6/7; proširuje se na ceo sistem |
| Shared CollectorRegistry (metrics.py) | SI-3-v2 design: zajednički infrastructure moduli (review_ops, audit) koriste centralne pomoćnike | Sličan pattern: jedan shared registry za sve metrike |
| Metrics taxonomy (LLM/CB/retry/timeout/cost/bandit/eval_gate/queue/dependency/resource) | SI-6/7 `optimizer_metrics.py` (ROI helpers), SI-5 v2 `compute_reward`, SI-1 `AiCostLog` bot_id | Koristi postojeće izvore; dodaje operativne metrike |
| CB v2 Half-Open + recovery_timeout | Postojeći `src/crews/godfather/circuit_breaker.py` (closed/open, rejection/error/cost) | Nadograđuje postojeće stanje machine; ne lomi stari API |
| DeadlineContext propagacija | `kb_retry.py` klasifikacija timeout kao transient; `eval_gate` latency ograničenje | Zamenjuje ad-hoc timeout sa konzistentnim mehanizmom |
| RetryPolicy komponentno-specific | `kb_retry.py` `should_retry`/`next_retry_delta` (postojeći per-komponentni pristup) | Formalizuje postojeći pattern; proširuje na LLM/HTTP/DB |
| CostBudget per-variant + global | SI-1 per-bot cost (AiCostLog bot_id), SI-6/7 `hard_budgets.max_cost` | Spaja postojeće per-scope cost trackere u jedan budget sistem |
| Alerting 3 kanala (log + Alertmanager + Slack/Telegram) | Postojeći `src/godfather/telegram/alerts.py` + log u monitor loop | Reuse postojećeg Telegram alerts kanala; dodaje Alertmanager/Slack |
| Nema šema promene | SI-1 da je vzdodošla migracija bila nužna; ovde sve in-memory/env | Minimizuje rizik; `AiCostLog` već ima bot_id+model za cost metrike |
| `prometheus-client` nova zavisnost | SI-6/7 Phase 6 zahteva Prometheus | Nova dev zavisnost; potrebna za prometheus metrike |

### Amandmani (design-gap-review 2026-09-23)

| # | Amandman | Razlog |
|---|----------|--------|
| #1 | v1-9 LLM judge fallback izbačen iz scope-a; zabeleženo u backlogu kao sledeća stavka | Funkcionalan sloj, gradi se na semantikama ovog stacka; fail-closed je svesna odluka |
| #2 | CB `__init__` prima `CircuitBreakerConfig \| str \| None` — pozicioni `CircuitBreaker(CircuitBreakerConfig())` ostaje podržan | `weekly_review.py:76` + 4 postojeća testa koriste pozicioni oblik |
| #3 | `CostTracker.log_call` proširen sa `experiment_id`/`experiment_variant_id`; per-variant spend iz postojećih `AiCostLog` kolona | Kolone već postoje (`ai_decision_models.py:79-80`) ali se ne pišu; nema nove migracije |
| #4 | Uvedena granica: `observability/metrics.py` (Prometheus) vs `selfimprove/metrics.py` (business agregacija) | Sprečava zabunu između dva istoimena modula |
| #5 | Eksplicitna Pushgateway cron mapa (per-job `moj_bot_sistem:{job_name}`) | Scheduler pattern postojeći; precise priority koji job-ovi se guraju |
| #6 | `/metrics` interni scrape bez nginx bloka; opcija za eksterni nginx blok | Prometheus ne šalje X-API-Key; ne zaklanjati iza HMAC

---

**Status:** ✅ Design completed. Ready for `writing-plans` + `design-gap-review` skills.