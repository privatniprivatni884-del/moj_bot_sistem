# Father → Godfather Data Forward — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development or executing-plans.

**Goal:** Forward aggregated system reports and feature requests from Father Bot to Godfather Bot, with API-first and DB-fallback.

**Architecture:** New HTTP client (`godfather_client.py`) tried first; on failure, direct DB insert into godfather schema (`godfather_forwarder.py`). Background task runs hourly. New routes for manual trigger.

**Tech Stack:** Python, aiohttp, SQLAlchemy, asyncpg, pytest

## Global Constraints

- TDD: Write failing test first, then implement, then refactor
- Max 200 lines per new file
- snake_case naming
- AAA pattern in all tests
- API timeout: 3 seconds
- DB fallback: same PostgreSQL, `godfather` schema

---

### Task 1: Database helper — `get_godfather_sessionmaker()`

**Files:**
- Modify: `src/database.py`
- Test: `tests/unit/test_database.py`

**Interfaces:**
- Produces: `get_godfather_sessionmaker(cfg: DatabaseConfig) -> async_sessionmaker`

- [ ] **Step 1: Write failing test**

Add to `tests/unit/test_database.py`:
```python
from src.database import get_godfather_sessionmaker


class TestGodfatherSessionmaker:
    def test_returns_sessionmaker(self):
        cfg = MagicMock()
        cfg.url = "sqlite+aiosqlite://"
        sm = get_godfather_sessionmaker(cfg)
        assert sm is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_database.py::TestGodfatherSessionmaker -v`
Expected: FAIL — `ImportError` or `NameError`

- [ ] **Step 3: Implement `get_godfather_sessionmaker()`**

In `src/database.py`, add:
```python
_godfather_sessionmakers: dict[str, async_sessionmaker[AsyncSession]] = {}


def get_godfather_sessionmaker(
    cfg: DatabaseConfig,
) -> async_sessionmaker[AsyncSession]:
    url = cfg.url
    if url not in _godfather_sessionmakers:
        from src.models.godfather import GODFATHER_SCHEMA

        engine = get_engine(cfg)
        _godfather_sessionmakers[url] = async_sessionmaker(
            engine, class_=AsyncSession
        )
    return _godfather_sessionmakers[url]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_database.py::TestGodfatherSessionmaker -v`
Expected: PASS

---

### Task 2: HTTP client for Godfather API

**Files:**
- Create: `src/services/godfather_client.py`
- Create: `tests/unit/test_godfather_client.py`

**Interfaces:**
- Produces: `async def post_system_report(base_url, api_key, data: dict) -> bool`, `async def post_feature_request(base_url, api_key, data: dict) -> bool`
- Consumes: `aiohttp.ClientSession`

- [ ] **Step 1: Write failing tests**

`tests/unit/test_godfather_client.py`:
```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientTimeout, web

from src.services.godfather_client import post_feature_request, post_system_report


class TestGodfatherClient:
    GODFATHER_URL = "http://127.0.0.1:8002"
    API_KEY = "test-key"

    @pytest.mark.unit
    async def test_post_system_report_success(self) -> None:
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_post.return_value.__aenter__.return_value = mock_response

            result = await post_system_report(
                self.GODFATHER_URL,
                self.API_KEY,
                {"father_id": "f1", "total_bots": 5},
            )

        assert result is True
        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args[1]
        assert call_kwargs["headers"]["X-API-Key"] == self.API_KEY
        assert call_kwargs["json"]["father_id"] == "f1"

    @pytest.mark.unit
    async def test_post_system_report_failure_returns_false(self) -> None:
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 500
            mock_post.return_value.__aenter__.return_value = mock_response

            result = await post_system_report(
                self.GODFATHER_URL, self.API_KEY, {"father_id": "f1"}
            )

        assert result is False

    @pytest.mark.unit
    async def test_post_system_report_timeout_returns_false(self) -> None:
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_post.side_effect = TimeoutError()

            result = await post_system_report(
                self.GODFATHER_URL, self.API_KEY, {"father_id": "f1"}
            )

        assert result is False

    @pytest.mark.unit
    async def test_post_feature_request_success(self) -> None:
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_post.return_value.__aenter__.return_value = mock_response

            result = await post_feature_request(
                self.GODFATHER_URL,
                self.API_KEY,
                {"father_id": "f1", "request_type": "online_payment"},
            )

        assert result is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_godfather_client.py -v`
Expected: FAIL — module not found

- [ ] **Step 3: Implement HTTP client**

`src/services/godfather_client.py`:
```python
from __future__ import annotations

import logging

import aiohttp

logger = logging.getLogger(__name__)

SYSTEM_REPORT_TIMEOUT = 3


async def _post_json(
    base_url: str, api_key: str, endpoint: str, data: dict
) -> bool:
    url = f"{base_url.rstrip('/')}{endpoint}"
    headers = {"X-API-Key": api_key, "Content-Type": "application/json"}
    timeout = aiohttp.ClientTimeout(total=SYSTEM_REPORT_TIMEOUT)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=data, headers=headers) as resp:
                if resp.status == 200:
                    logger.info("Forwarded to Godfather %s: %s", endpoint, resp.status)
                    return True
                logger.warning(
                    "Godfather %s returned %s", endpoint, resp.status
                )
                return False
    except (TimeoutError, aiohttp.ClientError) as exc:
        logger.warning("Godfather %s failed: %s", endpoint, exc)
        return False


async def post_system_report(
    base_url: str, api_key: str, data: dict
) -> bool:
    return await _post_json(base_url, api_key, "/api/system-report", data)


async def post_feature_request(
    base_url: str, api_key: str, data: dict
) -> bool:
    return await _post_json(base_url, api_key, "/api/feature-request", data)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_godfather_client.py -v`
Expected: PASS

---

### Task 3: Forwarder logic with DB fallback

**Files:**
- Create: `src/services/godfather_forwarder.py`
- Create: `tests/unit/test_godfather_forwarder.py`

**Interfaces:**
- Produces: `async def forward_system_report(app) -> dict`, `async def forward_pending_feature_requests(app) -> list[dict]`
- Consumes: `get_sessionmaker` (father schema), `get_godfather_sessionmaker` (godfather schema), `post_system_report`, `post_feature_request`

- [ ] **Step 1: Write failing tests**

`tests/unit/test_godfather_forwarder.py`:
```python
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services.godfather_forwarder import (
    _aggregate_system_report,
    forward_pending_feature_requests,
    forward_system_report,
)


class TestAggregateSystemReport:
    @pytest.mark.unit
    async def test_aggregate_counts_bots_and_appointments(self) -> None:
        sm = MagicMock()
        async with sm() as session:
            bot_result = MagicMock()
            bot_result.scalars.return_value.all.return_value = [
                MagicMock(bot_id="b1", is_active=True),
                MagicMock(bot_id="b2", is_active=True),
                MagicMock(bot_id="b3", is_active=False),
            ]
            report_result = MagicMock()
            report_result.scalars.return_value.all.return_value = [
                MagicMock(total_appointments=10, revenue=100.0),
                MagicMock(total_appointments=5, revenue=50.0),
            ]

            def execute_side_effect(*args, **kwargs):
                if "BotRegistry" in str(args[0]):
                    return bot_result
                return report_result

            session.execute = AsyncMock(side_effect=execute_side_effect)

            result = await _aggregate_system_report(sm)

        assert result["total_bots"] == 3
        assert result["active_bots"] == 2
        assert result["total_appointments"] == 15
        assert result["total_revenue"] == 150.0


class TestForwardSystemReport:
    @pytest.mark.unit
    async def test_forward_via_api_success(self) -> None:
        app = MagicMock()
        app["db_cfg"] = MagicMock()
        app["db_cfg"].url = "sqlite://"

        sm = MagicMock()
        with (
            patch(
                "src.services.godfather_forwarder.get_sessionmaker",
                return_value=sm,
            ),
            patch(
                "src.services.godfather_forwarder.get_godfather_sessionmaker",
            ) as mock_gf_sm,
            patch(
                "src.services.godfather_forwarder.post_system_report",
                AsyncMock(return_value=True),
            ) as mock_post,
            patch(
                "src.services.godfather_forwarder._aggregate_system_report",
                AsyncMock(
                    return_value={
                        "father_id": "f1",
                        "total_bots": 3,
                        "active_bots": 2,
                        "total_appointments": 15,
                        "total_revenue": 150.0,
                        "total_clients": 8,
                        "trends": "",
                    }
                ),
            ),
        ):
            result = await forward_system_report(app)

        assert result["method"] == "api"
        assert result["success"] is True
        mock_post.assert_called_once()

    @pytest.mark.unit
    async def test_forward_falls_back_to_db(self) -> None:
        app = MagicMock()
        app["db_cfg"] = MagicMock()

        sm = MagicMock()
        mock_gf_session = AsyncMock()
        mock_gf_sm = MagicMock()
        mock_gf_sm.return_value.__aenter__.return_value = mock_gf_session

        with (
            patch(
                "src.services.godfather_forwarder.get_sessionmaker",
                return_value=sm,
            ),
            patch(
                "src.services.godfather_forwarder.get_godfather_sessionmaker",
                return_value=mock_gf_sm,
            ),
            patch(
                "src.services.godfather_forwarder.post_system_report",
                AsyncMock(return_value=False),
            ) as mock_post,
            patch(
                "src.services.godfather_forwarder._aggregate_system_report",
                AsyncMock(
                    return_value={
                        "father_id": "f1",
                        "total_bots": 3,
                        "active_bots": 2,
                        "total_appointments": 15,
                        "total_revenue": 150.0,
                        "total_clients": 8,
                        "trends": "",
                    }
                ),
            ),
        ):
            result = await forward_system_report(app)

        assert result["method"] == "db"
        assert result["success"] is True
        mock_post.assert_called_once()
        mock_gf_session.execute.assert_called_once()


class TestForwardFeatureRequests:
    @pytest.mark.unit
    async def test_forwards_only_unsent(self) -> None:
        app = MagicMock()
        app["db_cfg"] = MagicMock()
        app["_bot_id"] = "father1"

        sm = MagicMock()
        mock_fr_result = MagicMock()
        mock_fr_result.scalars.return_value.all.return_value = [
            MagicMock(
                id=1,
                child_bot_id="child1",
                request_type="online_payment",
                description="test",
                is_sent_to_godfather=False,
            ),
            MagicMock(
                id=2,
                child_bot_id="child2",
                request_type="group_booking",
                description="test2",
                is_sent_to_godfather=False,
            ),
        ]

        async with sm() as session:
            session.execute = AsyncMock(return_value=mock_fr_result)

        with (
            patch(
                "src.services.godfather_forwarder.get_sessionmaker",
                return_value=sm,
            ),
            patch(
                "src.services.godfather_forwarder.post_feature_request",
                AsyncMock(return_value=True),
            ),
        ):
            results = await forward_pending_feature_requests(app)

        assert len(results) == 2
        assert results[0]["success"] is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_godfather_forwarder.py -v`
Expected: FAIL — module not found

- [ ] **Step 3: Implement forwarder**

`src/services/godfather_forwarder.py`:
```python
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select, text
from aiohttp import web

from src.database import get_godfather_sessionmaker, get_sessionmaker
from src.models.father import BotRegistry, DailyReport, FeatureRequest
from src.models.godfather import SystemReport as GFSystemReport
from src.models.godfather import FeatureRequestLog as GFFeatureRequestLog
from src.services.godfather_client import (
    post_feature_request,
    post_system_report,
)

logger = logging.getLogger(__name__)

_godfather_api_url: str = "http://127.0.0.1:8002"
_godfather_api_key: str = ""


def _load_config(app: web.Application) -> None:
    global _godfather_api_url, _godfather_api_key
    from src.config import load_config

    cfg = load_config(app.get("_bot_id", "config"))
    gf = getattr(cfg, "godfather", None)
    if gf:
        _godfather_api_url = getattr(gf, "api_url", _godfather_api_url)
        _godfather_api_key = getattr(gf, "api_key", _godfather_api_key)


async def _aggregate_system_report(
    sm,
) -> dict:
    async with sm() as session:
        bot_result = await session.execute(
            select(BotRegistry)
        )
        bots = bot_result.scalars().all()
        total_bots = len(bots)
        active_bots = sum(1 for b in bots if b.is_active)

        report_result = await session.execute(
            select(DailyReport).order_by(DailyReport.report_date.desc()).limit(100)
        )
        reports = report_result.scalars().all()
        total_appointments = sum(r.total_appointments for r in reports)
        total_revenue = sum(r.revenue for r in reports)

    return {
        "father_id": "father1",
        "total_bots": total_bots,
        "active_bots": active_bots,
        "total_appointments": total_appointments,
        "total_revenue": total_revenue,
        "total_clients": 0,
        "trends": "",
    }


async def _insert_system_report_db(
    db_cfg, data: dict
) -> bool:
    try:
        gf_sm = get_godfather_sessionmaker(db_cfg)
        async with gf_sm() as session:
            report = GFSystemReport(
                father_id=data["father_id"],
                report_date=datetime.now(timezone.utc),
                total_bots=data["total_bots"],
                active_bots=data["active_bots"],
                total_appointments=data["total_appointments"],
                total_revenue=data["total_revenue"],
                total_clients=data["total_clients"],
                trends=data.get("trends", ""),
            )
            session.add(report)
            await session.commit()
        return True
    except Exception:
        logger.exception("DB fallback for system report failed")
        return False


async def _insert_feature_request_db(
    db_cfg, data: dict
) -> bool:
    try:
        gf_sm = get_godfather_sessionmaker(db_cfg)
        async with gf_sm() as session:
            fr = GFFeatureRequestLog(
                father_bot_id=data["father_id"],
                child_bot_id=data["child_id"],
                request_type=data["request_type"],
                description=data.get("description", ""),
            )
            session.add(fr)
            await session.commit()
        return True
    except Exception:
        logger.exception("DB fallback for feature request failed")
        return False


async def forward_system_report(app: web.Application) -> dict:
    _load_config(app)
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return {"success": False, "error": "no db config"}

    sm = get_sessionmaker(db_cfg)
    data = await _aggregate_system_report(sm)

    if await post_system_report(_godfather_api_url, _godfather_api_key, data):
        return {"method": "api", "success": True}

    if await _insert_system_report_db(db_cfg, data):
        return {"method": "db", "success": True}

    return {"method": "none", "success": False, "error": "api and db both failed"}


async def forward_pending_feature_requests(
    app: web.Application,
) -> list[dict]:
    _load_config(app)
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return []

    sm = get_sessionmaker(db_cfg)
    results: list[dict] = []

    async with sm() as session:
        result = await session.execute(
            select(FeatureRequest).where(FeatureRequest.is_sent_to_godfather.is_(False))
        )
        pending = result.scalars().all()

        for fr in pending:
            data = {
                "father_id": "father1",
                "child_id": fr.child_bot_id,
                "request_type": fr.request_type,
                "description": fr.description,
            }

            sent = await post_feature_request(
                _godfather_api_url, _godfather_api_key, data
            )
            if not sent:
                sent = await _insert_feature_request_db(db_cfg, data)

            if sent:
                fr.is_sent_to_godfather = True
                results.append(
                    {"id": fr.id, "success": True, "method": "api" if sent else "db"}
                )
            else:
                results.append({"id": fr.id, "success": False})

        await session.commit()

    return results
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_godfather_forwarder.py -v`
Expected: PASS

---

### Task 4: Background task + routes in Father

**Files:**
- Modify: `src/bot/father.py` — add forward background task
- Modify: `src/father/routes/__init__.py` — add forwarder routes
- Create: `src/father/routes/forwarder.py` — manual trigger endpoints

- [ ] **Step 1: Write failing test**

`tests/unit/test_father_engine.py` — add:
```python
class TestFatherForwarder:
    async def test_forward_system_report_endpoint_requires_auth(
        self, aiohttp_client, father_app
    ):
        client = await aiohttp_client(father_app)
        resp = await client.post("/api/forward/system-report")
        assert resp.status == 401

    async def test_forward_feature_requests_endpoint_requires_auth(
        self, aiohttp_client, father_app
    ):
        client = await aiohttp_client(father_app)
        resp = await client.post("/api/forward/feature-requests")
        assert resp.status == 401
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_father_engine.py::TestFatherForwarder -v`
Expected: FAIL — 404 (routes not registered)

- [ ] **Step 3: Create forwarder routes**

`src/father/routes/forwarder.py`:
```python
from __future__ import annotations

import logging

from aiohttp import web

from src.services.godfather_forwarder import (
    forward_pending_feature_requests,
    forward_system_report,
)

logger = logging.getLogger(__name__)

routes = web.RouteTableDef()


def require_auth(f):
    from src.father.auth import require_auth as _require_auth
    return _require_auth(f)


@routes.post("/api/forward/system-report")
@require_auth
async def trigger_forward_system_report(request: web.Request) -> web.Response:
    result = await forward_system_report(request.app)
    return web.json_response(result)


@routes.post("/api/forward/feature-requests")
@require_auth
async def trigger_forward_feature_requests(request: web.Request) -> web.Response:
    results = await forward_pending_feature_requests(request.app)
    return web.json_response({"forwarded": len(results), "results": results})
```

- [ ] **Step 4: Register in `__init__.py`**

In `src/father/routes/__init__.py`, add `forwarder` to the import block:
```python
from . import (  # noqa: E402
    analytics,  # noqa: F401
    bots,  # noqa: F401
    feature_requests,  # noqa: F401
    forwarder,  # noqa: F401
    health,  # noqa: F401
)
```

- [ ] **Step 5: Add background task in `father.py`**

In `src/bot/father.py`, add import and background loop:

```python
from src.services.godfather_forwarder import (
    forward_pending_feature_requests,
    forward_system_report,
)

GODFATHER_FORWARD_INTERVAL = 3600


async def _godfather_forward_loop(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(GODFATHER_FORWARD_INTERVAL)
            result = await forward_system_report(app)
            logger.info("Godfather forward (system report): %s", result)
            fr_results = await forward_pending_feature_requests(app)
            if fr_results:
                logger.info(
                    "Godfather forward (feature requests): %d forwarded",
                    len(fr_results),
                )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Godfather forward loop failed")
```

In `_start_background_tasks`, add:
```python
tasks.append(asyncio.create_task(_godfather_forward_loop(app)))
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/unit/test_father_engine.py::TestFatherForwarder -v`
Expected: PASS

---

### Task 5: Documentation

**Files:**
- Modify: `context.md` — update checklist
- Modify: `docs/superpowers/backlog.md` — mark item as done/in progress

- [ ] **Step 1: Update backlog.md**

- [ ] **Step 2: Run final full test suite**

Run: `pytest tests/unit/ -v --tb=short`
Expected: All existing tests pass, new tests pass

- [ ] **Step 3: Report completion**
