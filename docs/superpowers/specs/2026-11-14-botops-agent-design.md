# BotOps Agent - Detailed Design Document

**Date:** 2026-11-14  
**Status:** DRAFT - For Review  
**Author:** AI Assistant (based on systematic analysis of existing codebase)  
**Branch:** `feat/botops-agent`

---

## 1. Intent & Why

### Problem
- **Child boti** (25+ po father-u) imaju ograničeno znanje - često ne znaju odgovore na pitanja klijenata
- **Klijenti** (vlasnici salona) ne znaju da konfigurišu botove, čitaju izveštaje, rešavaju konflikte termina
- **Father bot** već prima sve evente od child botova ali ih samo loguje - ne analizira proaktivno
- **Troškovi LLM** - trenutno samo Groq (plaćeni), nema free tier failover
- **Nema vidljivosti** - admin (ti) ne vidi anomalije u real-time, ne može da delege zadatke ljudima

### Solution
**BotOps Agent** = LLM-powered modul **UNUTAR Father Bota** koji:
1. **Guidance Engine** - kada child bot ne zna odgovor, Father generiše "navodjenje" (ne samo fallback tekst)
2. **Proactive Analyst** - analizira sve evente, detektuje anomalije, šalje uvid adminu
3. **Client Assistant** - klijenti pitaju u portalu "kako da podesim X", agent vodi korak-po-korak SA dugmetima za auto-fix
4. **Human Task Queue** - kada agent ne može sam → kreira task za ljudsku ekipo (Telegram/Dashboard)
5. **Model Router** - pametni routing kroz free modele (Groq 8B → Gemma 9B → Ollama → paid fallback)

### Why Now
- Svi building blocks **već postoje** (fallback, events, KB, review, cost budget, observability)
- Samo treba **kompozicija** u novu `src/father/botops/` modul
- Zero breaking changes - nadograđuje postojeće rute

---

## 2. Goals / Non-Goals / Anti-Goals

### Goals (Must Have)
- [ ] **Model Router** sa 4 tier-a (free fast → free local → cheap paid → premium manual)
- [ ] **Guidance Engine** - Father vraća child botu strukturu: `{answer, actions[], kb_update}`
- [ ] **Anomaly Detector** - scheduled job (10min) koji analizira events → šalje alarme
- [ ] **Client Assist API** - endpoint za portal: pitanje → koraci + action buttons
- [ ] **Human Task Queue** - CRUD za taskove, Telegram notifikacije, dashboard integracija
- [ ] **Cost Dashboard** - real-time cost tracking po modelu, tier-u, botu
- [ ] **Config-driven** - sve podešivo preko `config/botops.toml`

### Non-Goals (Explicitly Out of Scope)
- [ ] Novi mikroserwis - sve ide u Father Bot
- [ ] Child bot promena - child šalje evente, Father odgovara
- [ ] Placanje/pretplate - cost tracking samo za LLM
- [ ] Multi-tenant portal UI - samo API endpointi, UI je separation of concerns

### Anti-Goals (What Would Make This Fail)
- ❌ Hardcoded model names u kodu (mora biti config)
- ❌ Bez cost tracking-a (mora biti vidljivo $0 vs paid)
- ❌ Bez circuit breaker-a (mora koristi postojeći `observability/circuit_breaker.py`)
- ❌ Bez metrics-a (mora koristi postojeći `observability/metrics.py`)
- ❌ Bez idempotentnosti (event_key deduplikacija već postoji)

---

## 3. Constraints & Assumptions

### Technical Constraints
- **Python 3.11+**, async/await, aiohttp, SQLAlchemy 2.0
- **PostgreSQL** (father schema) + per-bot child scheme
- **Redis** - za event stream / task queue (opciono, može PG NOTIFY)
- **Existing patterns** - mora pratiti kod stil: type hints, structured logging, metrics
- **NO CrewAI dependency** - koristi postojeći `FakeLLM` wrapper (src/crews/father/config.py), ne CrewAI framework

### Operational Constraints
- **Zero downtime deploy** - Father bot restart ne smе da prekine child botove
- **Backward compatibility** - postojeći `/api/fallback` i `/api/event` rade bez izmene
- **Rate limits** - Groq 30 RPM, OpenRouter 20 RPM, daily limits po ključu

### Assumptions
- `GROQ_API_KEY`, `OPENROUTER_API_KEY` postavljeni u env
- `BOT_MASTER_KEY` za auth (već postoji)
- Father bot ima pristup `db_cfg` i `app` contextu
- Child botovi šalju `event_key` za deduplikaciju (već implementirano)

### Design Decisions (Agreed in Review)
| Decision | Choice | Rationale |
|----------|--------|-----------|
| **Local Model (Ollama)** | Optional, default `false` | Config flag `enable_local_fallback = false` - nema resursa za lokalni model |
| **Free vs Paid Models** | Explicit `free: true/false` in config | Nema auto-detect, eksplicitno definisano u `botops.toml` |
| **Health Check** | Required, every 5 min | Lightweight ping request, track `_healthy` flag per model |
| **Rate Limit Headers** | Parse all available headers | `x-ratelimit-limit`, `x-ratelimit-remaining`, `x-ratelimit-reset` |
| **Multi-Key Rotation** | Comma-separated keys per provider | `GROQ_API_KEY="key1,key2,key3"` - rotacija kada jedan istekne |
| **Provider Rotation** | Free models across providers | Groq → OpenRouter free → Together free → (optional Ollama) → Paid |
| **LLM Wrapper** | Reuse existing `FakeLLM` | `src/crews/father/config.py` - custom wrapper, NO CrewAI framework |

---

## 4. Architecture - Detailed Component Diagram

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              FATHER BOT PROCESS                                      │
│  ┌─────────────────────────────────────────────────────────────────────────────┐    │
│  │                         EXISTING ROUTES (unchanged)                          │    │
│  │  /api/fallback  /api/event  /api/report  /api/register  /api/kb-review/*    │    │
│  └─────────────────────────────────────────────────────────────────────────────┘    │
│                                         ▲                                            │
│                                         │                                            │
│  ┌─────────────────────────────────────────────────────────────────────────────┐    │
│  │                      BOTOPS AGENT MODULE (NEW)                              │    │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐   │    │
│  │  │ Model Router │  │Guidance Eng. │  │Anomaly Det.  │  │ Client Assist│   │    │
│  │  │ (Tier routing│  │(fallback →   │  │(scheduled    │  │(portal API   │   │    │
│  │  │  + cost track)│  │ guidance)   │  │  analysis)   │  │  + actions)  │   │    │
│  │  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘   │    │
│  │         │                 │                 │                 │            │    │
│  │         └─────────────────┼─────────────────┼─────────────────┘            │    │
│  │                           ▼                 ▼                              │    │
│  │              ┌────────────────────────┐                                   │    │
│  │              │   Human Task Queue     │                                   │    │
│  │              │  (CRUD + Telegram +    │                                   │    │
│  │              │   Dashboard SSE)       │                                   │    │
│  │              └───────────┬────────────┘                                   │    │
│  │                          │                                                │    │
│  └──────────────────────────┼────────────────────────────────────────────────┘    │
│                             │                                                     │
│              ┌──────────────┼──────────────┐                                     │
│              ▼              ▼              ▼                                     │
│     ┌──────────────┐ ┌──────────────┐ ┌──────────────┐                          │
│     │   Groq       │ │ OpenRouter   │ │  Ollama      │                          │
│     │   (FREE)     │ │   (FREE)     │ │  (LOCAL)     │                          │
│     └──────────────┘ └──────────────┘ └──────────────┘                          │
│                                                                                  │
└──────────────────────────────────────────────────────────────────────────────────┘
                                   │
                    ┌──────────────┼──────────────┐
                    ▼              ▼              ▼
            ┌─────────────┐ ┌─────────────┐ ┌─────────────┐
            │ CHILD BOT 1 │ │ CHILD BOT 2 │ │ CHILD BOT N │  (25 max per father)
            │  (events,   │ │  (events,   │ │  (events,   │
            │   fallback) │ │   fallback) │ │   fallback) │
            └─────────────┘ └─────────────┘ └─────────────┘
                    │              │              │
                    └──────────────┼──────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │      CLIENT PORTAL (API)     │
                    │  (asks questions, gets       │
                    │   guidance + action buttons) │
                    └──────────────────────────────┘
                                   │
                    ┌──────────────┼──────────────┐
                    ▼              ▼              ▼
            ┌─────────────┐ ┌─────────────┐ ┌─────────────┐
            │   ADMIN     │ │  TELEGRAM   │ │  GODFATHER  │
            │  DASHBOARD  │ │    BOT      │ │  DASHBOARD  │
            │  (BotOps    │ │  (alerts,   │ │  (global    │
            │   tab)      │ │   tasks)    │ │   view)     │
            └─────────────┘ └─────────────┘ └─────────────┘
```

---

## 5. Model Router - Detailed Specification

### 5.1 Tier Hierarchy (Config-Driven)

```python
# src/father/botops/model_router.py

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Optional, List
import os
import time
from datetime import date

class ModelTier(IntEnum):
    FREE_FAST = 1      # Groq, OpenRouter free, Together - primary
    FREE_LOCAL = 2     # Ollama - unlimited, local
    CHEAP_PAID = 3     # GPT-4o-mini, Haiku - auto-fallback
    PREMIUM = 4        # GPT-4o, Sonnet - MANUAL ONLY

@dataclass
class ModelEndpoint:
    name: str                    # Unique identifier
    tier: ModelTier
    provider: str                # "groq", "openrouter", "together", "ollama"
    model_id: str                # Provider model ID
    api_base: str                # Base URL
    api_key_env: str             # Env var name (empty for Ollama)
    daily_limit: int             # Requests per day per key
    rpm_limit: int               # Requests per minute
    cost_per_1k_input: float = 0.0
    cost_per_1k_output: float = 0.0
    max_tokens: int = 4096
    supports_tools: bool = True
    supports_json_mode: bool = True
    priority: int = 1            # Lower = higher priority within tier
    enabled: bool = True
    free: bool = False           # Explicit FREE flag (config-driven)
    _healthy: bool = True        # Health check status (runtime)
    _last_health_check: float = 0 # Timestamp of last health check
    _rate_limit_remaining: int = 0 # Parsed from response headers
    _rate_limit_reset: float = 0   # Parsed from response headers

# DEFAULT CHAIN - loaded from config/botops.toml
# NOTE: Ollama is optional (enable_local_fallback = false by default)
DEFAULT_MODEL_CHAIN: List[ModelEndpoint] = [
    # TIER 1: FREE & FAST (primary) - explicit free=true
    ModelEndpoint(
        name="groq-llama-3.1-8b",
        tier=ModelTier.FREE_FAST,
        provider="groq",
        model_id="llama-3.1-8b-instant",
        api_base="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        daily_limit=14400,      # 10/min * 1440
        rpm_limit=30,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
        priority=1,
        free=True
    ),
    ModelEndpoint(
        name="openrouter-gemma-2-9b",
        tier=ModelTier.FREE_FAST,
        provider="openrouter",
        model_id="google/gemma-2-9b-it:free",
        api_base="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        daily_limit=1000,
        rpm_limit=20,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
        priority=2,
        free=True
    ),
    ModelEndpoint(
        name="together-qwen-2.5-7b",
        tier=ModelTier.FREE_FAST,
        provider="together",
        model_id="Qwen/Qwen2.5-7B-Instruct-Turbo",
        api_base="https://api.together.xyz/v1",
        api_key_env="TOGETHER_API_KEY",
        daily_limit=1000,
        rpm_limit=20,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
        priority=3,
        free=True
    ),
    # TIER 2: FREE LOCAL (unlimited) - OPTIONAL, controlled by config flag
    ModelEndpoint(
        name="ollama-phi35-mini",
        tier=ModelTier.FREE_LOCAL,
        provider="ollama",
        model_id="phi3.5:mini",
        api_base="http://localhost:11434/v1",
        api_key_env="",  # No key
        daily_limit=999999,
        rpm_limit=60,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
        priority=1,
        free=True,
        enabled=False  # Disabled by default - enable via config
    ),
    # TIER 3: CHEAP PAID (auto-fallback) - explicit free=false
    ModelEndpoint(
        name="openrouter-gpt4o-mini",
        tier=ModelTier.CHEAP_PAID,
        provider="openrouter",
        model_id="openai/gpt-4o-mini",
        api_base="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        daily_limit=10000,
        rpm_limit=100,
        cost_per_1k_input=0.00015,   # $0.15/1M
        cost_per_1k_output=0.0006,   # $0.60/1M
        priority=1,
        free=False
    ),
    ModelEndpoint(
        name="openrouter-claude-3.5-haiku",
        tier=ModelTier.CHEAP_PAID,
        provider="openrouter",
        model_id="anthropic/claude-3.5-haiku",
        api_base="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        daily_limit=10000,
        rpm_limit=50,
        cost_per_1k_input=0.00025,   # $0.25/1M
        cost_per_1k_output=0.00125,  # $1.25/1M
        priority=2,
        free=False
    ),
]

@dataclass
class UsageTracker:
    """Per-model, per-key, per-day usage tracking"""
    counts: dict = field(default_factory=dict)  # {(model_name, api_key, day): count}
    tokens_in: dict = field(default_factory=dict)
    tokens_out: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    last_reset: dict = field(default_factory=dict)
    
    def _day_key(self) -> str:
        return date.today().isoformat()
    
    def _composite_key(self, model: ModelEndpoint, api_key: str) -> tuple:
        return (model.name, api_key, self._day_key())
    
    def get_usage(self, model: ModelEndpoint, api_key: str) -> dict:
        key = self._composite_key(model, api_key)
        return {
            "count": self.counts.get(key, 0),
            "tokens_in": self.tokens_in.get(key, 0),
            "tokens_out": self.tokens_out.get(key, 0),
            "errors": self.errors.get(key, 0),
        }
    
    def has_capacity(self, model: ModelEndpoint, api_key: str) -> bool:
        if not model.enabled:
            return False
        usage = self.get_usage(model, api_key)
        return usage["count"] < model.daily_limit
    
    def record_request(self, model: ModelEndpoint, api_key: str, 
                       tokens_in: int = 0, tokens_out: int = 0, error: bool = False):
        key = self._composite_key(model, api_key)
        self.counts[key] = self.counts.get(key, 0) + 1
        self.tokens_in[key] = self.tokens_in.get(key, 0) + tokens_in
        self.tokens_out[key] = self.tokens_out.get(key, 0) + tokens_out
        if error:
            self.errors[key] = self.errors.get(key, 0) + 1
    
    def reset_day_if_needed(self):
        today = self._day_key()
        # Clean old keys (keep last 7 days)
        keys_to_remove = [k for k in self.counts.keys() if k[2] != today]
        for k in keys_to_remove:
            self.counts.pop(k, None)
            self.tokens_in.pop(k, None)
            self.tokens_out.pop(k, None)
            self.errors.pop(k, None)
```

### 5.2 Model Router Class

```python
# src/father/botops/model_router.py (continued)

class ModelRouter:
    """
    Central model routing with:
    - Tier-based fallback across providers (Groq → OpenRouter free → Together → Ollama → Paid)
    - Per-key daily limits with multi-key rotation
    - Health checks every 5 min (lightweight ping)
    - Rate limit header parsing (x-ratelimit-*)
    - Cost tracking per model/key/day
    - Circuit breaker integration (reuse existing)
    - Prometheus metrics
    - Manual override support
    - Reuses existing FakeLLM wrapper (src/crews/father/config.py) - NO CrewAI framework
    """
    
    def __init__(self, 
                 model_chain: List[ModelEndpoint] = None,
                 db_cfg=None,
                 config: dict = None):
        self.model_chain = model_chain or DEFAULT_MODEL_CHAIN
        self.usage = UsageTracker()
        self.current_tier = ModelTier.FREE_FAST
        self.manual_override: Optional[ModelEndpoint] = None
        self.manual_override_until: Optional[float] = None
        self.db_cfg = db_cfg
        self.config = config or {}
        self._health_check_interval = self.config.get("health_check_interval_seconds", 300)  # 5 min
        
        # Circuit breakers per provider (reuse existing)
        from src.father.observability.circuit_breaker import get_circuit
        self.circuits = {
            "groq": get_circuit("groq"),
            "openrouter": get_circuit("openrouter"),
            "together": get_circuit("together"),
            "ollama": get_circuit("ollama"),
        }
        
        # Metrics (reuse existing)
        from src.father.observability import metrics
        self.metrics = metrics
        
        # Health check task reference
        self._health_check_task = None
    
    def get_available_model(self, 
                           required_tier: ModelTier = None,
                           min_tokens: int = 0,
                           need_tools: bool = False,
                           need_json: bool = False,
                           prefer_speed: bool = True,
                           free_only: bool = False) -> ModelEndpoint:
        """
        Returns best available model based on:
        1. Manual override (if active)
        2. Required tier (minimum)
        3. Feature requirements (tools, json, tokens)
        4. Capacity (daily limit, circuit breaker, health check, rate limits)
        5. Priority within tier
        6. free_only flag - only return free models (for cost-sensitive operations)
        """
        self.usage.reset_day_if_needed()
        
        # 1. Manual override check
        if self.manual_override and self._is_override_valid():
            if self.usage.has_capacity(self.manual_override, self._get_api_key(self.manual_override)):
                return self.manual_override
        
        # 2. Determine minimum tier
        min_tier = required_tier or self.current_tier
        
        # 3. Filter candidates
        candidates = []
        for model in self.model_chain:
            if model.tier < min_tier:
                continue
            if not model.enabled:
                continue
            if model.max_tokens < min_tokens:
                continue
            if need_tools and not model.supports_tools:
                continue
            if need_json and not model.supports_json_mode:
                continue
            if free_only and not model.free:
                continue
            
            # Check circuit breaker
            circuit = self.circuits.get(model.provider)
            if circuit and circuit.is_open():
                continue
            
            # Check health status (skip unhealthy models)
            if not model._healthy:
                continue
            
            # Check rate limit (if we have recent data)
            if model._rate_limit_remaining is not None and model._rate_limit_remaining <= 0:
                # Check if reset time has passed
                if time.time() < model._rate_limit_reset:
                    continue
            
            # Check capacity for at least one API key
            api_keys = self._get_api_keys(model)
            if not any(self.usage.has_capacity(model, k) for k in api_keys):
                continue
            
            candidates.append(model)
        
        if not candidates:
            # Try without free_only if it was set
            if free_only:
                return self.get_available_model(
                    required_tier=required_tier,
                    min_tokens=min_tokens,
                    need_tools=need_tools,
                    need_json=need_json,
                    prefer_speed=prefer_speed,
                    free_only=False
                )
            raise NoModelAvailableError(
                f"No model available for tier >= {min_tier.name}, "
                f"need_tools={need_tools}, need_json={need_json}, free_only={free_only}"
            )
        
        # 4. Sort by tier, then priority, then speed preference
        candidates.sort(key=lambda m: (
            m.tier.value,
            m.priority,
            0 if prefer_speed and m.provider == "groq" else 1  # Groq fastest
        ))
        
        selected = candidates[0]
        
        # 5. Update current tier if escalated
        if selected.tier > self.current_tier:
            self.current_tier = selected.tier
            self._emit_tier_escalation(selected)
        
        return selected
    
    def _get_api_keys(self, model: ModelEndpoint) -> List[str]:
        """Get list of API keys for model (supports multiple keys for rotation)"""
        env_val = os.environ.get(model.api_key_env, "")
        if not env_val:
            return ["default"]  # For Ollama
        # Support comma-separated keys: KEY1,KEY2,KEY3
        return [k.strip() for k in env_val.split(",") if k.strip()]
    
    def _get_api_key(self, model: ModelEndpoint) -> str:
        """Get first available API key with capacity"""
        for key in self._get_api_keys(model):
            if self.usage.has_capacity(model, key):
                return key
        return self._get_api_keys(model)[0]  # Return first even if exhausted
    
    def _is_override_valid(self) -> bool:
        if self.manual_override_until is None:
            return True
        return time.time() < self.manual_override_until
    
    def _emit_tier_escalation(self, model: ModelEndpoint):
        """Log and emit metric for tier escalation"""
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(
            "TIER ESCALATION: %s -> %s (model: %s)",
            ModelTier(self.current_tier - 1).name if self.current_tier > 1 else "START",
            model.tier.name,
            model.name
        )
        if self.metrics.metric_enabled():
            self.metrics.llm_tier_escalation.labels(
                from_tier=ModelTier(self.current_tier - 1).name if self.current_tier > 1 else "START",
                to_tier=model.tier.name,
                model=model.name
            ).inc()
    
    # ============================================================
    # HEALTH CHECK & RATE LIMIT PARSING
    # ============================================================
    
    async def start_health_checks(self):
        """Start periodic health check background task"""
        if self._health_check_task is not None:
            return
        
        import asyncio
        self._health_check_task = asyncio.create_task(self._health_check_loop())
        logger.info("ModelRouter health checks started (interval: %ss)", self._health_check_interval)
    
    async def stop_health_checks(self):
        """Stop health check background task"""
        if self._health_check_task:
            self._health_check_task.cancel()
            try:
                await self._health_check_task
            except asyncio.CancelledError:
                pass
            self._health_check_task = None
            logger.info("ModelRouter health checks stopped")
    
    async def _health_check_loop(self):
        """Background task: periodically check model health"""
        import asyncio
        while True:
            try:
                await asyncio.sleep(self._health_check_interval)
                await self._check_all_models_health()
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Health check loop error")
    
    async def _check_all_models_health(self):
        """Check health of all enabled models"""
        for model in self.model_chain:
            if not model.enabled:
                continue
            try:
                healthy = await self._check_model_health(model)
                model._healthy = healthy
                model._last_health_check = time.time()
                if not healthy:
                    logger.warning("Model %s health check FAILED", model.name)
                    if self.metrics.metric_enabled():
                        self.metrics.llm_health_check.labels(
                            model=model.name, provider=model.provider, status="failed"
                        ).inc()
                else:
                    if self.metrics.metric_enabled():
                        self.metrics.llm_health_check.labels(
                            model=model.name, provider=model.provider, status="ok"
                        ).inc()
            except Exception:
                logger.exception("Health check failed for %s", model.name)
                model._healthy = False
    
    async def _check_model_health(self, model: ModelEndpoint) -> bool:
        """Lightweight health check - send minimal ping request"""
        try:
            # Use very short timeout for health check
            content, _ = await self.chat_completion(
                system_prompt="Health check",
                user_message="ping",
                model=model,
                temperature=0,
                agent_role="health_check",
                deadline_seconds=5.0,
                max_tokens=5
            )
            return True
        except Exception:
            return False
    
    def _parse_rate_limit_headers(self, model: ModelEndpoint, response_headers: dict):
        """Parse rate limit headers from provider response"""
        # Standard headers
        remaining = response_headers.get("x-ratelimit-remaining") or \
                   response_headers.get("x-rate-limit-remaining") or \
                   response_headers.get("ratelimit-remaining")
        
        reset = response_headers.get("x-ratelimit-reset") or \
               response_headers.get("x-rate-limit-reset") or \
               response_headers.get("ratelimit-reset")
        
        limit = response_headers.get("x-ratelimit-limit") or \
               response_headers.get("x-rate-limit-limit") or \
               response_headers.get("ratelimit-limit")
        
        if remaining is not None:
            try:
                model._rate_limit_remaining = int(remaining)
            except ValueError:
                pass
        
        if reset is not None:
            try:
                # Could be unix timestamp or seconds from now
                reset_val = int(reset)
                if reset_val > 1e10:  # Unix timestamp (milliseconds)
                    model._rate_limit_reset = reset_val / 1000
                elif reset_val > 1e9:  # Unix timestamp (seconds)
                    model._rate_limit_reset = reset_val
                else:  # Seconds from now
                    model._rate_limit_reset = time.time() + reset_val
            except ValueError:
                pass
        
        if limit is not None:
            try:
                # Update daily limit if provider reports different value
                model.rpm_limit = int(limit)
            except ValueError:
                pass
    
    async def chat_completion(self,
                             system_prompt: str,
                             user_message: str,
                             model: ModelEndpoint = None,
                             temperature: float = 0.1,
                             agent_role: str = "botops",
                             deadline_seconds: float = 30.0,
                             **kwargs) -> tuple[str, dict]:
        """
        Execute chat completion with selected model.
        Returns: (content, usage_dict)
        """
        if model is None:
            model = self.get_available_model()
        
        api_key = self._get_api_key(model)
        
        # Route to provider-specific implementation
        if model.provider == "groq":
            return await self._call_groq(model, api_key, system_prompt, user_message, 
                                        temperature, agent_role, deadline_seconds)
        elif model.provider == "openrouter":
            return await self._call_openrouter(model, api_key, system_prompt, user_message,
                                              temperature, agent_role, deadline_seconds)
        elif model.provider == "together":
            return await self._call_together(model, api_key, system_prompt, user_message,
                                            temperature, agent_role, deadline_seconds)
        elif model.provider == "ollama":
            return await self._call_ollama(model, system_prompt, user_message,
                                          temperature, agent_role, deadline_seconds)
        else:
            raise ValueError(f"Unknown provider: {model.provider}")
    
    async def _call_groq(self, model, api_key, system_prompt, user_message, 
                        temperature, agent_role, deadline_seconds):
        from groq import AsyncGroq
        from src.father.observability.timeout import DeadlineContext
        from src.father.observability.retry import with_retry
        import asyncio
        
        client = AsyncGroq(api_key=api_key)
        circuit = self.circuits.get("groq")
        deadline = DeadlineContext(deadline_seconds)
        
        async def _call():
            if circuit:
                circuit.allow()
            async with asyncio.timeout(deadline.remaining):
                response = await client.chat.completions.create(
                    model=model.model_id,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message},
                    ],
                    temperature=temperature,
                )
            return response.choices[0].message.content or "", getattr(response, "usage", None)
        
        start = time.perf_counter()
        try:
            content, usage = await with_retry(_call, component="llm", deadline=deadline)
            duration = time.perf_counter() - start
            
            # Parse rate limit from Groq response (if available in headers)
            # Groq may include rate limit info in response headers
            # Note: Groq Python client may not expose headers directly
            # We'll parse from usage if available
            
            # Record usage
            tokens_in = getattr(usage, "prompt_tokens", 0) if usage else 0
            tokens_out = getattr(usage, "completion_tokens", 0) if usage else 0
            self.usage.record_request(model, api_key, tokens_in, tokens_out)
            
            # Metrics
            if self.metrics.metric_enabled():
                self.metrics._llm_requests.labels(
                    agent_role=agent_role, model=model.name, status="success", provider="groq"
                ).inc()
                self.metrics._llm_duration.labels(
                    agent_role=agent_role, model=model.name, provider="groq"
                ).observe(duration)
                if tokens_in > 0:
                    self.metrics._llm_tokens.labels(
                        agent_role=agent_role, model=model.name, direction="input", provider="groq"
                    ).inc(tokens_in)
                if tokens_out > 0:
                    self.metrics._llm_tokens.labels(
                        agent_role=agent_role, model=model.name, direction="output", provider="groq"
                    ).inc(tokens_out)
                if circuit:
                    circuit.record_success()
            
            # Cost tracking
            if self.db_cfg:
                await self._log_cost(model, tokens_in, tokens_out, duration, True, agent_role)
            
            return content, {"tokens_in": tokens_in, "tokens_out": tokens_out}
            
        except Exception as e:
            self.usage.record_request(model, api_key, error=True)
            if circuit:
                circuit.record_error()
            if self.metrics.metric_enabled():
                self.metrics._llm_requests.labels(
                    agent_role=agent_role, model=model.name, status="error", provider="groq"
                ).inc()
                self.metrics._llm_errors.labels(
                    agent_role=agent_role, model=model.name, 
                    error_type=type(e).__name__, provider="groq"
                ).inc()
            if self.db_cfg:
                await self._log_cost(model, 0, 0, time.perf_counter() - start, False, agent_role, str(e))
            raise
    
    async def _call_openrouter(self, model, api_key, system_prompt, user_message,
                              temperature, agent_role, deadline_seconds):
        """OpenRouter call - similar to groq but with aiohttp"""
        import aiohttp
        import asyncio
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://moj-bot-sistem.local",
            "X-Title": "Moj Bot Sistem - BotOps",
        }
        
        payload = {
            "model": model.model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "temperature": temperature,
        }
        
        circuit = self.circuits.get("openrouter")
        start = time.perf_counter()
        
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=deadline_seconds)) as session:
                if circuit:
                    circuit.allow()
                async with session.post(
                    f"{model.api_base}/chat/completions",
                    headers=headers,
                    json=payload,
                ) as resp:
                    # Parse rate limit headers
                    self._parse_rate_limit_headers(model, dict(resp.headers))
                    
                    if resp.status == 429:
                        raise RateLimitError("OpenRouter rate limited")
                    if resp.status >= 400:
                        text = await resp.text()
                        raise ProviderError(f"OpenRouter {resp.status}: {text}")
                    
                    data = await resp.json()
                    
                    if "choices" not in data or not data["choices"]:
                        raise ProviderError(f"Unexpected response: {data}")
                    
                    content = data["choices"][0]["message"]["content"]
                    
                    # OpenRouter may return usage in different format
                    usage = data.get("usage", {})
                    tokens_in = usage.get("prompt_tokens", 0)
                    tokens_out = usage.get("completion_tokens", 0)
                    
                    self.usage.record_request(model, api_key, tokens_in, tokens_out)
                    
                    if self.metrics.metric_enabled():
                        duration = time.perf_counter() - start
                        self.metrics._llm_requests.labels(
                            agent_role=agent_role, model=model.name, status="success", provider="openrouter"
                        ).inc()
                        self.metrics._llm_duration.labels(
                            agent_role=agent_role, model=model.name, provider="openrouter"
                        ).observe(duration)
                        if circuit:
                            circuit.record_success()
                    
                    if self.db_cfg:
                        await self._log_cost(model, tokens_in, tokens_out, 
                                           time.perf_counter() - start, True, agent_role)
                    
                    return content, {"tokens_in": tokens_in, "tokens_out": tokens_out}
                    
        except Exception as e:
            self.usage.record_request(model, api_key, error=True)
            if circuit:
                circuit.record_error()
            if self.metrics.metric_enabled():
                self.metrics._llm_requests.labels(
                    agent_role=agent_role, model=model.name, status="error", provider="openrouter"
                ).inc()
                self.metrics._llm_errors.labels(
                    agent_role=agent_role, model=model.name,
                    error_type=type(e).__name__, provider="openrouter"
                ).inc()
            if self.db_cfg:
                await self._log_cost(model, 0, 0, time.perf_counter() - start, False, agent_role, str(e))
            raise
    
    async def _call_ollama(self, model, system_prompt, user_message,
                          temperature, agent_role, deadline_seconds):
        """Local Ollama call"""
        import aiohttp
        import asyncio
        
        payload = {
            "model": model.model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "temperature": temperature,
            "stream": False,
        }
        
        start = time.perf_counter()
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=deadline_seconds)) as session:
                async with session.post(
                    f"{model.api_base}/chat/completions",
                    json=payload,
                ) as resp:
                    if resp.status >= 400:
                        text = await resp.text()
                        raise ProviderError(f"Ollama {resp.status}: {text}")
                    
                    data = await resp.json()
                    content = data["message"]["content"]
                    
                    # Ollama doesn't return token usage reliably
                    tokens_in = len(system_prompt + user_message) // 4  # Rough estimate
                    tokens_out = len(content) // 4
                    
                    self.usage.record_request(model, "default", tokens_in, tokens_out)
                    
                    if self.metrics.metric_enabled():
                        duration = time.perf_counter() - start
                        self.metrics._llm_requests.labels(
                            agent_role=agent_role, model=model.name, status="success", provider="ollama"
                        ).inc()
                        self.metrics._llm_duration.labels(
                            agent_role=agent_role, model=model.name, provider="ollama"
                        ).observe(duration)
                    
                    return content, {"tokens_in": tokens_in, "tokens_out": tokens_out}
                    
        except Exception as e:
            self.usage.record_request(model, "default", error=True)
            if self.metrics.metric_enabled():
                self.metrics._llm_requests.labels(
                    agent_role=agent_role, model=model.name, status="error", provider="ollama"
                ).inc()
            raise
    
    async def _log_cost(self, model: ModelEndpoint, tokens_in: int, tokens_out: int,
                       duration: float, success: bool, agent_role: str, error_msg: str = None):
        """Log cost to AiCostLog table (reuse existing pattern)"""
        from src.database import get_sessionmaker
        from src.models.father import AiCostLog
        from datetime import datetime, timezone
        
        cost = (tokens_in / 1000) * model.cost_per_1k_input + \
               (tokens_out / 1000) * model.cost_per_1k_output
        
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            cl = AiCostLog(
                agent_role=agent_role,
                model=model.name,
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                cost=cost,
                duration_ms=int(duration * 1000),
                success=success,
                error_message=error_msg,
            )
            session.add(cl)
            await session.commit()
    
    def force_tier(self, tier: ModelTier, duration_seconds: float = None):
        """Manual override for complex tasks"""
        self.current_tier = tier
        if duration_seconds:
            self.manual_override_until = time.time() + duration_seconds
        else:
            self.manual_override_until = None
    
    def clear_override(self):
        """Return to automatic mode"""
        self.manual_override = None
        self.manual_override_until = None
        self.current_tier = ModelTier.FREE_FAST
    
    def get_cost_report(self) -> dict:
        """Generate cost report for dashboard"""
        total_cost = 0.0
        by_model = {}
        
        for (model_name, api_key, day), count in self.usage.counts.items():
            model = next((m for m in self.model_chain if m.name == model_name), None)
            if not model:
                continue
            
            tokens_in = self.usage.tokens_in.get((model_name, api_key, day), 0)
            tokens_out = self.usage.tokens_out.get((model_name, api_key, day), 0)
            cost = (tokens_in / 1000) * model.cost_per_1k_input + \
                   (tokens_out / 1000) * model.cost_per_1k_output
            
            total_cost += cost
            by_model[model_name] = {
                "requests": count,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "cost_usd": round(cost, 6),
                "tier": model.tier.name,
            }
        
        return {
            "total_cost_usd": round(total_cost, 6),
            "by_model": by_model,
            "current_tier": self.current_tier.name,
            "manual_override": self.manual_override.name if self.manual_override else None,
        }
```

### 5.3 Configuration: `config/botops.toml`

```toml
# config/botops.toml
# All settings for BotOps Agent - Model Router, Guidance, Anomaly Detection, Client Assist, Human Queue

[model_router]
# Model chain - ordered by preference (can override via env: BOTOPS_MODEL_CHAIN)
model_chain = [
    "groq-llama-3.1-8b",
    "openrouter-gemma-2-9b",
    "together-qwen-2.5-7b",
    "ollama-phi35-mini",
    "openrouter-gpt4o-mini",
    "openrouter-claude-3.5-haiku",
]

# Feature flags
enable_local_fallback = false          # Ollama local models (requires ollama serve)
prefer_speed = true                    # Prefer Groq for speed
require_tools_for_agent = true         # Agent tasks need function calling
require_json_for_structured = true     # Structured output needs json_mode

# Health checks
health_check_interval_seconds = 300    # Check model health every 5 minutes
health_check_timeout_seconds = 5       # Timeout for health check ping

# Tier thresholds
free_fast_daily_limit = 16400          # Sum of all free fast models daily limit
cheap_paid_daily_limit = 5000          # Auto-fallback budget (daily)
premium_manual_only = true             # Require explicit approval for PREMIUM tier

# Rate limit handling
parse_rate_limit_headers = true        # Parse x-ratelimit-* headers from responses
rate_limit_buffer_pct = 10             # Keep 10% buffer before considering exhausted

# Multi-key rotation
# Set env vars as comma-separated: GROQ_API_KEY="key1,key2,key3"
# Router will rotate keys when one hits daily limit

[model_router.groq]
api_key_env = "GROQ_API_KEY"
models = [
    { name = "llama-3.1-8b-instant", daily_limit = 14400, rpm = 30, priority = 1, free = true },
    { name = "llama-3.1-70b-versatile", daily_limit = 1000, rpm = 10, priority = 2, free = true },
]

[model_router.openrouter]
api_key_env = "OPENROUTER_API_KEY"
models = [
    { name = "google/gemma-2-9b-it:free", daily_limit = 1000, rpm = 20, priority = 1, free = true },
    { name = "mistralai/mistral-7b-instruct:free", daily_limit = 1000, rpm = 20, priority = 2, free = true },
    { name = "openai/gpt-4o-mini", daily_limit = 10000, rpm = 100, priority = 1, free = false },
    { name = "anthropic/claude-3.5-haiku", daily_limit = 10000, rpm = 50, priority = 2, free = false },
]

[model_router.together]
api_key_env = "TOGETHER_API_KEY"
models = [
    { name = "Qwen/Qwen2.5-7B-Instruct-Turbo", daily_limit = 1000, rpm = 20, priority = 1, free = true },
]

[model_router.ollama]
api_base = "http://localhost:11434/v1"
enabled = false  # Controlled by enable_local_fallback above
models = [
    { name = "phi3.5:mini", daily_limit = 999999, rpm = 60, priority = 1, free = true },
    { name = "llama3.2:3b", daily_limit = 999999, rpm = 60, priority = 2, free = true },
]

[guidance_engine]
# When child bot asks for fallback
enabled = true
max_context_tokens = 8000
include_business_context = true
include_recent_events = true
recent_events_limit = 20
response_format = "structured"  # Returns {answer, actions[], kb_update, confidence}

# Prompt templates
system_prompt_template = """
Ti si BotOps Agent - tehnički asistent za Father Bot sistem.
Tvoja uloga: pomagaš child botovima da daju precizne odgovore klijentima.

KONTEKST:
- Father bot upravlja {child_count} child botova
- Child bot ID: {child_bot_id}
- Pitanje klijenta: {question}
- Poslovni kontekst: {business_context}
- Nedavni event-i: {recent_events}

PRAVILA:
1. Ako znaš odgovor na osnovu konteksta → vrati tačan odgovor SA action dugmetima
2. Ako ne znaš → vrati "unknown" SA predlogom šta klijent da uradi
3. Uvek vrati JSON: {{"type": "answer|unknown|escalate", "text": "...", "actions": [...], "kb_update": {{...}}, "confidence": 0.XX}}
4. Actions = dugmadi za klijenta: [{{"label": "Prikaži usluge", "action": "show_services"}}, ...]
5. kb_update = ako odgovor treba sačuvati u KB: {{"question": "...", "answer": "..."}}

ODGOVOR FORMAT (JSON only):
"""

[anomaly_detector]
enabled = true
check_interval_seconds = 600  # 10 minutes
lookback_hours = 24

# Anomaly rules
rules = [
    { name = "high_fallback_rate", metric = "fallback_rate", threshold = 0.3, window = "1h", severity = "warning" },
    { name = "booking_drop", metric = "booking_rate_change", threshold = -0.2, window = "6h", severity = "critical" },
    { name = "repeated_questions", metric = "unique_questions_ratio", threshold = 0.1, window = "1h", severity = "warning" },
    { name = "bot_stuck", metric = "no_response_seconds", threshold = 300, window = "5m", severity = "critical" },
    { name = "payment_failures", metric = "failed_payments", threshold = 3, window = "1h", severity = "critical" },
    { name = "knowledge_gap", metric = "fallback_unknown_count", threshold = 10, window = "1h", severity = "warning" },
    { name = "father_overloaded", metric = "child_bot_count", threshold = 22, window = "current", severity = "warning" },  # 90% of 25
]

[client_assist]
enabled = true
max_conversation_turns = 10
include_config_examples = true
action_buttons = true

# Supported action types
actions = [
    "show_config",           # Show current TOML config
    "edit_config",           # Open config editor
    "restart_bot",           # Restart child bot
    "update_kb",             # Add to knowledge base
    "change_schedule",       # Modify schedule
    "change_services",       # Modify services
    "generate_report",       # Generate custom report
    "contact_support",       # Create human task
]

[human_queue]
enabled = true
notification_channels = ["telegram", "dashboard_sse", "email"]
telegram_bot_token_env = "HUMAN_ALERT_BOT_TOKEN"
admin_chat_ids_env = "ADMIN_CHAT_IDS"
email_smtp_env = "SMTP_CONFIG"

# Task types and auto-assignment
task_types = [
    { name = "respond_to_client", auto_assign = false, sla_minutes = 30 },
    { name = "fix_appointment", auto_assign = false, sla_minutes = 15 },
    { name = "update_knowledge", auto_assign = true, sla_minutes = 60 },
    { name = "approve_action", auto_assign = false, sla_minutes = 10 },
    { name = "configure_bot", auto_assign = true, sla_minutes = 120 },
    { name = "debug_issue", auto_assign = false, sla_minutes = 60 },
]

[cost_dashboard]
enabled = true
show_in_godfather = true
show_in_father = true
alert_threshold_usd_per_day = 1.00
alert_threshold_usd_per_month = 20.00

[scheduler]
# Background jobs
anomaly_check_cron = "*/10 * * * *"     # Every 10 minutes
weekly_insight_cron = "0 9 * * 1"       # Monday 9am
cost_report_cron = "0 0 * * *"          # Daily midnight
kb_cleanup_cron = "0 3 * * 0"           # Sunday 3am
```

---

## 6. Guidance Engine - Detailed Specification

### 6.1 Purpose
When child bot calls `/api/fallback` and KB lookup fails, Father's Guidance Engine generates a **structured response** that includes:
- Answer text (or "unknown")
- **Action buttons** for client (show services, book appointment, contact support)
- **KB update** proposal (if answer should be cached)
- Confidence score
- Escalation flag

### 6.2 Input/Output Contract

```python
# src/father/botops/guidance_engine.py

from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum

class GuidanceType(str, Enum):
    ANSWER = "answer"           # Direct answer with actions
    UNKNOWN = "unknown"         # Don't know, suggest next steps
    ESCALATE = "escalate"       # Need human intervention

@dataclass
class ActionButton:
    label: str                  # Button text
    action: str                 # Action identifier
    payload: Dict[str, Any] = field(default_factory=dict)
    style: str = "primary"      # primary, secondary, danger

@dataclass
class KBUpdate:
    question: str
    answer: str
    keywords: List[str] = field(default_factory=list)
    confidence: float = 0.8

@dataclass
class GuidanceResponse:
    type: GuidanceType
    text: str                   # Main response text
    actions: List[ActionButton] = field(default_factory=list)
    kb_update: Optional[KBUpdate] = None
    confidence: float = 0.0
    escalate_reason: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class GuidanceRequest:
    child_bot_id: str
    question: str
    role: str = "client"        # client, owner, employee
    business_context: str = ""
    recent_events: List[Dict] = field(default_factory=list)
    sender_id: Optional[str] = None
    help_enabled: bool = True
```

### 6.3 Implementation

```python
# src/father/botops/guidance_engine.py (continued)

import json
import logging
from src.father.botops.model_router import ModelRouter, ModelTier

logger = logging.getLogger(__name__)

GUIDANCE_SYSTEM_PROMPT = """Ti si BotOps Agent - tehnički asistent za Father Bot sistem.

Tvoja uloga: Pomažeš child botovima da daju PRECIZNE, AKCIJSKE odgovore klijentima.

KONTEKST:
- Father bot upravlja {child_count} child botova
- Child bot ID: {child_bot_id}
- Uloga pitanja: {role} (client/owner/employee)
- Pitanje klijenta: {question}
- Poslovni kontekst (usluge, cene, radno vreme, lokacije): {business_context}
- Nedavni event-i (poslednjih 24h): {recent_events}

PRAVILA ODGOVORA:
1. ANALIZIRAJ pitanje i kontekst
2. AKO ZNAŠ ODGOVOR na osnovu konteksta:
   - Vrati type="answer"
   - Tekst: kratak, precizan, na srpskom
   - Actions: 1-3 dugmića za sledeće korake klijenta
   - kb_update: predlog za keširanje u Knowledge Base
   - Confidence: 0.7-1.0
3. AKO NE ZNAŠ ODGOVOR:
   - Vrati type="unknown"
   - Tekst: "Nemam tu informaciju, ali evo šta možeš da uradiš:"
   - Actions: relevantne akcije (prikaži usluge, kontaktiraj vlasnika, itd.)
   - Confidence: 0.0-0.3
4. AKO JE PITANJE VAN DOMENA ili ZAHTEVA LJUDSKU INTERVENCIJU:
   - Vrati type="escalate"
   - Tekst: objašnjenje zašto
   - Actions: ["contact_support"]
   - escalate_reason: razlog

FORMAT ODGOVORA (SAMO JSON, BEZ OBAVEZNE PROSE):
{
  "type": "answer|unknown|escalate",
  "text": "Odgovor tekst...",
  "actions": [
    {"label": "Prikaži usluge", "action": "show_services", "style": "primary"},
    {"label": "Zakaži termin", "action": "book_appointment", "style": "primary"}
  ],
  "kb_update": {"question": "...", "answer": "...", "confidence": 0.9},
  "confidence": 0.85,
  "escalate_reason": null
}"""

class GuidanceEngine:
    def __init__(self, model_router: ModelRouter, db_cfg):
        self.model_router = model_router
        self.db_cfg = db_cfg
    
    async def generate_guidance(self, request: GuidanceRequest) -> GuidanceResponse:
        """Main entry point - called from fallback route"""
        
        # Build system prompt with context
        system_prompt = GUIDANCE_SYSTEM_PROMPT.format(
            child_count=await self._get_child_count(),
            child_bot_id=request.child_bot_id,
            role=request.role,
            question=request.question,
            business_context=request.business_context,
            recent_events=self._format_events(request.recent_events),
        )
        
        user_message = f'Pitanje: "{request.question}"\n\nVrati SAMO JSON kao definisan u uputstvu.'
        
        # Use FREE_FAST tier for guidance (speed critical)
        model = self.model_router.get_available_model(
            required_tier=ModelTier.FREE_FAST,
            need_json=True,
            prefer_speed=True
        )
        
        try:
            content, usage = await self.model_router.chat_completion(
                system_prompt=system_prompt,
                user_message=user_message,
                model=model,
                temperature=0.1,
                agent_role="guidance",
                deadline_seconds=5.0  # Fast!
            )
            
            # Parse JSON response
            try:
                parsed = json.loads(content)
                return GuidanceResponse(
                    type=GuidanceType(parsed.get("type", "unknown")),
                    text=parsed.get("text", "Nemam te informacije."),
                    actions=[
                        ActionButton(**a) for a in parsed.get("actions", [])
                    ],
                    kb_update=KBUpdate(**parsed["kb_update"]) if parsed.get("kb_update") else None,
                    confidence=float(parsed.get("confidence", 0.5)),
                    escalate_reason=parsed.get("escalate_reason"),
                    metadata={"model": model.name, "tokens": usage}
                )
            except (json.JSONDecodeError, KeyError, ValueError) as e:
                logger.warning("Guidance JSON parse failed: %s, raw: %s", e, content[:200])
                # Fallback response
                return GuidanceResponse(
                    type=GuidanceType.UNKNOWN,
                    text="Nemam te informacije, potrudicu se da ih za vas dobavim!",
                    actions=[
                        ActionButton(label="Prikaži usluge", action="show_services"),
                        ActionButton(label="Kontaktiraj vlasnika", action="contact_owner"),
                    ],
                    confidence=0.1,
                    metadata={"parse_error": str(e)}
                )
                
        except Exception as e:
            logger.error("Guidance generation failed: %s", e)
            # Ultimate fallback
            return GuidanceResponse(
                type=GuidanceType.ESCALATE,
                text="Tehnička greška pri generisanju odgovora. Molimo kontaktirajte podršku.",
                actions=[ActionButton(label="Kontaktiraj podršku", action="contact_support", style="danger")],
                confidence=0.0,
                escalate_reason=f"model_error: {type(e).__name__}",
                metadata={"error": str(e)}
            )
    
    def _format_events(self, events: List[Dict]) -> str:
        if not events:
            return "nema nedavnih događaja"
        lines = []
        for e in events[-10:]:  # Last 10
            lines.append(f"- {e.get('event_type', 'unknown')}: {e.get('payload', {})}")
        return "\n".join(lines)
    
    async def _get_child_count(self) -> int:
        from src.database import get_sessionmaker
        from src.models.father import FatherRegistry
        from sqlalchemy import select, func
        
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            result = await session.execute(
                select(func.count(FatherRegistry.father_id)).where(
                    FatherRegistry.is_active.is_(True),
                    FatherRegistry.status == "active"
                )
            )
            return result.scalar() or 0
```

### 6.4 Integration with Existing Fallback Route

```python
# MODIFICATION to src/father/routes/fallback.py

# ADD at top:
from src.father.botops.guidance_engine import GuidanceEngine, GuidanceRequest, GuidanceType
from src.father.botops.model_router import ModelRouter

# ADD in fallback_handler, REPLACE the _ask_llm call (lines 326-328):

# OLD:
# llm_result = await _ask_llm(bot_id, text, context, role=role, help_enabled=help_enabled)

# NEW:
# Initialize BotOps components (once per app startup)
botops_model_router = request.app.get("botops_model_router")
if not botops_model_router:
    from src.father.botops.model_router import ModelRouter
    botops_model_router = ModelRouter(db_cfg=request.app["db_cfg"])
    request.app["botops_model_router"] = botops_model_router

guidance_engine = request.app.get("botops_guidance_engine")
if not guidance_engine:
    from src.father.botops.guidance_engine import GuidanceEngine
    guidance_engine = GuidanceEngine(botops_model_router, request.app["db_cfg"])
    request.app["botops_guidance_engine"] = guidance_engine

# Get recent events for context
recent_events = await _get_recent_events(session, bot_id, limit=20)

# Generate guidance
guidance_request = GuidanceRequest(
    child_bot_id=bot_id,
    question=text,
    role=role,
    business_context=context,
    recent_events=recent_events,
    sender_id=sender_id,
    help_enabled=help_enabled,
)

guidance = await guidance_engine.generate_guidance(guidance_request)

# Convert to existing response format
answer_type = guidance.type.value
answer_text = guidance.text
escalate = guidance.type in (GuidanceType.UNKNOWN, GuidanceType.ESCALATE)

# Save KB update if provided
if guidance.kb_update and owner and guidance.type == GuidanceType.ANSWER:
    await _save_to_knowledge_base(session, owner.id, 
                                  guidance.kb_update.question, 
                                  guidance.kb_update.answer)

# Add actions to response metadata
response_data = {
    "type": answer_type,
    "text": _maybe_append_suggestion(answer_text, role, help_enabled),
    "escalate": escalate,
    "context": context if escalate else "",
    "botops": {
        "actions": [{"label": a.label, "action": a.action, "style": a.style} for a in guidance.actions],
        "confidence": guidance.confidence,
        "kb_update_proposed": guidance.kb_update is not None,
    }
}
```

---

## 7. Anomaly Detector - Detailed Specification

### 7.1 Purpose
Scheduled background job (every 10 min) that analyzes events from ALL child bots managed by this Father, detects anomalies, and creates alerts/tasks.

### 7.2 Anomaly Rules (Config-Driven)

```python
# src/father/botops/anomaly_detector.py

from dataclasses import dataclass
from typing import List, Dict, Any, Callable
from enum import Enum
import asyncio
from datetime import datetime, timedelta, timezone

class AnomalySeverity(Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"

@dataclass
class AnomalyRule:
    name: str
    metric: str                    # Metric to evaluate
    threshold: float               # Threshold value
    window: str                    # "1h", "6h", "24h", "current"
    severity: AnomalySeverity
    description: str
    cooldown_minutes: int = 60     # Don't re-alert for this period
    auto_action: str = None        # Optional: "create_kb_task", "restart_bot", etc.

@dataclass
class Anomaly:
    rule_name: str
    severity: AnomalySeverity
    bot_id: str
    father_id: str
    message: str
    value: float
    threshold: float
    window: str
    timestamp: datetime
    context: Dict[str, Any]
    suggested_actions: List[str]

# Built-in metric calculators
METRIC_CALCULATORS: Dict[str, Callable] = {}

def register_metric(name: str):
    def decorator(func: Callable):
        METRIC_CALCULATORS[name] = func
        return func
    return decorator

@register_metric("fallback_rate")
async def calc_fallback_rate(db_cfg, bot_id: str, window: str) -> float:
    """% of fallback requests that returned 'unknown' or 'escalate'"""
    from src.database import get_sessionmaker
    from src.models.father import AiCostLog
    from sqlalchemy import select, func
    
    hours = _parse_window(window)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total = await session.scalar(
            select(func.count(AiCostLog.id)).where(
                AiCostLog.agent_role == "fallback",
                AiCostLog.bot_id == bot_id,
                AiCostLog.created_at >= cutoff
            )
        ) or 0
        
        failed = await session.scalar(
            select(func.count(AiCostLog.id)).where(
                AiCostLog.agent_role == "fallback",
                AiCostLog.bot_id == bot_id,
                AiCostLog.created_at >= cutoff,
                AiCostLog.success.is_(False)
            )
        ) or 0
        
        return failed / total if total > 0 else 0.0

@register_metric("booking_rate_change")
async def calc_booking_rate_change(db_cfg, bot_id: str, window: str) -> float:
    """% change in bookings vs previous window"""
    from src.database import get_sessionmaker
    from src.models.child import Appointment
    from sqlalchemy import select, func
    
    hours = _parse_window(window)
    now = datetime.now(timezone.utc)
    current_start = now - timedelta(hours=hours)
    prev_start = current_start - timedelta(hours=hours)
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        current = await session.scalar(
            select(func.count(Appointment.id)).where(
                Appointment.owner_id == _get_owner_id(db_cfg, bot_id),
                Appointment.created_at >= current_start
            )
        ) or 0
        
        previous = await session.scalar(
            select(func.count(Appointment.id)).where(
                Appointment.owner_id == _get_owner_id(db_cfg, bot_id),
                Appointment.created_at >= prev_start,
                Appointment.created_at < current_start
            )
        ) or 0
        
        if previous == 0:
            return 0.0
        return (current - previous) / previous

@register_metric("unique_questions_ratio")
async def calc_unique_questions_ratio(db_cfg, bot_id: str, window: str) -> float:
    """Ratio of unique questions to total questions (low = repeated questions)"""
    from src.database import get_sessionmaker
    from src.models.child import BotQuestion
    from sqlalchemy import select, func
    
    hours = _parse_window(window)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total = await session.scalar(
            select(func.count(BotQuestion.id)).where(
                BotQuestion.owner_id == _get_owner_id(db_cfg, bot_id),
                BotQuestion.asked_at >= cutoff
            )
        ) or 0
        
        unique = await session.scalar(
            select(func.count(func.distinct(BotQuestion.question))).where(
                BotQuestion.owner_id == _get_owner_id(db_cfg, bot_id),
                BotQuestion.asked_at >= cutoff
            )
        ) or 0
        
        return unique / total if total > 0 else 1.0

@register_metric("no_response_seconds")
async def calc_no_response_seconds(db_cfg, bot_id: str, window: str) -> float:
    """Max time since last event from bot"""
    from src.database import get_sessionmaker
    from src.models.father import BotEvent
    from sqlalchemy import select, func
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        last_event = await session.scalar(
            select(func.max(BotEvent.created_at)).where(
                BotEvent.bot_id == bot_id
            )
        )
        
        if not last_event:
            return 999999
        
        return (datetime.now(timezone.utc) - last_event).total_seconds()

@register_metric("failed_payments")
async def calc_failed_payments(db_cfg, bot_id: str, window: str) -> float:
    """Count of failed payments in window"""
    from src.database import get_sessionmaker
    from src.models.child import Payment
    from sqlalchemy import select, func
    
    hours = _parse_window(window)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        count = await session.scalar(
            select(func.count(Payment.id)).where(
                Payment.owner_id == _get_owner_id(db_cfg, bot_id),
                Payment.created_at >= cutoff,
                Payment.status == "failed"
            )
        )
        return float(count or 0)

@register_metric("fallback_unknown_count")
async def calc_fallback_unknown_count(db_cfg, bot_id: str, window: str) -> float:
    """Count of fallback responses with type='unknown'"""
    from src.database import get_sessionmaker
    from src.models.father import AiCostLog
    from sqlalchemy import select, func
    
    hours = _parse_window(window)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Need to check error_message or custom field for "unknown" type
        count = await session.scalar(
            select(func.count(AiCostLog.id)).where(
                AiCostLog.agent_role == "fallback",
                AiCostLog.bot_id == bot_id,
                AiCostLog.created_at >= cutoff,
                AiCostLog.success.is_(False)
            )
        )
        return float(count or 0)

@register_metric("child_bot_count")
async def calc_child_bot_count(db_cfg, bot_id: str, window: str) -> float:
    """Current number of active child bots for this father"""
    # This is father-level metric, not per-bot
    from src.database import get_sessionmaker
    from src.models.father import BotRegistry
    from sqlalchemy import select, func
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        count = await session.scalar(
            select(func.count(BotRegistry.bot_id)).where(
                BotRegistry.father_id == _get_father_id(db_cfg, bot_id),
                BotRegistry.is_active.is_(True),
                BotRegistry.status == "active"
            )
        )
        return float(count or 0)

def _parse_window(window: str) -> int:
    if window.endswith("h"):
        return int(window[:-1])
    elif window.endswith("m"):
        return int(window[:-1]) / 60
    elif window == "current":
        return 0
    return 1

def _get_owner_id(db_cfg, bot_id: str) -> int:
    from src.database import get_sessionmaker
    from src.models.child import Owner
    from sqlalchemy import select
    
    sm = get_sessionmaker(db_cfg)
    # This would need proper implementation
    return 1  # Placeholder

def _get_father_id(db_cfg, bot_id: str) -> str:
    from src.database import get_sessionmaker
    from src.models.father import BotRegistry
    from sqlalchemy import select
    
    sm = get_sessionmaker(db_cfg)
    # Placeholder
    return "father1"
```

### 7.3 Anomaly Detector Service

```python
# src/father/botops/anomaly_detector.py (continued)

class AnomalyDetector:
    def __init__(self, db_cfg, model_router, human_queue, config: dict):
        self.db_cfg = db_cfg
        self.model_router = model_router
        self.human_queue = human_queue
        self.config = config
        self.rules = self._load_rules()
        self.last_alert = {}  # {(rule_name, bot_id): timestamp}
    
    def _load_rules(self) -> List[AnomalyRule]:
        rules = []
        for r in self.config.get("anomaly_detector", {}).get("rules", []):
            rules.append(AnomalyRule(
                name=r["name"],
                metric=r["metric"],
                threshold=r["threshold"],
                window=r["window"],
                severity=AnomalySeverity(r["severity"]),
                description=r.get("description", ""),
                cooldown_minutes=r.get("cooldown_minutes", 60),
                auto_action=r.get("auto_action"),
            ))
        return rules
    
    async def run_check(self) -> List[Anomaly]:
        """Run all anomaly checks for all active bots"""
        anomalies = []
        
        # Get all active child bots
        bot_ids = await self._get_active_bot_ids()
        
        for bot_id in bot_ids:
            for rule in self.rules:
                # Check cooldown
                cooldown_key = (rule.name, bot_id)
                if cooldown_key in self.last_alert:
                    elapsed = (datetime.now(timezone.utc) - self.last_alert[cooldown_key]).total_seconds() / 60
                    if elapsed < rule.cooldown_minutes:
                        continue
                
                # Calculate metric
                try:
                    calculator = METRIC_CALCULATORS.get(rule.metric)
                    if not calculator:
                        logger.warning("Unknown metric: %s", rule.metric)
                        continue
                    
                    value = await calculator(self.db_cfg, bot_id, rule.window)
                    
                    # Check threshold
                    triggered = self._check_threshold(value, rule.threshold, rule.name)
                    
                    if triggered:
                        anomaly = Anomaly(
                            rule_name=rule.name,
                            severity=rule.severity,
                            bot_id=bot_id,
                            father_id=await self._get_father_id(bot_id),
                            message=self._format_message(rule, value, bot_id),
                            value=value,
                            threshold=rule.threshold,
                            window=rule.window,
                            timestamp=datetime.now(timezone.utc),
                            context={"metric": rule.metric, "bot_id": bot_id},
                            suggested_actions=self._get_suggested_actions(rule)
                        )
                        anomalies.append(anomaly)
                        
                        # Update cooldown
                        self.last_alert[cooldown_key] = datetime.now(timezone.utc)
                        
                        # Execute auto-action if defined
                        if rule.auto_action:
                            await self._execute_auto_action(rule.auto_action, anomaly)
                        
                        # Create human task for critical/warning
                        if rule.severity in (AnomalySeverity.WARNING, AnomalySeverity.CRITICAL):
                            await self.human_queue.create_task_from_anomaly(anomaly)
                        
                        # Send notifications
                        await self._send_notifications(anomaly)
                        
                except Exception as e:
                    logger.error("Anomaly check failed for %s/%s: %s", bot_id, rule.name, e)
        
        return anomalies
    
    def _check_threshold(self, value: float, threshold: float, rule_name: str) -> bool:
        """Check if threshold is breached (supports both directions)"""
        # For negative thresholds (e.g., booking_drop -0.2), check if value <= threshold
        # For positive thresholds (e.g., fallback_rate 0.3), check if value >= threshold
        if threshold < 0:
            return value <= threshold
        return value >= threshold
    
    def _format_message(self, rule: AnomalyRule, value: float, bot_id: str) -> str:
        messages = {
            "fallback_rate": f"Bot {bot_id}: High fallback rate {value:.1%} (threshold: {rule.threshold:.1%})",
            "booking_rate_change": f"Bot {bot_id}: Booking rate dropped {value:.1%} (threshold: {rule.threshold:.1%})",
            "unique_questions_ratio": f"Bot {bot_id}: Low question diversity {value:.1%} (repeated questions)",
            "no_response_seconds": f"Bot {bot_id}: No events for {value:.0f}s (threshold: {rule.threshold}s)",
            "failed_payments": f"Bot {bot_id}: {int(value)} failed payments in window",
            "fallback_unknown_count": f"Bot {bot_id}: {int(value)} unknown fallback responses",
            "child_bot_count": f"Father at {int(value)}/25 capacity ({value/25:.0%})",
        }
        return messages.get(rule.name, f"Anomaly: {rule.name} = {value} (threshold: {rule.threshold})")
    
    def _get_suggested_actions(self, rule: AnomalyRule) -> List[str]:
        actions = {
            "fallback_rate": ["Review KB gaps", "Check model routing", "Add common Q&A"],
            "booking_rate_change": ["Check schedule conflicts", "Review pricing", "Check competitor activity"],
            "unique_questions_ratio": ["Analyze repeated questions", "Add to KB", "Update bot responses"],
            "no_response_seconds": ["Check bot health", "Restart bot", "Check Father connectivity"],
            "failed_payments": ["Check Stripe dashboard", "Contact affected clients", "Review payment flow"],
            "fallback_unknown_count": ["Run KB gap detection", "Add missing answers", "Review model prompts"],
            "child_bot_count": ["Consider spawning new Father", "Rebalance bots", "Check max_bots_per_father"],
        }
        return actions.get(rule.name, ["Investigate manually"])
    
    async def _execute_auto_action(self, action: str, anomaly: Anomaly):
        if action == "create_kb_task":
            await self.human_queue.create_task(
                task_type="update_knowledge",
                bot_id=anomaly.bot_id,
                title=f"KB Gap: {anomaly.rule_name}",
                description=anomaly.message,
                priority=2,
            )
        elif action == "restart_bot":
            # Would integrate with orchestrator
            pass
    
    async def _send_notifications(self, anomaly: Anomaly):
        # Telegram, Dashboard SSE, Email
        pass
    
    async def _get_active_bot_ids(self) -> List[str]:
        from src.database import get_sessionmaker
        from src.models.father import BotRegistry
        from sqlalchemy import select
        
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            result = await session.execute(
                select(BotRegistry.bot_id).where(
                    BotRegistry.is_active.is_(True),
                    BotRegistry.status == "active"
                )
            )
            return [row[0] for row in result.all()]
    
    async def _get_father_id(self, bot_id: str) -> str:
        from src.database import get_sessionmaker
        from src.models.father import BotRegistry
        from sqlalchemy import select
        
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            result = await session.execute(
                select(BotRegistry.father_id).where(BotRegistry.bot_id == bot_id)
            )
            return result.scalar() or "unknown"
```

### 7.4 Scheduler Integration

```python
# src/father/botops/scheduler.py

import asyncio
import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)

class BotOpsScheduler:
    def __init__(self, app):
        self.app = app
        self.scheduler = AsyncIOScheduler()
        self.anomaly_detector = app.get("botops_anomaly_detector")
        self.insight_generator = app.get("botops_insight_generator")
        self.cost_reporter = app.get("botops_cost_reporter")
    
    def start(self):
        config = self.app.get("botops_config", {})
        scheduler_config = config.get("scheduler", {})
        
        # Anomaly check - every 10 minutes
        self.scheduler.add_job(
            self._run_anomaly_check,
            CronTrigger.from_crontab(scheduler_config.get("anomaly_check_cron", "*/10 * * * *")),
            id="anomaly_check",
            max_instances=1,
            coalesce=True,
        )
        
        # Weekly insight - Monday 9am
        self.scheduler.add_job(
            self._run_weekly_insight,
            CronTrigger.from_crontab(scheduler_config.get("weekly_insight_cron", "0 9 * * 1")),
            id="weekly_insight",
            max_instances=1,
        )
        
        # Daily cost report - midnight
        self.scheduler.add_job(
            self._run_cost_report,
            CronTrigger.from_crontab(scheduler_config.get("cost_report_cron", "0 0 * * *")),
            id="cost_report",
            max_instances=1,
        )
        
        # KB cleanup - Sunday 3am
        self.scheduler.add_job(
            self._run_kb_cleanup,
            CronTrigger.from_crontab(scheduler_config.get("kb_cleanup_cron", "0 3 * * 0")),
            id="kb_cleanup",
            max_instances=1,
        )
        
        self.scheduler.start()
        logger.info("BotOps Scheduler started")
    
    def stop(self):
        self.scheduler.shutdown(wait=True)
        logger.info("BotOps Scheduler stopped")
    
    async def _run_anomaly_check(self):
        try:
            anomalies = await self.anomaly_detector.run_check()
            if anomalies:
                logger.info("Anomaly check found %d anomalies", len(anomalies))
        except Exception:
            logger.exception("Anomaly check failed")
    
    async def _run_weekly_insight(self):
        try:
            bot_ids = await self._get_all_active_bot_ids()
            for bot_id in bot_ids:
                insight = await self.insight_generator.generate_weekly_insight(bot_id)
                if insight:
                    # Send to admin via Telegram/Dashboard
                    await self._send_insight(insight)
        except Exception:
            logger.exception("Weekly insight failed")
    
    async def _run_cost_report(self):
        try:
            report = self.app["botops_model_router"].get_cost_report()
            # Send to admin
            await self._send_cost_report(report)
        except Exception:
            logger.exception("Cost report failed")
    
    async def _run_kb_cleanup(self):
        try:
            # Clean old KB entries, expired reviews, etc.
            pass
        except Exception:
            logger.exception("KB cleanup failed")
```

---

## 8. Client Assist API - Detailed Specification

### 8.1 Purpose
REST API for Client Portal - allows salon owners to ask questions in natural language and get guided assistance with action buttons.

### 8.2 API Endpoints

```python
# src/father/botops/client_assist.py

from aiohttp import web
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
import json

@dataclass
class ClientAssistRequest:
    bot_id: str
    client_id: str  # Owner telegram_id
    question: str
    conversation_history: List[Dict] = None
    context: Dict = None

@dataclass
class ClientAssistResponse:
    answer: str
    actions: List[Dict]  # [{"label": "...", "action": "...", "payload": {...}}]
    conversation_id: str
    turn: int
    can_auto_execute: bool  # Whether action can be executed automatically
    requires_confirmation: bool

# POST /api/botops/client/assist
async def client_assist_handler(request: web.Request) -> web.Response:
    """
    Client asks question, gets guided response with action buttons.
    
    Request:
    {
        "bot_id": "frizer-e276ed25",
        "client_id": "123456789",
        "question": "Kako da podesim radno vreme za subotu?",
        "conversation_history": [...],
        "context": {"current_page": "settings"}
    }
    
    Response:
    {
        "answer": "Za podešavanje radnog vremena u subotu...",
        "actions": [
            {"label": "Otvori podešavanja", "action": "open_settings", "payload": {"section": "schedule"}},
            {"label": "Prikaži trenutni raspored", "action": "show_schedule"},
            {"label": "Podesi za mene (subota 09-14)", "action": "set_schedule", "payload": {"day": "saturday", "start": "09:00", "end": "14:00"}}
        ],
        "conversation_id": "conv_abc123",
        "turn": 1,
        "can_auto_execute": true,
        "requires_confirmation": true
    }
    """
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON"}, status=400)
    
    req = ClientAssistRequest(
        bot_id=data.get("bot_id"),
        client_id=data.get("client_id"),
        question=data.get("question", ""),
        conversation_history=data.get("conversation_history", []),
        context=data.get("context", {}),
    )
    
    if not req.bot_id or not req.client_id or not req.question:
        return web.json_response({"error": "bot_id, client_id, question required"}, status=400)
    
    # Verify client owns this bot
    if not await _verify_bot_ownership(req.bot_id, req.client_id, request.app["db_cfg"]):
        return web.json_response({"error": "unauthorized"}, status=403)
    
    # Get or create conversation
    conv_id = data.get("conversation_id") or f"conv_{req.bot_id}_{req.client_id}_{int(time.time())}"
    
    # Process with Client Assistant Agent
    assistant = request.app.get("botops_client_assistant")
    if not assistant:
        from src.father.botops.client_assistant import ClientAssistant
        assistant = ClientAssistant(request.app["botops_model_router"], request.app["db_cfg"])
        request.app["botops_client_assistant"] = assistant
    
    response = await assistant.process_question(req, conv_id)
    
    return web.json_response({
        "answer": response.answer,
        "actions": response.actions,
        "conversation_id": conv_id,
        "turn": response.turn,
        "can_auto_execute": response.can_auto_execute,
        "requires_confirmation": response.requires_confirmation,
    })

# POST /api/botops/client/execute-action
async def client_execute_action_handler(request: web.Request) -> web.Response:
    """
    Client clicks action button - execute the action.
    
    Request:
    {
        "bot_id": "frizer-e276ed25",
        "client_id": "123456789",
        "action": "set_schedule",
        "payload": {"day": "saturday", "start": "09:00", "end": "14:00"},
        "confirmation": true
    }
    """
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON"}, status=400)
    
    bot_id = data.get("bot_id")
    client_id = data.get("client_id")
    action = data.get("action")
    payload = data.get("payload", {})
    confirmation = data.get("confirmation", False)
    
    if not all([bot_id, client_id, action]):
        return web.json_response({"error": "missing fields"}, status=400)
    
    if not await _verify_bot_ownership(bot_id, client_id, request.app["db_cfg"]):
        return web.json_response({"error": "unauthorized"}, status=403)
    
    # Execute action
    executor = request.app.get("botops_action_executor")
    if not executor:
        from src.father.botops.action_executor import ActionExecutor
        executor = ActionExecutor(request.app["db_cfg"])
        request.app["botops_action_executor"] = executor
    
    result = await executor.execute(action, bot_id, payload, confirmation)
    
    return web.json_response(result)

# GET /api/botops/client/conversation/{conversation_id}
async def client_get_conversation(request: web.Request) -> web.Response:
    """Get conversation history"""
    conv_id = request.match_info["conversation_id"]
    # Return stored conversation
    pass
```

### 8.3 Client Assistant Agent

```python
# src/father/botops/client_assistant.py

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
import json
import logging

logger = logging.getLogger(__name__)

CLIENT_ASSIST_SYSTEM_PROMPT = """Ti si BotOps Client Assistant - pomažeš vlasnicima salona da upravljaju svojim botovima.

KONTEKST:
- Bot ID: {bot_id}
- Vlasnik: {client_id}
- Trenutna stranica: {current_page}
- Pitanje: {question}
- Istorija razgovora: {history}

DOSTUPNE AKCIJE (vredi samo ove!):
1. show_config - Prikaži trenutnu konfiguraciju (TOML)
2. edit_config - Otvori editor konfiguracije
3. restart_bot - Restartuj child bot
4. update_kb - Dodaj/azuriraj Knowledge Base unos
5. change_schedule - Promeni radno vreme (payload: day, start, end)
6. change_services - Dodaj/izmeni/obriši usluge
7. generate_report - Generiši izveštaj (payload: type, period)
8. contact_support - Kreiraj task za ljudsku podršku

PRAVILA:
1. RAZUMI pitanje vlasnika
2. AKO MOŽEŠ DA ODGOVORIŠ SA KONFIGURACIJSKIM PODACIMA → vrati answer + actions
3. AKO TREBA DA IZMENIŠ KONFIGURACIJU → vrati action sa payload-om (requires_confirmation=true)
4. AKO NE ZNAŠ → vrati "contact_support" action
5. UVEK vrati JSON

FORMAT ODGOVORA:
{
  "answer": "Tekstualni odgovor na srpskom...",
  "actions": [
    {"label": "Prikaži raspored", "action": "show_config", "payload": {"section": "schedule"}},
    {"label": "Podesi subotu 09-14", "action": "change_schedule", "payload": {"day": "saturday", "start": "09:00", "end": "14:00"}}
  ],
  "can_auto_execute": false,
  "requires_confirmation": true,
  "turn": 1
}"""

@dataclass
class ClientAssistant:
    model_router: Any
    db_cfg: Any
    
    async def process_question(self, request: 'ClientAssistRequest', conversation_id: str) -> 'ClientAssistResponse':
        # Get bot config and context
        config = await self._get_bot_config(request.bot_id)
        business_context = await self._get_business_context(request.bot_id)
        
        system_prompt = CLIENT_ASSIST_SYSTEM_PROMPT.format(
            bot_id=request.bot_id,
            client_id=request.client_id,
            current_page=request.context.get("current_page", "unknown") if request.context else "unknown",
            question=request.question,
            history=self._format_history(request.conversation_history),
        )
        
        user_message = f'Pitanje: "{request.question}"\n\nVrati SAMO JSON.'
        
        model = self.model_router.get_available_model(
            required_tier=ModelTier.FREE_FAST,
            need_json=True,
        )
        
        try:
            content, _ = await self.model_router.chat_completion(
                system_prompt=system_prompt,
                user_message=user_message,
                model=model,
                temperature=0.1,
                agent_role="client_assist",
                deadline_seconds=5.0,
            )
            
            parsed = json.loads(content)
            
            return ClientAssistResponse(
                answer=parsed.get("answer", "Ne razumem pitanje. Možeš li da probas drugačije?"),
                actions=parsed.get("actions", []),
                conversation_id=conversation_id,
                turn=parsed.get("turn", 1),
                can_auto_execute=parsed.get("can_auto_execute", False),
                requires_confirmation=parsed.get("requires_confirmation", True),
            )
            
        except Exception as e:
            logger.error("Client assist failed: %s", e)
            return ClientAssistResponse(
                answer="Tehnička greška. Molim pokušaj ponovo ili kontaktiraj podršku.",
                actions=[{"label": "Kontaktiraj podršku", "action": "contact_support"}],
                conversation_id=conversation_id,
                turn=1,
                can_auto_execute=False,
                requires_confirmation=False,
            )
    
    def _format_history(self, history: List[Dict]) -> str:
        if not history:
            return "prazna"
        lines = []
        for h in history[-5:]:
            lines.append(f"Vlasnik: {h.get('question', '')} → Bot: {h.get('answer', '')[:50]}...")
        return "\n".join(lines)
    
    async def _get_bot_config(self, bot_id: str) -> Dict:
        # Read TOML config
        pass
    
    async def _get_business_context(self, bot_id: str) -> str:
        # Reuse existing _build_business_context from fallback.py
        pass
```

### 8.4 Action Executor

```python
# src/father/botops/action_executor.py

from dataclasses import dataclass
from typing import Dict, Any
import logging

logger = logging.getLogger(__name__)

@dataclass
class ActionResult:
    success: bool
    message: str
    data: Dict[str, Any] = None
    requires_restart: bool = False

class ActionExecutor:
    """Executes client-requested actions on bot configuration"""
    
    def __init__(self, db_cfg):
        self.db_cfg = db_cfg
        self.actions = {
            "show_config": self._show_config,
            "edit_config": self._edit_config,
            "restart_bot": self._restart_bot,
            "update_kb": self._update_kb,
            "change_schedule": self._change_schedule,
            "change_services": self._change_services,
            "generate_report": self._generate_report,
            "contact_support": self._contact_support,
        }
    
    async def execute(self, action: str, bot_id: str, payload: Dict, confirmed: bool) -> ActionResult:
        if action not in self.actions:
            return ActionResult(False, f"Unknown action: {action}")
        
        if not confirmed and action in ("change_schedule", "change_services", "restart_bot"):
            return ActionResult(False, "Action requires confirmation", {"requires_confirmation": True})
        
        try:
            return await self.actions[action](bot_id, payload)
        except Exception as e:
            logger.error("Action %s failed: %s", action, e)
            return ActionResult(False, f"Execution failed: {str(e)}")
    
    async def _show_config(self, bot_id: str, payload: Dict) -> ActionResult:
        # Read and return TOML config
        from src.config import load_config
        cfg = load_config(bot_id)
        # Convert to dict (excluding secrets)
        config_dict = cfg.model_dump(exclude={"bot": {"token_encrypted"}})
        return ActionResult(True, "Current configuration", {"config": config_dict})
    
    async def _change_schedule(self, bot_id: str, payload: Dict) -> ActionResult:
        """Update schedule in child bot database"""
        from src.database import child_session
        from src.models.child import Schedule
        from sqlalchemy import select, delete
        
        day = payload.get("day")
        start = payload.get("start")
        end = payload.get("end")
        
        if not all([day, start, end]):
            return ActionResult(False, "Missing day, start, or end")
        
        day_map = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, 
                   "friday": 4, "saturday": 5, "sunday": 6}
        
        async with child_session(self.db_cfg, bot_id) as session:
            # Delete existing for this day
            await session.execute(
                delete(Schedule).where(Schedule.day_of_week == day_map[day.lower()])
            )
            # Add new
            schedule = Schedule(
                owner_id=1,  # Get from context
                day_of_week=day_map[day.lower()],
                start_time=start,
                end_time=end,
            )
            session.add(schedule)
            await session.commit()
        
        return ActionResult(True, f"Schedule updated for {day}: {start}-{end}", 
                          {"requires_restart": True})
    
    async def _update_kb(self, bot_id: str, payload: Dict) -> ActionResult:
        question = payload.get("question")
        answer = payload.get("answer")
        if not question or not answer:
            return ActionResult(False, "Missing question or answer")
        
        from src.database import child_session
        from src.models.child import KnowledgeBase, Owner
        from sqlalchemy import select
        
        async with child_session(self.db_cfg, bot_id) as session:
            owner = (await session.execute(select(Owner).limit(1))).scalar_one_or_none()
            if not owner:
                return ActionResult(False, "No owner found")
            
            kb = KnowledgeBase(
                owner_id=owner.id,
                question=question[:500],
                answer=answer,
                answered=True,
            )
            session.add(kb)
            await session.commit()
        
        return ActionResult(True, "Knowledge base updated")
    
    async def _contact_support(self, bot_id: str, payload: Dict) -> ActionResult:
        # Create human task
        from src.father.botops.human_queue import HumanTaskQueue, TaskType
        
        queue = HumanTaskQueue()  # Get from app context
        task = await queue.create_task(
            task_type=TaskType.CONFIGURE_BOT,
            bot_id=bot_id,
            title=f"Client Support Request: {payload.get('topic', 'General')}",
            description=payload.get("description", "Client requested help"),
            priority=1,
        )
        
        return ActionResult(True, f"Support request created (task: {task.id})", {"task_id": task.id})
    
    # ... other actions
```

---

## 9. Human Task Queue - Detailed Specification

### 9.1 Data Models

```python
# src/father/botops/human_queue.py

from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum
from datetime import datetime, timezone
import uuid

class TaskType(str, Enum):
    RESPOND_TO_CLIENT = "respond_to_client"
    FIX_APPOINTMENT = "fix_appointment"
    UPDATE_KNOWLEDGE = "update_knowledge"
    APPROVE_ACTION = "approve_action"
    CONFIGURE_BOT = "configure_bot"
    DEBUG_ISSUE = "debug_issue"

class TaskStatus(str, Enum):
    PENDING = "pending"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    CANCELLED = "cancelled"

class TaskPriority(IntEnum):
    CRITICAL = 1
    HIGH = 2
    MEDIUM = 3
    LOW = 4

@dataclass
class HumanTask:
    id: str = field(default_factory=lambda: f"task_{uuid.uuid4().hex[:12]}")
    type: TaskType = TaskType.DEBUG_ISSUE
    title: str = ""
    description: str = ""
    bot_id: str = ""
    father_id: str = ""
    client_id: Optional[str] = None
    anomaly_id: Optional[str] = None
    status: TaskStatus = TaskStatus.PENDING
    priority: TaskPriority = TaskPriority.MEDIUM
    assigned_to: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    resolved_at: Optional[datetime] = None
    resolution: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    sla_due: Optional[datetime] = None
    
    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "type": self.type.value,
            "title": self.title,
            "description": self.description,
            "bot_id": self.bot_id,
            "father_id": self.father_id,
            "client_id": self.client_id,
            "status": self.status.value,
            "priority": self.priority.value,
            "assigned_to": self.assigned_to,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "resolution": self.resolution,
            "metadata": self.metadata,
            "sla_due": self.sla_due.isoformat() if self.sla_due else None,
        }
```

### 9.2 Task Queue Service

```python
# src/father/botops/human_queue.py (continued)

class HumanTaskQueue:
    def __init__(self, db_cfg, model_router, config: dict):
        self.db_cfg = db_cfg
        self.model_router = model_router
        self.config = config
        self.tasks: Dict[str, HumanTask] = {}  # In-memory cache
        self.notifiers = self._init_notifiers()
        self.handlers = {}
    
    def _init_notifiers(self) -> Dict:
        """Initialize notification channels"""
        from src.father.botops.notifications import (
            TelegramNotifier, DashboardSSNotifier, EmailNotifier
        )
        channels = self.config.get("human_queue", {}).get("notification_channels", [])
        notifiers = {}
        if "telegram" in channels:
            notifiers["telegram"] = TelegramNotifier(config)
        if "dashboard_sse" in channels:
            notifiers["dashboard_sse"] = DashboardSSNotifier()
        if "email" in channels:
            notifiers["email"] = EmailNotifier(config)
        return notifiers
    
    async def create_task(self, 
                         task_type: TaskType,
                         bot_id: str,
                         title: str,
                         description: str,
                         priority: TaskPriority = TaskPriority.MEDIUM,
                         father_id: str = None,
                         client_id: str = None,
                         anomaly_id: str = None,
                         metadata: Dict = None) -> HumanTask:
        """Create new human task"""
        
        task = HumanTask(
            type=task_type,
            bot_id=bot_id,
            father_id=father_id or await self._get_father_id(bot_id),
            client_id=client_id,
            anomaly_id=anomaly_id,
            title=title,
            description=description,
            priority=priority,
            metadata=metadata or {},
        )
        
        # Calculate SLA
        sla_minutes = self._get_sla_for_type(task_type)
        task.sla_due = datetime.now(timezone.utc) + timedelta(minutes=sla_minutes)
        
        # Persist to database
        await self._persist_task(task)
        
        # Cache
        self.tasks[task.id] = task
        
        # Notify
        await self._notify_task_created(task)
        
        # Auto-assign if configured
        if self._should_auto_assign(task_type):
            await self._auto_assign(task)
        
        return task
    
    async def create_task_from_anomaly(self, anomaly: 'Anomaly') -> HumanTask:
        """Create task from anomaly detection"""
        type_map = {
            "fallback_rate": TaskType.UPDATE_KNOWLEDGE,
            "booking_rate_change": TaskType.DEBUG_ISSUE,
            "unique_questions_ratio": TaskType.UPDATE_KNOWLEDGE,
            "no_response_seconds": TaskType.DEBUG_ISSUE,
            "failed_payments": TaskType.FIX_APPOINTMENT,
            "fallback_unknown_count": TaskType.UPDATE_KNOWLEDGE,
            "child_bot_count": TaskType.CONFIGURE_BOT,
        }
        
        task_type = type_map.get(anomaly.rule_name, TaskType.DEBUG_ISSUE)
        priority = TaskPriority.CRITICAL if anomaly.severity == AnomalySeverity.CRITICAL else TaskPriority.HIGH
        
        return await self.create_task(
            task_type=task_type,
            bot_id=anomaly.bot_id,
            father_id=anomaly.father_id,
            title=f"Anomaly: {anomaly.rule_name}",
            description=anomaly.message,
            priority=priority,
            anomaly_id=f"anomaly_{anomaly.rule_name}_{anomaly.bot_id}",
            metadata={
                "anomaly": {
                    "rule": anomaly.rule_name,
                    "value": anomaly.value,
                    "threshold": anomaly.threshold,
                    "suggested_actions": anomaly.suggested_actions,
                }
            }
        )
    
    async def assign_task(self, task_id: str, human_id: str) -> bool:
        """Assign task to human operator"""
        task = self.tasks.get(task_id)
        if not task:
            return False
        
        task.status = TaskStatus.ASSIGNED
        task.assigned_to = human_id
        task.updated_at = datetime.now(timezone.utc)
        await self._persist_task(task)
        await self._notify_task_assigned(task, human_id)
        return True
    
    async def resolve_task(self, task_id: str, human_id: str, resolution: str, 
                          action_data: Dict = None) -> bool:
        """Mark task as resolved with resolution details"""
        task = self.tasks.get(task_id)
        if not task:
            return False
        
        task.status = TaskStatus.RESOLVED
        task.assigned_to = human_id
        task.resolved_at = datetime.now(timezone.utc)
        task.resolution = resolution
        task.metadata["resolution_data"] = action_data or {}
        task.updated_at = datetime.now(timezone.utc)
        
        await self._persist_task(task)
        
        # Execute resolution handler if registered
        handler = self.handlers.get(task.type)
        if handler:
            await handler(task, resolution, action_data)
        
        await self._notify_task_resolved(task)
        return True
    
    async def get_pending_tasks(self, father_id: str = None, assigned_to: str = None) -> List[HumanTask]:
        """Get pending tasks with optional filters"""
        tasks = list(self.tasks.values())
        if father_id:
            tasks = [t for t in tasks if t.father_id == father_id]
        if assigned_to:
            tasks = [t for t in tasks if t.assigned_to == assigned_to]
        return [t for t in tasks if t.status in (TaskStatus.PENDING, TaskStatus.ASSIGNED, TaskStatus.IN_PROGRESS)]
    
    def register_handler(self, task_type: TaskType, handler):
        """Register resolution handler for task type"""
        self.handlers[task_type] = handler
    
    def _get_sla_for_type(self, task_type: TaskType) -> int:
        sla_map = self.config.get("human_queue", {}).get("task_types", [])
        for t in sla_map:
            if t["name"] == task_type.value:
                return t.get("sla_minutes", 60)
        return 60
    
    def _should_auto_assign(self, task_type: TaskType) -> bool:
        sla_map = self.config.get("human_queue", {}).get("task_types", [])
        for t in sla_map:
            if t["name"] == task_type.value:
                return t.get("auto_assign", False)
        return False
    
    async def _persist_task(self, task: HumanTask):
        """Save task to database"""
        from src.database import get_sessionmaker
        from src.models.father import HumanTask as HumanTaskModel
        from sqlalchemy import select
        
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            existing = await session.execute(
                select(HumanTaskModel).where(HumanTaskModel.id == task.id)
            )
            model = existing.scalar_one_or_none()
            
            if not model:
                model = HumanTaskModel(id=task.id)
                session.add(model)
            
            model.type = task.type.value
            model.title = task.title
            model.description = task.description
            model.bot_id = task.bot_id
            model.father_id = task.father_id
            model.client_id = task.client_id
            model.status = task.status.value
            model.priority = task.priority.value
            model.assigned_to = task.assigned_to
            model.resolution = task.resolution
            model.metadata = task.metadata
            model.sla_due = task.sla_due
            model.created_at = task.created_at
            model.updated_at = task.updated_at
            model.resolved_at = task.resolved_at
            
            await session.commit()
    
    async def _notify_task_created(self, task: HumanTask):
        for notifier in self.notifiers.values():
            try:
                await notifier.notify_task_created(task)
            except Exception:
                logger.exception("Notifier failed: %s", notifier)
    
    async def _notify_task_assigned(self, task: HumanTask, human_id: str):
        for notifier in self.notifiers.values():
            try:
                await notifier.notify_task_assigned(task, human_id)
            except Exception:
                pass
    
    async def _notify_task_resolved(self, task: HumanTask):
        for notifier in self.notifiers.values():
            try:
                await notifier.notify_task_resolved(task)
            except Exception:
                pass
    
    async def _get_father_id(self, bot_id: str) -> str:
        from src.database import get_sessionmaker
        from src.models.father import BotRegistry
        from sqlalchemy import select
        
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            result = await session.execute(
                select(BotRegistry.father_id).where(BotRegistry.bot_id == bot_id)
            )
            return result.scalar() or "unknown"
```

### 9.3 Notification Channels

```python
# src/father/botops/notifications.py

from abc import ABC, abstractmethod
from typing import Dict, Any
import aiohttp
import logging

logger = logging.getLogger(__name__)

class Notifier(ABC):
    @abstractmethod
    async def notify_task_created(self, task: 'HumanTask'):
        pass
    
    @abstractmethod
    async def notify_task_assigned(self, task: 'HumanTask', human_id: str):
        pass
    
    @abstractmethod
    async def notify_task_resolved(self, task: 'HumanTask'):
        pass

class TelegramNotifier(Notifier):
    def __init__(self, config: Dict):
        self.bot_token = config.get("telegram_bot_token_env", "HUMAN_ALERT_BOT_TOKEN")
        self.chat_ids = config.get("admin_chat_ids_env", "ADMIN_CHAT_IDS").split(",")
    
    async def _send(self, text: str, parse_mode: str = "HTML"):
        import os
        token = os.environ.get(self.bot_token)
        if not token:
            return
        
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        for chat_id in self.chat_ids:
            try:
                async with aiohttp.ClientSession() as session:
                    await session.post(url, json={
                        "chat_id": chat_id.strip(),
                        "text": text,
                        "parse_mode": parse_mode,
                    })
            except Exception:
                logger.exception("Telegram send failed")
    
    async def notify_task_created(self, task):
        severity_emoji = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}
        emoji = severity_emoji.get(task.priority.name.lower(), "⚪")
        
        text = (
            f"{emoji} <b>NOVI ZADATAK</b>\n"
            f"📋 <b>{task.title}</b>\n"
            f"🤖 Bot: <code>{task.bot_id}</code>\n"
            f"👤 Father: <code>{task.father_id}</code>\n"
            f"📝 {task.description}\n"
            f"⏰ SLA: {task.sla_due.strftime('%H:%M') if task.sla_due else 'N/A'}\n"
            f"🔗 /task_{task.id}"
        )
        await self._send(text)
    
    async def notify_task_assigned(self, task, human_id):
        text = f"✅ Zadatak <code>{task.id}</code> dodeljen: {human_id}"
        await self._send(text)
    
    async def notify_task_resolved(self, task):
        text = f"✅ Zadatak <code>{task.id}</code> REŠEN: {task.resolution[:100]}"
        await self._send(text)

class DashboardSSNotifier(Notifier):
    """Server-Sent Events for real-time dashboard updates"""
    
    def __init__(self):
        self.streams = set()
    
    def add_stream(self, response):
        self.streams.add(response)
    
    def remove_stream(self, response):
        self.streams.discard(response)
    
    async def _broadcast(self, event: str, data: Dict):
        import json
        message = f"event: {event}\ndata: {json.dumps(data)}\n\n"
        for stream in list(self.streams):
            try:
                await stream.write(message.encode())
            except Exception:
                self.streams.discard(stream)
    
    async def notify_task_created(self, task):
        await self._broadcast("task_created", task.to_dict())
    
    async def notify_task_assigned(self, task, human_id):
        await self._broadcast("task_assigned", {"task_id": task.id, "assigned_to": human_id})
    
    async def notify_task_resolved(self, task):
        await self._broadcast("task_resolved", {"task_id": task.id, "resolution": task.resolution})

class EmailNotifier(Notifier):
    def __init__(self, config: Dict):
        self.smtp_config = config.get("email_smtp_env", "SMTP_CONFIG")
    
    async def notify_task_created(self, task):
        # Implementation using aiosmtplib
        pass
    
    async def notify_task_assigned(self, task, human_id):
        pass
    
    async def notify_task_resolved(self, task):
        pass
```

---

## 10. Integration Points - How Everything Connects

### 10.1 Father Bot Startup Integration

```python
# MODIFICATION to src/father/__init__.py or main entry point

async def setup_botops(app: web.Application):
    """Initialize BotOps components on Father bot startup"""
    from src.father.botops.model_router import ModelRouter
    from src.father.botops.guidance_engine import GuidanceEngine
    from src.father.botops.anomaly_detector import AnomalyDetector
    from src.father.botops.client_assistant import ClientAssistant
    from src.father.botops.human_queue import HumanTaskQueue
    from src.father.botops.scheduler import BotOpsScheduler
    from src.config import load_config
    import toml
    
    # Load config
    config_path = Path("config/botops.toml")
    if config_path.exists():
        botops_config = toml.load(config_path)
    else:
        botops_config = {}
    
    db_cfg = app["db_cfg"]
    
    # 1. Model Router
    model_router = ModelRouter(db_cfg=db_cfg)
    app["botops_model_router"] = model_router
    
    # 2. Guidance Engine
    guidance_engine = GuidanceEngine(model_router, db_cfg)
    app["botops_guidance_engine"] = guidance_engine
    
    # 3. Human Task Queue
    human_queue = HumanTaskQueue(db_cfg, model_router, botops_config)
    app["botops_human_queue"] = human_queue
    
    # 4. Anomaly Detector
    anomaly_detector = AnomalyDetector(db_cfg, model_router, human_queue, botops_config)
    app["botops_anomaly_detector"] = anomaly_detector
    
    # 5. Client Assistant
    client_assistant = ClientAssistant(model_router, db_cfg)
    app["botops_client_assistant"] = client_assistant
    
    # 6. Scheduler
    scheduler = BotOpsScheduler(app)
    app["botops_scheduler"] = scheduler
    scheduler.start()
    
    # 6. Register routes
    from src.father.botops.routes import botops_routes
    app.add_routes(botops_routes)
    
    logger.info("BotOps Agent initialized")

async def cleanup_botops(app: web.Application):
    """Cleanup on shutdown"""
    scheduler = app.get("botops_scheduler")
    if scheduler:
        scheduler.stop()
    logger.info("BotOps Agent shutdown complete")

# Register in app lifecycle
app.on_startup.append(setup_botops)
app.on_cleanup.append(cleanup_botops)
```

### 10.2 New Routes: `src/father/botops/routes.py`

```python
# src/father/botops/routes.py

from aiohttp import web
from src.father.auth import require_auth

# Client Assist (public - client portal)
async def client_assist_handler(request): ...
async def client_execute_action_handler(request): ...
async def client_get_conversation(request): ...

# Admin/Internal (require auth)
async def get_model_status(request): ...
async def get_cost_dashboard(request): ...
async def force_tier(request): ...
async def clear_tier_override(request): ...

async def get_anomalies(request): ...
async def get_anomaly_rules(request): ...
async def update_anomaly_rule(request): ...

async def get_tasks(request): ...
async def assign_task(request): ...
async def resolve_task(request): ...
async def get_task_details(request): ...

async def get_guidance_stats(request): ...
async def get_client_assist_stats(request): ...

# SSE Streams
async def tasks_stream(request): ...
async def anomalies_stream(request): ...
async def cost_stream(request): ...

botops_routes = [
    # Client Portal (no auth - uses client_id verification)
    web.post("/api/botops/client/assist", client_assist_handler),
    web.post("/api/botops/client/execute-action", client_execute_action_handler),
    web.get("/api/botops/client/conversation/{conversation_id}", client_get_conversation),
    
    # Admin (require auth)
    web.get("/api/botops/model/status", get_model_status),
    web.get("/api/botops/cost/dashboard", get_cost_dashboard),
    web.post("/api/botops/model/force-tier", force_tier),
    web.post("/api/botops/model/clear-override", clear_tier_override),
    
    web.get("/api/botops/anomalies", get_anomalies),
    web.get("/api/botops/anomalies/rules", get_anomaly_rules),
    web.post("/api/botops/anomalies/rules", update_anomaly_rule),
    
    web.get("/api/botops/tasks", get_tasks),
    web.post("/api/botops/tasks/{task_id}/assign", assign_task),
    web.post("/api/botops/tasks/{task_id}/resolve", resolve_task),
    web.get("/api/botops/tasks/{task_id}", get_task_details),
    
    web.get("/api/botops/guidance/stats", get_guidance_stats),
    web.get("/api/botops/client-assist/stats", get_client_assist_stats),
    
    # SSE
    web.get("/api/botops/stream/tasks", tasks_stream),
    web.get("/api/botops/stream/anomalies", anomalies_stream),
    web.get("/api/botops/stream/cost", cost_stream),
]
```

### 10.3 Modified Fallback Route Integration

```python
# src/father/routes/fallback.py - MODIFICATIONS

# ADD imports at top
from src.father.botops.guidance_engine import GuidanceEngine, GuidanceRequest, GuidanceType
from src.father.botops.model_router import ModelRouter

# In fallback_handler function, REPLACE lines 326-328 (the _ask_llm call):

# --- START REPLACEMENT ---
# Initialize BotOps components (lazy init)
botops_model_router = request.app.get("botops_model_router")
if not botops_model_router:
    from src.father.botops.model_router import ModelRouter
    botops_model_router = ModelRouter(db_cfg=request.app["db_cfg"])
    request.app["botops_model_router"] = botops_model_router

guidance_engine = request.app.get("botops_guidance_engine")
if not guidance_engine:
    from src.father.botops.guidance_engine import GuidanceEngine
    guidance_engine = GuidanceEngine(botops_model_router, request.app["db_cfg"])
    request.app["botops_guidance_engine"] = guidance_engine

# Get recent events for context
recent_events = await _get_recent_events(session, bot_id, limit=20)

# Generate guidance using BotOps Agent
guidance_request = GuidanceRequest(
    child_bot_id=bot_id,
    question=text,
    role=role,
    business_context=context,
    recent_events=recent_events,
    sender_id=sender_id,
    help_enabled=help_enabled,
)

guidance = await guidance_engine.generate_guidance(guidance_request)

# Convert to existing response format
answer_type = guidance.type.value
answer_text = guidance.text
escalate = guidance.type in (GuidanceType.UNKNOWN, GuidanceType.ESCALATE)

# Save KB update if provided
if guidance.kb_update and owner and guidance.type == GuidanceType.ANSWER:
    await _save_to_knowledge_base(session, owner.id, 
                                  guidance.kb_update.question, 
                                  guidance.kb_update.answer)

# Log question if answered
if owner and answer_type == "answer":
    await _log_question(session, owner.id, text)

await session.commit()

# Self-improving detection (existing)
if answer_type == "unknown":
    task = asyncio.create_task(
        run_fallback_detection(bot_id, text, context, request.app["db_cfg"])
    )
    _detection_tasks.add(task)
    task.add_done_callback(_detection_tasks.discard)

# Log cost in father schema (existing)
async with father_sm() as fs:
    await _log_cost(fs, FALLBACK_MODEL, duration_ms, True, bot_id=bot_id)
    await fs.commit()

# Enhanced response with BotOps metadata
answer_text = _maybe_append_suggestion(answer_text, role, help_enabled)
if not help_enabled:
    answer_text = _strip_suggestion(answer_text)

return web.json_response({
    "type": answer_type,
    "text": answer_text,
    "escalate": escalate,
    "context": context if escalate else "",
    # NEW: BotOps enhancements
    "botops": {
        "guidance_type": guidance.type.value,
        "confidence": guidance.confidence,
        "actions": [
            {"label": a.label, "action": a.action, "style": a.style} 
            for a in guidance.actions
        ],
        "kb_update_proposed": guidance.kb_update is not None,
        "model_used": guidance.metadata.get("model"),
    }
})
# --- END REPLACEMENT ---
```

### 10.4 Database Migration

```sql
-- alembic/versions/xxxx_botops_tables.py

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'xxxx'
down_revision = 'previous_revision'

def upgrade():
    # Human Tasks table
    op.create_table(
        'human_tasks',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('type', sa.String(50), nullable=False),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('description', sa.Text, nullable=False),
        sa.Column('bot_id', sa.String(255), nullable=False),
        sa.Column('father_id', sa.String(255), nullable=False),
        sa.Column('client_id', sa.String(255), nullable=True),
        sa.Column('anomaly_id', sa.String(255), nullable=True),
        sa.Column('status', sa.String(20), default='pending'),
        sa.Column('priority', sa.Integer, default=3),
        sa.Column('assigned_to', sa.String(255), nullable=True),
        sa.Column('resolution', sa.Text, nullable=True),
        sa.Column('metadata', postgresql.JSONB, default={}),
        sa.Column('sla_due', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        schema='father'
    )
    
    op.create_index('ix_human_tasks_bot_id', 'human_tasks', ['bot_id'], schema='father')
    op.create_index('ix_human_tasks_father_id', 'human_tasks', ['father_id'], schema='father')
    op.create_index('ix_human_tasks_status', 'human_tasks', ['status'], schema='father')
    op.create_index('ix_human_tasks_assigned_to', 'human_tasks', ['assigned_to'], schema='father')
    op.create_index('ix_human_tasks_created_at', 'human_tasks', ['created_at'], schema='father')
    
    # Anomaly Log table
    op.create_table(
        'anomaly_log',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('rule_name', sa.String(100), nullable=False),
        sa.Column('severity', sa.String(20), nullable=False),
        sa.Column('bot_id', sa.String(255), nullable=False),
        sa.Column('father_id', sa.String(255), nullable=False),
        sa.Column('message', sa.Text, nullable=False),
        sa.Column('value', sa.Float, nullable=False),
        sa.Column('threshold', sa.Float, nullable=False),
        sa.Column('window', sa.String(20), nullable=False),
        sa.Column('context', postgresql.JSONB, default={}),
        sa.Column('suggested_actions', postgresql.JSONB, default=[]),
        sa.Column('task_id', sa.String(64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        schema='father'
    )
    
    op.create_index('ix_anomaly_log_bot_id', 'anomaly_log', ['bot_id'], schema='father')
    op.create_index('ix_anomaly_log_rule_name', 'anomaly_log', ['rule_name'], schema='father')
    op.create_index('ix_anomaly_log_created_at', 'anomaly_log', ['created_at'], schema='father')

def downgrade():
    op.drop_table('anomaly_log', schema='father')
    op.drop_table('human_tasks', schema='father')
```

### 10.5 Model Definitions

```python
# src/models/father/botops_models.py

from sqlalchemy import String, Text, Integer, DateTime, JSON, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime, timezone

from src.models.base import Base, IdentifiedMixin, TimestampMixin
from src.models.godfather import GODFATHER_SCHEMA

class HumanTask(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "human_tasks"
    __table_args__ = {"schema": GODFATHER_SCHEMA}
    
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    father_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    client_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    anomaly_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    priority: Mapped[int] = mapped_column(Integer, default=3)
    assigned_to: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata: Mapped[dict] = mapped_column(JSON, default={})
    sla_due: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class AnomalyLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "anomaly_log"
    __table_args__ = {"schema": GODFATHER_SCHEMA}
    
    rule_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    father_id: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[float] = mapped_column(nullable=False)
    threshold: Mapped[float] = mapped_column(nullable=False)
    window: Mapped[str] = mapped_column(String(20), nullable=False)
    context: Mapped[dict] = mapped_column(JSON, default={})
    suggested_actions: Mapped[list] = mapped_column(JSON, default=[])
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

# Add to src/models/father/__init__.py exports
```

---

## 11. Godfather Dashboard Integration

### 11.1 New BotOps Tab

```html
<!-- src/godfather/templates/botops_dashboard.html (partial) -->

<div class="botops-dashboard">
    <!-- Model Router Status -->
    <div class="card">
        <h2>🤖 Model Router</h2>
        <div class="tier-status">
            <div class="tier-box" data-tier="FREE_FAST">
                <h3>FREE & FAST</h3>
                <div class="models">
                    <span class="model active">Groq Llama 3.1 8B</span>
                    <span class="model">OpenRouter Gemma 2 9B</span>
                    <span class="model">Together Qwen 2.5 7B</span>
                </div>
                <div class="usage">Used: <span id="free-fast-usage">0</span>/16,400 today</div>
            </div>
            <div class="tier-box" data-tier="FREE_LOCAL">
                <h3>FREE LOCAL</h3>
                <div class="models">
                    <span class="model">Ollama Phi-3.5 Mini</span>
                </div>
                <div class="usage">Unlimited (local)</div>
            </div>
            <div class="tier-box warning" data-tier="CHEAP_PAID">
                <h3>CHEAP PAID (Auto-fallback)</h3>
                <div class="models">
                    <span class="model">GPT-4o-mini ($0.15/M)</span>
                    <span class="model">Claude 3.5 Haiku ($0.25/M)</span>
                </div>
                <div class="usage">Standby - activates when free exhausted</div>
            </div>
        </div>
        <div class="cost-summary">
            <h4>Today's Cost: <span id="total-cost">$0.000000</span></h4>
            <button id="force-tier-btn" class="btn btn-warning">Force Premium Tier</button>
        </div>
    </div>
    
    <!-- Anomalies -->
    <div class="card">
        <h2>⚠️ Anomalies (Last 24h)</h2>
        <table id="anomalies-table">
            <thead>
                <tr><th>Time</th><th>Bot</th><th>Rule</th><th>Severity</th><th>Value</th><th>Actions</th></tr>
            </thead>
            <tbody id="anomalies-body"></tbody>
        </table>
    </div>
    
    <!-- Human Tasks -->
    <div class="card">
        <h2>👥 Human Tasks</h2>
        <div class="task-filters">
            <select id="task-status-filter">
                <option value="all">All</option>
                <option value="pending">Pending</option>
                <option value="assigned">Assigned</option>
                <option value="in_progress">In Progress</option>
            </select>
        </div>
        <table id="tasks-table">
            <thead>
                <tr><th>ID</th><th>Type</th><th>Bot</th><th>Priority</th><th>Status</th><th>Assigned</th><th>Actions</th></tr>
            </thead>
            <tbody id="tasks-body"></tbody>
        </table>
    </div>
    
    <!-- Client Assist Stats -->
    <div class="card">
        <h2>💬 Client Assist</h2>
        <div class="stats-grid">
            <div class="stat-box">
                <div class="value" id="ca-conversations">0</div>
                <div class="label">Conversations Today</div>
            </div>
            <div class="stat-box">
                <div class="value" id="ca-auto-resolved">0</div>
                <div class="label">Auto-Resolved</div>
            </div>
            <div class="stat-box">
                <div class="value" id="ca-escalated">0</div>
                <div class="label">Escalated to Human</div>
            </div>
        </div>
    </div>
</div>

<script>
// SSE connections for real-time updates
const taskStream = new EventSource('/api/botops/stream/tasks');
taskStream.addEventListener('task_created', e => updateTasks(JSON.parse(e.data)));
taskStream.addEventListener('task_assigned', e => updateTasks(JSON.parse(e.data)));
taskStream.addEventListener('task_resolved', e => updateTasks(JSON.parse(e.data)));

const anomalyStream = new EventSource('/api/botops/stream/anomalies');
anomalyStream.addEventListener('anomaly_detected', e => updateAnomalies(JSON.parse(e.data)));

const costStream = new EventSource('/api/botops/stream/cost');
costStream.addEventListener('cost_update', e => updateCost(JSON.parse(e.data)));

// Polling fallback
setInterval(() => fetch('/api/botops/model/status').then(r => r.json()).then(updateModelStatus), 30000);
</script>
```

---

## 12. Configuration Summary

### 12.1 Required Environment Variables

```bash
# Model API Keys (at least one required for FREE tier)
# Multi-key rotation supported: comma-separated values
# Example: GROQ_API_KEY="gsk_key1,gsk_key2,gsk_key3"
GROQ_API_KEY="gsk_xxxx"                    # Primary - free, fast (14,400 req/day)
OPENROUTER_API_KEY="sk-or-xxxx"            # Fallback - free + paid models
TOGETHER_API_KEY="tgp_xxxx"                # Optional - free tier (1,000 req/day)
# OLLAMA - no key needed, runs locally (enabled via config: enable_local_fallback = true)

# Human Queue Notifications
HUMAN_ALERT_BOT_TOKEN="xxxx:xxxx"          # Telegram bot for alerts (create via @BotFather)
ADMIN_CHAT_IDS="123456789,987654321"       # Comma-separated Telegram chat IDs for alerts
SMTP_CONFIG="host:port:user:pass:from"     # Email notifications (optional)

# Existing (already required)
BOT_MASTER_KEY="xxxx"                      # Father auth for API endpoints
```

### 12.2 Optional: Local Ollama Setup (enable_local_fallback = true)

```bash
# Install Ollama
curl -fsSL https://ollama.ai/install.sh | sh

# Pull models (choose based on available RAM)
ollama pull phi3.5:mini      # 2.2GB - fast, good for guidance
ollama pull llama3.2:3b      # 2.0GB - alternative
ollama pull qwen2.5:7b       # 4.7GB - better quality

# Run server (in background)
ollama serve  # Runs on localhost:11434

# Enable in config/botops.toml:
# [model_router]
# enable_local_fallback = true
```

### 12.3 Multi-Key Rotation Setup

```bash
# Set multiple API keys per provider (comma-separated)
# Router automatically rotates when one key hits daily limit

# Groq - multiple free tier keys
export GROQ_API_KEY="gsk_key1,gsk_key2,gsk_key3"

# OpenRouter - multiple keys for free + paid models
export OPENROUTER_API_KEY="sk-or-key1,sk-or-key2"

# Together AI
export TOGETHER_API_KEY="tgp_key1,tgp_key2"
```

---

## 13. Rollout Plan (4 Phases)

### Phase 1: Foundation (Week 1-2)
**Goal**: Model Router + Cost Tracking + Config + Health Checks + Rate Limit Parsing
- [ ] Create `src/father/botops/` module structure
- [ ] Implement `model_router.py` with all 4 tiers
- [ ] Implement `config/botops.toml` loader
- [ ] Add `AiCostLog` integration (reuse existing)
- [ ] Add Prometheus metrics for tier usage, costs, health checks
- [ ] Implement health check loop (every 5 min, lightweight ping)
- [ ] Implement rate limit header parsing (x-ratelimit-*)
- [ ] Implement multi-key rotation (comma-separated API keys)
- [ ] Implement provider rotation: Groq → OpenRouter free → Together → Ollama → Paid
- [ ] Reuse existing `FakeLLM` wrapper (src/crews/father/config.py) - NO CrewAI
- [ ] Unit tests for router logic, health checks, key rotation
- **Deliverable**: `python -m src.father.botops.model_router` works standalone with all features

### Phase 2: Guidance Engine (Week 2-3)
**Goal**: Enhance fallback with structured guidance
- [ ] Implement `guidance_engine.py` with prompt engineering
- [ ] Modify `fallback.py` to use Guidance Engine
- [ ] Add action buttons to fallback response
- [ ] KB update proposal from guidance
- [ ] Integration tests with child bot
- **Deliverable**: Child bot fallback returns `{answer, actions[], kb_update}`

### Phase 3: Anomaly Detection + Human Queue (Week 3-4)
**Goal**: Proactive monitoring + human escalation
- [ ] Implement `anomaly_detector.py` with all 7 rules
- [ ] Implement `human_queue.py` + notifications
- [ ] Telegram notifier + Dashboard SSE
- [ ] Scheduler integration (10min anomaly check)
- [ ] Database migration for `human_tasks`, `anomaly_log`
- [ ] Admin Telegram bot commands
- **Deliverable**: Anomalies detected → Telegram alert → Task in Dashboard

### Phase 4: Client Portal API + Dashboard (Week 4-5)
**Goal**: Self-service for salon owners
- [ ] Implement `client_assist.py` + `action_executor.py`
- [ ] Client Assist API endpoints
- [ ] Godfather Dashboard BotOps tab
- [ ] Cost Dashboard with real-time SSE
- [ ] End-to-end testing with real client
- **Deliverable**: Client asks "kako da podesim radno vreme" → gets guided steps + action buttons

---

## 14. Success Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| **LLM Cost** | $0/month (free tier only) | Cost Dashboard |
| **Fallback Answer Rate** | >80% answered without escalation | Guidance stats |
| **Anomaly Detection Latency** | <10 min from occurrence | Anomaly log timestamps |
| **Human Task Resolution** | <30 min for critical | Task SLA tracking |
| **Client Self-Service Rate** | >60% resolved without human | Client Assist stats |
| **Model Tier Escalation** | <5% requests to paid tier | Model Router metrics |
| **System Uptime** | 99.9% | Existing health checks |

---

## 15. Risk Mitigation

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| Free model rate limits too low | Medium | High | Multiple keys per provider, local Ollama fallback |
| Groq/OpenRouter API changes | Low | Medium | Abstract provider interface, easy to swap |
| Prompt injection in guidance | Low | High | Input sanitization (reuse `_sanitize_for_llm`) |
| Anomaly false positives | Medium | Medium | Cooldown periods, configurable thresholds |
| Database migration conflicts | Low | High | Test on staging, backward-compatible |
| Client portal security | Medium | High | Bot ownership verification, rate limiting |

---

## 16. Testing Strategy

### Unit Tests
```python
# tests/unit/test_botops_model_router.py
async def test_tier_escalation():
    router = ModelRouter()
    # Exhaust FREE_FAST
    for _ in range(16400):
        router.usage.record_request(free_model, "key1")
    # Next request should escalate
    model = router.get_available_model()
    assert model.tier == ModelTier.FREE_LOCAL

async def test_cost_tracking():
    router = ModelRouter()
    await router.chat_completion("sys", "user", model=paid_model)
    report = router.get_cost_report()
    assert report["total_cost_usd"] > 0

# tests/unit/test_botops_guidance_engine.py
async def test_guidance_returns_actions():
    engine = GuidanceEngine(router, db_cfg)
    response = await engine.generate_guidance(GuidanceRequest(...))
    assert response.type in (GuidanceType.ANSWER, GuidanceType.UNKNOWN)
    assert len(response.actions) > 0

# tests/unit/test_botops_anomaly_detector.py
async def test_fallback_rate_anomaly():
    detector = AnomalyDetector(...)
    anomalies = await detector.run_check()
    # Verify anomaly created when fallback_rate > 0.3
```

### Integration Tests
```python
# tests/integration/test_botops_fallback_integration.py
async def test_fallback_returns_botops_metadata():
    # Call /api/fallback
    # Verify response has botops.actions, botops.confidence
    pass

async def test_client_assist_flow():
    # POST /api/botops/client/assist
    # POST /api/botops/client/execute-action
    # Verify config changed
    pass
```

---

## 17. Appendix: File Structure

```
src/father/botops/
├── __init__.py
├── config.py                 # Config loader for botops.toml
├── model_router.py           # Core routing + cost tracking
├── guidance_engine.py        # Fallback → structured guidance
├── anomaly_detector.py       # Scheduled anomaly detection
├── client_assistant.py       # Client portal Q&A
├── action_executor.py        # Execute client actions
├── human_queue.py            # Task queue + persistence
├── notifications.py          # Telegram, SSE, Email
├── scheduler.py              # APScheduler integration
├── routes.py                 # All API endpoints
└── cost_dashboard.py         # Cost reporting utilities

config/
├── botops.toml               # Main configuration

src/models/father/
├── botops_models.py          # HumanTask, AnomalyLog models
└── __init__.py               # Export new models

alembic/versions/
└── xxxx_botops_tables.py     # Migration

src/godfather/templates/
└── botops_dashboard.html     # Dashboard partial

tests/
├── unit/test_botops_*.py
└── integration/test_botops_*.py
```

---

## 18. Approval Checklist

Before implementation begins:

- [ ] **Architecture reviewed** - Components fit existing Father bot patterns
- [ ] **Reuse verified** - All existing modules (groq_client, fallback, events, KB, observability) properly integrated
- [ ] **Config-driven** - No hardcoded model names, limits, prompts
- [ ] **Cost model clear** - Free tier primary, paid only as emergency fallback
- [ ] **Security reviewed** - Bot ownership verification, input sanitization, rate limits
- [ ] **Observability** - Metrics, logging, tracing for all new components
- [ ] **Rollback plan** - Feature flags to disable BotOps per component
- [ ] **Testing strategy** - Unit + integration tests defined

---

**Document Status**: Ready for review  
**Next Step**: Human approval → `writing-plans` skill → Implementation Phase 1