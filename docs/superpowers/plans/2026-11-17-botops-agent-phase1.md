# BotOps Agent Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Model Router with 4-tier fallback (FREE_FAST → FREE_LOCAL → CHEAP_PAID → PREMIUM), health checks, rate limit parsing, multi-key rotation, cost tracking, and config-driven setup. All inside `src/father/botops/` module.

**Architecture:** New `src/father/botops/` package with `model_router.py`, `config.py`, and integration into Father bot startup. Reuses existing `groq_client.py`, `openrouter_client.py`, `observability/*`, `FakeLLM` pattern. NO CrewAI.

**Tech Stack:** Python 3.11+, aiohttp, Groq SDK, SQLAlchemy 2.0, Prometheus client, APScheduler, TOML config

**Spec:** `docs/superpowers/specs/2026-11-14-botops-agent-design.md`

---

## Global Constraints

- Python 3.11+, async/await, type hints required
- Reuse existing `groq_client.chat_completion()`, `openrouter_client.chat_completion()`, `observability.circuit_breaker`, `observability.metrics`, `FakeLLM` from `src/crews/father/config.py`
- Config-driven via `config/botops.toml` (loaded at startup)
- All metrics via existing `observability.metrics` (Prometheus)
- Cost logging via existing `AiCostLog` table
- Circuit breakers per provider via existing `get_circuit()`
- Config loading via existing `load_config()` pattern
- NO CrewAI - use existing `FakeLLM` wrapper pattern

---

## Review Focus

1. **API key exhaustion during burst** - Router should rotate keys and escalate tier gracefully
2. **Health check false positives** - Model marked unhealthy due to transient network error
3. **Rate limit header parsing failures** - Malformed headers shouldn't crash router
4. **Cost tracking accuracy** - Token counts must match provider responses exactly
5. **Tier escalation loops** - Rapid tier bouncing when limits fluctuate near boundary

---

## File Structure

```
src/father/botops/
├── __init__.py              # Package exports
├── config.py                # Config loader for botops.toml
├── model_router.py          # Core ModelRouter class
├── health_check.py          # Health check loop (5 min interval)
├── cost_dashboard.py        # Cost reporting utilities
└── cli.py                   # CLI entry point for standalone testing

config/
└── botops.toml              # Main configuration

tests/unit/
├── test_botops_model_router.py
├── test_botops_config.py
├── test_botops_health_check.py
└── test_botops_integration.py
```

---

## Task 1: Create botops.toml Config File

**Files:**
- Create: `config/botops.toml`

**Interfaces:**
- Produces: Config structure loaded by `src/father/botops/config.py`

- [ ] **Step 1: Write the config file**

```toml
# config/botops.toml
[model_router]
model_chain = [
    "groq-llama-3.1-8b",
    "openrouter-gemma-2-9b",
    "together-qwen-2.5-7b",
    "ollama-phi35-mini",
    "openrouter-gpt4o-mini",
    "openrouter-claude-3.5-haiku",
]

enable_local_fallback = false
prefer_speed = true
require_tools_for_agent = true
require_json_for_structured = true

health_check_interval_seconds = 300
health_check_timeout_seconds = 5

free_fast_daily_limit = 16400
cheap_paid_daily_limit = 5000
premium_manual_only = true

parse_rate_limit_headers = true
rate_limit_buffer_pct = 10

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
enabled = false
models = [
    { name = "phi3.5:mini", daily_limit = 999999, rpm = 60, priority = 1, free = true },
    { name = "llama3.2:3b", daily_limit = 999999, rpm = 60, priority = 2, free = true },
]
```

- [ ] **Step 2: Verify file exists and is valid TOML**

Run: `python -c "import toml; toml.load('config/botops.toml'); print('OK')"`

---

## Task 2: Create Config Loader

**Files:**
- Create: `src/father/botops/config.py`

**Interfaces:**
- Consumes: `config/botops.toml`
- Produces: `load_botops_config() -> dict` with typed config sections

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_botops_config.py
import pytest
from src.father.botops.config import load_botops_config, BotOpsConfig

def test_load_botops_config():
    config = load_botops_config()
    assert isinstance(config, dict)
    assert "model_router" in config
    assert config["model_router"]["enable_local_fallback"] is False
    assert len(config["model_router"]["model_chain"]) == 6
    assert config["model_router"]["groq"]["models"][0]["name"] == "llama-3.1-8b-instant"
```

Run: `pytest tests/unit/test_botops_config.py::test_load_botops_config -v`
Expected: FAIL (module not found)

- [ ] **Step 2: Implement config loader**

```python
# src/father/botops/config.py
from __future__ import annotations
from pathlib import Path
from typing import Any
import toml

def load_botops_config(config_dir: Path | None = None) -> dict[str, Any]:
    """Load botops.toml configuration."""
    if config_dir is None:
        config_dir = Path.cwd() / "config"
    
    config_path = config_dir / "botops.toml"
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    
    return toml.load(config_path)

def get_model_router_config(config: dict) -> dict:
    """Extract model_router section with defaults."""
    return config.get("model_router", {})

def get_provider_config(config: dict, provider: str) -> dict:
    """Get provider-specific config."""
    return config.get("model_router", {}).get(provider, {})
```

Run: `pytest tests/unit/test_botops_config.py::test_load_botops_config -v`
Expected: PASS

---

## Task 3: Create ModelEndpoint Dataclass

**Files:**
- Create: `src/father/botops/model_router.py` (partial)

**Interfaces:**
- Produces: `ModelEndpoint`, `ModelTier` enum used by ModelRouter

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_botops_model_router.py
import pytest
from src.father.botops.model_router import ModelEndpoint, ModelTier, UsageTracker

def test_model_endpoint_creation():
    from src.father.botops.model_router import ModelEndpoint, ModelTier
    endpoint = ModelEndpoint(
        name="test-model",
        tier=ModelTier.FREE_FAST,
        provider="groq",
        model_id="llama-3.1-8b-instant",
        api_base="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        daily_limit=14400,
        rpm_limit=30,
        free=True
    )
    assert endpoint.name == "test-model"
    assert endpoint.tier == ModelTier.FREE_FAST
    assert endpoint.free is True

def test_usage_tracker():
    tracker = UsageTracker()
    tracker.record_request("model1", "key1", tokens_in=100, tokens_out=50)
    usage = tracker.get_usage("model1", "key1")
    assert usage["count"] == 1
    assert usage["tokens_in"] == 100
    assert usage["tokens_out"] == 50
```

Run: `pytest tests/unit/test_botops_model_router.py::test_model_endpoint_creation -v`
Expected: FAIL

- [ ] **Step 2: Implement dataclasses**

```python
# src/father/botops/model_router.py (partial)
from __future__ import annotations
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any
from datetime import date

class ModelTier(IntEnum):
    FREE_FAST = 1
    FREE_LOCAL = 2
    CHEAP_PAID = 3
    PREMIUM = 4

@dataclass
class ModelEndpoint:
    name: str
    tier: ModelTier
    provider: str
    model_id: str
    api_base: str
    api_key_env: str
    daily_limit: int
    rpm_limit: int
    cost_per_1k_input: float = 0.0
    cost_per_1k_output: float = 0.0
    max_tokens: int = 4096
    supports_tools: bool = True
    supports_json_mode: bool = True
    priority: int = 1
    enabled: bool = True
    free: bool = False
    _healthy: bool = True
    _last_health_check: float = 0
    _rate_limit_remaining: int = 0
    _rate_limit_reset: float = 0

@dataclass
class UsageTracker:
    counts: dict = field(default_factory=dict)
    tokens_in: dict = field(default_factory=dict)
    tokens_out: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    last_reset: dict = field(default_factory=dict)
    
    def _day_key(self) -> str:
        return date.today().isoformat()
    
    def _composite_key(self, model_name: str, api_key: str) -> tuple:
        return (model_name, api_key, self._day_key())
    
    def get_usage(self, model_name: str, api_key: str) -> dict:
        key = self._composite_key(model_name, api_key)
        return {
            "count": self.counts.get(key, 0),
            "tokens_in": self.tokens_in.get(key, 0),
            "tokens_out": self.tokens_out.get(key, 0),
            "errors": self.errors.get(key, 0),
        }
    
    def has_capacity(self, model_name: str, api_key: str, daily_limit: int) -> bool:
        usage = self.get_usage(model_name, api_key)
        return usage["count"] < daily_limit
    
    def record_request(self, model_name: str, api_key: str, 
                       tokens_in: int = 0, tokens_out: int = 0, error: bool = False):
        key = self._composite_key(model_name, api_key)
        self.counts[key] = self.counts.get(key, 0) + 1
        self.tokens_in[key] = self.tokens_in.get(key, 0) + tokens_in
        self.tokens_out[key] = self.tokens_out.get(key, 0) + tokens_out
        if error:
            self.errors[key] = self.errors.get(key, 0) + 1
    
    def reset_day_if_needed(self):
        today = self._day_key()
        keys_to_remove = [k for k in self.counts.keys() if k[2] != today]
        for k in keys_to_remove:
            self.counts.pop(k, None)
            self.tokens_in.pop(k, None)
            self.tokens_out.pop(k, None)
            self.errors.pop(k, None)
```

Run: `pytest tests/unit/test_botops_model_router.py::test_model_endpoint_creation -v`
Expected: PASS

---

## Task 4: Implement ModelRouter Core

**Files:**
- Modify: `src/father/botops/model_router.py` (add ModelRouter class)

**Interfaces:**
- Consumes: `ModelEndpoint`, `UsageTracker`, config dict
- Produces: `ModelRouter` class with `get_available_model()`, `chat_completion()`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_botops_model_router.py
import pytest
from src.father.botops.model_router import ModelRouter, ModelEndpoint, ModelTier

@pytest.fixture
def model_chain():
    return [
        ModelEndpoint(
            name="test-groq",
            tier=ModelTier.FREE_FAST,
            provider="groq",
            model_id="llama-3.1-8b-instant",
            api_base="https://api.groq.com/openai/v1",
            api_key_env="GROQ_API_KEY",
            daily_limit=14400,
            rpm_limit=30,
            free=True,
            priority=1
        ),
        ModelEndpoint(
            name="test-openrouter",
            tier=ModelTier.FREE_FAST,
            provider="openrouter",
            model_id="google/gemma-2-9b-it:free",
            api_base="https://openrouter.ai/api/v1",
            api_key_env="OPENROUTER_API_KEY",
            daily_limit=1000,
            rpm_limit=20,
            free=True,
            priority=2
        ),
    ]

def test_model_router_selects_first_available(model_chain):
    router = ModelRouter(model_chain=model_chain, db_cfg=None)
    model = router.get_available_model()
    assert model.name == "test-groq"
    assert model.tier == ModelTier.FREE_FAST
```

Run: `pytest tests/unit/test_botops_model_router.py::test_model_router_selects_first_available -v`
Expected: FAIL

- [ ] **Step 2: Implement ModelRouter class (core logic)**

```python
# src/father/botops/model_router.py (add to file)
import os
import time
import logging
from typing import Optional, List
from src.father.observability.circuit_breaker import get_circuit
from src.father.observability import metrics

logger = logging.getLogger(__name__)

class NoModelAvailableError(Exception):
    pass

class ModelRouter:
    def __init__(self, 
                 model_chain: List[ModelEndpoint] = None,
                 db_cfg: Any = None,
                 config: dict = None):
        self.model_chain = model_chain or []
        self.usage = UsageTracker()
        self.current_tier = ModelTier.FREE_FAST
        self.manual_override: Optional[ModelEndpoint] = None
        self.manual_override_until: Optional[float] = None
        self.db_cfg = db_cfg
        self.config = config or {}
        self._health_check_interval = self.config.get("health_check_interval_seconds", 300)
        
        self.circuits = {
            "groq": get_circuit("groq"),
            "openrouter": get_circuit("openrouter"),
            "together": get_circuit("together"),
            "ollama": get_circuit("ollama"),
        }
        self.metrics = metrics
    
    def get_available_model(self, 
                           required_tier: ModelTier = None,
                           min_tokens: int = 0,
                           need_tools: bool = False,
                           need_json: bool = False,
                           prefer_speed: bool = True,
                           free_only: bool = False) -> ModelEndpoint:
        self.usage.reset_day_if_needed()
        
        if self.manual_override and self._is_override_valid():
            if self.usage.has_capacity(self.manual_override.name, 
                                       self._get_api_key(self.manual_override),
                                       self.manual_override.daily_limit):
                return self.manual_override
        
        min_tier = required_tier or self.current_tier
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
            
            circuit = self.circuits.get(model.provider)
            if circuit and circuit.is_open():
                continue
            
            if not model._healthy:
                continue
            
            if model._rate_limit_remaining is not None and model._rate_limit_remaining <= 0:
                if time.time() < model._rate_limit_reset:
                    continue
            
            api_keys = self._get_api_keys(model)
            if not any(self.usage.has_capacity(model.name, k, model.daily_limit) for k in api_keys):
                continue
            
            candidates.append(model)
        
        if not candidates:
            if free_only:
                return self.get_available_model(
                    required_tier=required_tier, min_tokens=min_tokens,
                    need_tools=need_tools, need_json=need_json,
                    prefer_speed=prefer_speed, free_only=False
                )
            raise NoModelAvailableError(
                f"No model available for tier >= {min_tier.name}"
            )
        
        candidates.sort(key=lambda m: (
            m.tier.value, m.priority,
            0 if prefer_speed and m.provider == "groq" else 1
        ))
        
        selected = candidates[0]
        if selected.tier > self.current_tier:
            self.current_tier = selected.tier
            self._emit_tier_escalation(selected)
        
        return selected
    
    def _get_api_keys(self, model: ModelEndpoint) -> List[str]:
        env_val = os.environ.get(model.api_key_env, "")
        if not env_val:
            return ["default"]
        return [k.strip() for k in env_val.split(",") if k.strip()]
    
    def _get_api_key(self, model: ModelEndpoint) -> str:
        for key in self._get_api_keys(model):
            if self.usage.has_capacity(model.name, key, model.daily_limit):
                return key
        return self._get_api_keys(model)[0]
    
    def _is_override_valid(self) -> bool:
        if self.manual_override_until is None:
            return True
        return time.time() < self.manual_override_until
    
    def _emit_tier_escalation(self, model: ModelEndpoint):
        logger.warning("TIER ESCALATION: %s -> %s (model: %s)",
            ModelTier(self.current_tier - 1).name if self.current_tier > 1 else "START",
            model.tier.name, model.name)
        if self.metrics.metric_enabled():
            self.metrics.llm_tier_escalation.labels(
                from_tier=ModelTier(self.current_tier - 1).name if self.current_tier > 1 else "START",
                to_tier=model.tier.name, model=model.name
            ).inc()
```

Run: `pytest tests/unit/test_botops_model_router.py::test_model_router_selects_first_available -v`
Expected: PASS

---

## Task 5: Implement Provider-Specific Chat Completion

**Files:**
- Modify: `src/father/botops/model_router.py` (add `chat_completion`, `_call_groq`, `_call_openrouter`, etc.)

**Interfaces:**
- Produces: `chat_completion()` method returning `(content: str, usage: dict)`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_botops_model_router.py
import pytest
from unittest.mock import AsyncMock, patch

@pytest.mark.asyncio
async def test_chat_completion_groq(model_chain):
    router = ModelRouter(model_chain=model_chain, db_cfg=None)
    
    with patch("src.father.botops.model_router.AsyncGroq") as mock_groq:
        mock_client = AsyncMock()
        mock_groq.return_value = mock_client
        mock_response = AsyncMock()
        mock_response.choices = [AsyncMock(message=AsyncMock(content="test response"))]
        mock_response.usage = AsyncMock(prompt_tokens=10, completion_tokens=5)
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        
        content, usage = await router.chat_completion(
            system_prompt="test", user_message="hello", model=model_chain[0]
        )
        
        assert content == "test response"
        assert usage["tokens_in"] == 10
        assert usage["tokens_out"] == 5
```

Run: `pytest tests/unit/test_botops_model_router.py::test_chat_completion_groq -v`
Expected: FAIL

- [ ] **Step 2: Implement chat_completion and provider methods**

```python
# src/father/botops/model_router.py (add to class)
import asyncio
from src.father.observability.timeout import DeadlineContext
from src.father.observability.retry import with_retry

async def chat_completion(self,
                         system_prompt: str,
                         user_message: str,
                         model: ModelEndpoint = None,
                         temperature: float = 0.1,
                         agent_role: str = "botops",
                         deadline_seconds: float = 30.0,
                         **kwargs) -> tuple[str, dict]:
    if model is None:
        model = self.get_available_model()
    
    api_key = self._get_api_key(model)
    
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
        
        tokens_in = getattr(usage, "prompt_tokens", 0) if usage else 0
        tokens_out = getattr(usage, "completion_tokens", 0) if usage else 0
        self.usage.record_request(model, api_key, tokens_in, tokens_out)
        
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
    import aiohttp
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
                self._parse_rate_limit_headers(model, dict(resp.headers))
                
                if resp.status == 429:
                    raise Exception("OpenRouter rate limited")
                if resp.status >= 400:
                    text = await resp.text()
                    raise Exception(f"OpenRouter {resp.status}: {text}")
                
                data = await resp.json()
                
                if "choices" not in data or not data["choices"]:
                    raise Exception(f"Unexpected response: {data}")
                
                content = data["choices"][0]["message"]["content"]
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

async def _call_together(self, model, api_key, system_prompt, user_message,
                        temperature, agent_role, deadline_seconds):
    """Together AI - same pattern as OpenRouter"""
    import aiohttp
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model.model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": temperature,
    }
    circuit = self.circuits.get("together")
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
                if resp.status == 429:
                    raise Exception("Together rate limited")
                if resp.status >= 400:
                    text = await resp.text()
                    raise Exception(f"Together {resp.status}: {text}")
                
                data = await resp.json()
                content = data["choices"][0]["message"]["content"]
                usage = data.get("usage", {})
                tokens_in = usage.get("prompt_tokens", 0)
                tokens_out = usage.get("completion_tokens", 0)
                
                self.usage.record_request(model, api_key, tokens_in, tokens_out)
                
                if self.metrics.metric_enabled():
                    duration = time.perf_counter() - start
                    self.metrics._llm_requests.labels(
                        agent_role=agent_role, model=model.name, status="success", provider="together"
                    ).inc()
                    self.metrics._llm_duration.labels(
                        agent_role=agent_role, model=model.name, provider="together"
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
                agent_role=agent_role, model=model.name, status="error", provider="together"
            ).inc()
        raise

async def _call_ollama(self, model, system_prompt, user_message,
                      temperature, agent_role, deadline_seconds):
    import aiohttp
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
                    raise Exception(f"Ollama {resp.status}: {text}")
                
                data = await resp.json()
                content = data["message"]["content"]
                
                tokens_in = len(system_prompt + user_message) // 4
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

def _parse_rate_limit_headers(self, model: ModelEndpoint, response_headers: dict):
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
            reset_val = int(reset)
            if reset_val > 1e10:
                model._rate_limit_reset = reset_val / 1000
            elif reset_val > 1e9:
                model._rate_limit_reset = reset_val
            else:
                model._rate_limit_reset = time.time() + reset_val
        except ValueError:
            pass
    if limit is not None:
        try:
            model.rpm_limit = int(limit)
        except ValueError:
            pass
```

Run: `pytest tests/unit/test_botops_model_router.py::test_chat_completion_groq -v`
Expected: PASS

---

## Task 6: Implement Cost Logging

**Files:**
- Modify: `src/father/botops/model_router.py` (add `_log_cost`)

**Interfaces:**
- Consumes: `db_cfg`, `AiCostLog` model

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_botops_model_router.py
@pytest.mark.asyncio
async def test_log_cost(model_chain):
    from src.database import get_sessionmaker
    from src.models.father import AiCostLog
    
    router = ModelRouter(model_chain=model_chain, db_cfg=test_db_cfg)
    model = model_chain[0]
    
    await router._log_cost(model, 100, 50, 1.5, True, "botops")
    
    sm = get_sessionmaker(test_db_cfg)
    async with sm() as session:
        log = (await session.execute(
            select(AiCostLog).where(AiCostLog.model == "test-groq")
        )).scalar_one_or_none()
        assert log is not None
        assert log.input_tokens == 100
        assert log.output_tokens == 50
        assert log.success is True
```

Run: `pytest tests/unit/test_botops_model_router.py::test_log_cost -v`
Expected: FAIL

- [ ] **Step 2: Implement _log_cost**

```python
# src/father/botops/model_router.py (add to class)
async def _log_cost(self, model: ModelEndpoint, tokens_in: int, tokens_out: int,
                   duration: float, success: bool, agent_role: str, error_msg: str = None):
    if not self.db_cfg:
        return
    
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
```

Run: `pytest tests/unit/test_botops_model_router.py::test_log_cost -v`
Expected: PASS

---

## Task 7: Implement Health Check Loop

**Files:**
- Create: `src/father/botops/health_check.py`

**Interfaces:**
- Produces: `HealthChecker` class with `start()`, `stop()`, `_check_all_models()`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_botops_health_check.py
import pytest
from src.father.botops.health_check import HealthChecker
from src.father.botops.model_router import ModelRouter, ModelEndpoint, ModelTier

@pytest.fixture
def model_chain():
    return [
        ModelEndpoint(
            name="test-groq",
            tier=ModelTier.FREE_FAST,
            provider="groq",
            model_id="llama-3.1-8b-instant",
            api_base="https://api.groq.com/openai/v1",
            api_key_env="GROQ_API_KEY",
            daily_limit=14400,
            rpm_limit=30,
            free=True,
            priority=1
        ),
    ]

@pytest.mark.asyncio
async def test_health_checker(model_chain):
    router = ModelRouter(model_chain=model_chain, db_cfg=None)
    checker = HealthChecker(router, interval_seconds=1)
    
    await checker._check_all_models()
    
    assert model_chain[0]._healthy is True
    assert model_chain[0]._last_health_check > 0
```

Run: `pytest tests/unit/test_botops_health_check.py::test_health_checker -v`
Expected: FAIL

- [ ] **Step 2: Implement HealthChecker**

```python
# src/father/botops/health_check.py
from __future__ import annotations
import asyncio
import logging
from typing import Optional

logger = logging.getLogger(__name__)

class HealthChecker:
    def __init__(self, router, interval_seconds: int = 300):
        self.router = router
        self.interval_seconds = interval_seconds
        self._task: Optional[asyncio.Task] = None
        self._running = False
    
    async def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("Health checker started (interval: %ss)", self.interval_seconds)
    
    async def stop(self):
        if not self._running:
            return
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Health checker stopped")
    
    async def _run_loop(self):
        while self._running:
            try:
                await self._check_all_models()
            except Exception:
                logger.exception("Health check loop error")
            await asyncio.sleep(self.interval_seconds)
    
    async def _check_all_models(self):
        for model in self.router.model_chain:
            if not model.enabled:
                continue
            try:
                healthy = await self._check_model_health(model)
                model._healthy = healthy
                model._last_health_check = time.time()
                if not healthy:
                    logger.warning("Model %s health check FAILED", model.name)
            except Exception:
                logger.exception("Health check failed for %s", model.name)
                model._healthy = False
    
    async def _check_model_health(self, model) -> bool:
        try:
            content, _ = await self.router.chat_completion(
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
```

Run: `pytest tests/unit/test_botops_health_check.py::test_health_checker -v`
Expected: PASS

---

## Task 8: Integrate into Father Bot Startup

**Files:**
- Modify: `src/bot/father.py` (add BotOps initialization)

**Interfaces:**
- Consumes: `ModelRouter`, `HealthChecker`, `botops_config`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_botops_integration.py
import pytest

def test_botops_initialized_on_startup():
    # This is an integration test - verify components are created
    from src.bot.father import create_app
    app = create_app()
    assert "botops_model_router" in app
    assert "botops_health_checker" in app
    assert "botops_config" in app
```

Run: `pytest tests/unit/test_botops_integration.py -v`
Expected: FAIL

- [ ] **Step 2: Modify father.py startup**

```python
# src/bot/father.py (add to imports)
from src.father.botops.config import load_botops_config
from src.father.botops.model_router import ModelRouter
from src.father.botops.health_check import HealthChecker

# src/bot/father.py (add to create_app() or main())
async def setup_botops(app: web.Application):
    """Initialize BotOps components on Father bot startup."""
    from src.config import load_config
    import toml
    from pathlib import Path
    
    # Load config
    config_path = Path("config/botops.toml")
    if config_path.exists():
        botops_config = toml.load(config_path)
    else:
        botops_config = {}
    
    db_cfg = app["db_cfg"]
    
    # 1. Model Router
    model_router = ModelRouter(db_cfg=db_cfg, config=botops_config.get("model_router", {}))
    app["botops_model_router"] = model_router
    
    # 2. Health Checker
    health_checker = HealthChecker(model_router, interval_seconds=300)
    app["botops_health_checker"] = health_checker
    
    # 3. Config
    app["botops_config"] = botops_config
    
    # Start health checker
    await health_checker.start()
    
    logger.info("BotOps Agent initialized")

async def cleanup_botops(app: web.Application):
    """Cleanup on shutdown."""
    health_checker = app.get("botops_health_checker")
    if health_checker:
        await health_checker.stop()
    logger.info("BotOps Agent shutdown complete")

# In create_app():
app.on_startup.append(setup_botops)
app.on_cleanup.append(cleanup_botops)
```

Run: `pytest tests/unit/test_botops_integration.py -v`
Expected: PASS

---

## Task 9: Add Prometheus Metrics

**Files:**
- Modify: `src/father/observability/metrics.py` (add BotOps metrics)

**Interfaces:**
- Produces: New metric labels for BotOps

- [ ] **Step 1: Add metrics**

```python
# src/father/observability/metrics.py (add to existing metrics)

# Tier escalation
llm_tier_escalation = Counter(
    "llm_tier_escalation_total", "LLM tier escalations",
    ["from_tier", "to_tier", "model"]
)

# Health checks
llm_health_check = Counter(
    "llm_health_check_total", "LLM health check results",
    ["model", "provider", "status"]
)

# Rate limit events
llm_rate_limit_hit = Counter(
    "llm_rate_limit_hit_total", "Rate limit hits",
    ["model", "provider"]
)

# Cost tracking (reuse existing)
# llm_daily_cost already exists
```

- [ ] **Step 2: Verify metrics work**

Run: `pytest tests/unit/test_botops_model_router.py -k "metrics" -v`
Expected: PASS

---

## Task 10: Unit Test Coverage

**Files:**
- Verify: All tests pass

- [ ] **Step 1: Run all tests**

Run: `pytest tests/unit/test_botops_*.py -v --tb=short`
Expected: All PASS

- [ ] **Step 2: Check coverage**

Run: `pytest tests/unit/test_botops_*.py --cov=src/father/botops --cov-report=term-missing`
Expected: >80% coverage

---

## Task 11: Implement CLI Entry Point

**Files:**
- Create: `src/father/botops/cli.py`

**Interfaces:**
- Produces: `main()` function for `python -m src.father.botops.model_router`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_botops_cli.py
import pytest
from src.father.botops.cli import main

def test_cli_exists():
    # Just verify module can be imported
    from src.father.botops import cli
    assert hasattr(cli, 'main')
```

Run: `pytest tests/unit/test_botops_cli.py -v`
Expected: FAIL

- [ ] **Step 2: Implement CLI**

```python
# src/father/botops/cli.py
from __future__ import annotations
import asyncio
import sys
from pathlib import Path
import toml

from src.father.botops.config import load_botops_config
from src.father.botops.model_router import ModelRouter, ModelEndpoint, ModelTier

async def demo():
    """Demo ModelRouter functionality."""
    # Load config
    config = load_botops_config()
    model_router_config = config.get("model_router", {})
    
    # Build model chain from config
    model_chain = []
    for model_name in model_router_config.get("model_chain", []):
        # Build ModelEndpoint from config sections
        pass
    
    router = ModelRouter(model_chain=model_chain, db_cfg=None, config=model_router_config)
    
    # Test basic routing
    model = router.get_available_model()
    print(f"Selected model: {model.name} ({model.provider})")
    
    # Test chat completion
    content, usage = await router.chat_completion(
        system_prompt="Test", user_message="Hello", 
        agent_role="cli_demo"
    )
    print(f"Response: {content[:50]}...")
    print(f"Usage: {usage}")

def main():
    """Entry point for python -m src.father.botops.model_router"""
    try:
        asyncio.run(demo())
    except KeyboardInterrupt:
        print("\nInterrupted")
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
```

Run: `python -m src.father.botops.model_router`
Expected: Works standalone

---

## Task 12: Add Missing ModelRouter Methods

**Files:**
- Modify: `src/father/botops/model_router.py`

**Interfaces:**
- Produces: `get_cost_report()`, `force_tier()`, `clear_override()`

- [ ] **Step 1: Add missing methods**

```python
# Add to ModelRouter class in model_router.py

def get_cost_report(self) -> dict:
    """Generate cost report for dashboard."""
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

def force_tier(self, tier: ModelTier, duration_seconds: float = None):
    """Manual override for complex tasks."""
    self.current_tier = tier
    if duration_seconds:
        self.manual_override_until = time.time() + duration_seconds
    else:
        self.manual_override_until = None

def clear_override(self):
    """Return to automatic mode."""
    self.manual_override = None
    self.manual_override_until = None
    self.current_tier = ModelTier.FREE_FAST
```

- [ ] **Step 2: Add tests for new methods**

---

## Task 13: Use Rate Limit Buffer Config

**Files:**
- Modify: `src/father/botops/model_router.py` (in `get_available_model`)

**Interfaces:**
- Consumes: `rate_limit_buffer_pct` from config

- [ ] **Step 1: Apply buffer in rate limit check**

```python
# In get_available_model(), modify rate limit check:
buffer_pct = self.config.get("rate_limit_buffer_pct", 10) / 100
effective_remaining = model._rate_limit_remaining
if effective_remaining is not None:
    threshold = max(1, int(model.rpm_limit * buffer_pct / 60))  # per-second buffer
    if effective_remaining <= threshold:
        if time.time() < model._rate_limit_reset:
            continue  # Skip this model
```

---

## Task 14: Add Config Validation

**Files:**
- Modify: `src/father/botops/config.py`

**Interfaces:**
- Produces: Validation on startup

- [ ] **Step 1: Add validation function**

```python
# src/father/botops/config.py (add)

def validate_botops_config(config: dict) -> list[str]:
    """Validate config and return list of errors."""
    errors = []
    
    model_router = config.get("model_router", {})
    
    # Check required env vars for enabled providers
    for provider in ["groq", "openrouter", "together"]:
        provider_config = model_router.get(provider, {})
        api_key_env = provider_config.get("api_key_env")
        if api_key_env and not os.environ.get(api_key_env):
            errors.append(f"Missing required env var: {api_key_env}")
    
    # Check Ollama if enabled
    if model_router.get("enable_local_fallback"):
        ollama_config = model_router.get("ollama", {})
        if not ollama_config.get("enabled"):
            errors.append("Ollama enabled but not configured")
    
    return errors
```

- [ ] **Step 2: Call validation on startup**

---

## Task 15: Add Together AI Test

**Files:**
- Modify: `tests/unit/test_botops_model_router.py`

**Interfaces:**
- Tests `_call_together` method

- [ ] **Step 1: Add test**

```python
# tests/unit/test_botops_model_router.py

@pytest.mark.asyncio
async def test_chat_completion_together(model_chain):
    router = ModelRouter(model_chain=model_chain, db_cfg=None)
    
    with patch("src.father.botops.model_router.aiohttp.ClientSession") as mock_session:
        mock_resp = AsyncMock()
        mock_resp.status = 200
        mock_resp.json = AsyncMock(return_value={
            "choices": [{"message": {"content": "together response"}}],
            "usage": {"prompt_tokens": 8, "completion_tokens": 4}
        })
        mock_session.return_value.__aenter__.return_value.post.return_value.__aenter__.return_value = mock_resp
        
        content, usage = await router.chat_completion(
            system_prompt="test", user_message="hello", 
            model=model_chain[2]  # together model
        )
        
        assert content == "together response"
        assert usage["tokens_in"] == 8
        assert usage["tokens_out"] == 4
```

---

## Task 16: Add Ollama Health Check

**Files:**
- Modify: `src/father/botops/health_check.py`

**Interfaces:**
- Checks local Ollama server

- [ ] **Step 1: Add Ollama check**

```python
# In _check_model_health(), add Ollama-specific handling:
if model.provider == "ollama":
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2)) as session:
            async with session.get(f"{model.api_base}/api/tags") as resp:
                return resp.status == 200
    except Exception:
        return False
```

---

## Task 17: Verify Database Tables Exist

**Files:**
- Create: `src/father/botops/db_check.py`

**Interfaces:**
- Verifies required tables on startup

- [ ] **Step 1: Add check**

```python
# src/father/botops/db_check.py
from __future__ import annotations
from src.database import get_sessionmaker
from sqlalchemy import text

async def verify_botops_tables(db_cfg) -> list[str]:
    """Verify required tables exist. Returns list of errors."""
    errors = []
    sm = get_sessionmaker(db_cfg)
    
    required_tables = [
        ("godfather", "ai_cost_log"),
        ("godfather", "father_registry"),
    ]
    
    async with sm() as session:
        for schema, table in required_tables:
            result = await session.execute(text(f"""
                SELECT 1 FROM information_schema.tables 
                WHERE table_schema = '{schema}' AND table_name = '{table}'
            """))
            if not result.scalar():
                errors.append(f"Missing table: {schema}.{table}")
    
    return errors
```

- [ ] **Step 2: Call on startup in father.py**

---

## Task 11: Commit Phase 1

**Files:**
- All created/modified files

- [ ] **Step 1: Stage and commit**

```bash
git add config/botops.toml
git add src/father/botops/
git add tests/unit/test_botops_*.py
git commit -m "feat(botops): Phase 1 - Model Router with 4-tier fallback, health checks, cost tracking

- ModelRouter with tier-based routing (FREE_FAST → FREE_LOCAL → CHEAP_PAID → PREMIUM)
- Multi-key rotation via comma-separated env vars
- Health checks every 5 min with lightweight ping
- Rate limit header parsing (x-ratelimit-*)
- Cost logging to AiCostLog
- Prometheus metrics for tier escalation, health, rate limits
- Config-driven via config/botops.toml
- Integrated into Father bot startup/shutdown
- CLI entry point for standalone testing
- Manual tier override for debugging
- Config validation on startup
- Rate limit buffer handling"
```

---

## Summary

**Phase 1 Deliverables:**
1. `config/botops.toml` - Full configuration
2. `src/father/botops/config.py` - Config loader + validation
3. `src/father/botops/model_router.py` - Core router with 4 tiers + CLI methods
4. `src/father/botops/health_check.py` - Background health checks (incl Ollama)
5. `src/father/botops/cli.py` - CLI entry point
6. `src/father/botops/db_check.py` - DB table verification
7. `src/father/botops/__init__.py` - Package exports
8. Unit tests for all components (incl Together AI, Ollama)
9. Father bot integration (startup/shutdown + validation)
10. Prometheus metrics

**Ready for Phase 2:** Guidance Engine, Anomaly Detector, Human Queue

**Phase 1 Deliverables:**
1. `config/botops.toml` - Full configuration
2. `src/father/botops/config.py` - Config loader
3. `src/father/botops/model_router.py` - Core router with 4 tiers
4. `src/father/botops/health_check.py` - Background health checks
5. `src/father/botops/__init__.py` - Package exports
6. Unit tests for all components
7. Father bot integration (startup/shutdown)
8. Prometheus metrics

**Ready for Phase 2:** Guidance Engine, Anomaly Detector, Human Queue