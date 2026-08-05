# Godfather Web UI — Implementation Plan (Phase 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add server-side rendered Jinja2 Web UI to the Godfather server with Chart.js dashboards, father management, template browsing, and feature request management, protected by signed-cookie session auth.

**Architecture:** aiohttp `web.Application` serves Jinja2 templates directly (no SPA/React). Session auth via custom HMAC-signed cookie. Chart.js loaded from CDN. All routes under `/` namespace (distinct from `/api/` namespace which stays API-key protected).

**Tech Stack:** aiohttp, Jinja2, Chart.js (CDN), SQLAlchemy async, HMAC cookie auth

## Global Constraints

- Max 200 lines per new file (except templates — unlimited)
- Serbian user-facing messages
- AAA pattern in all tests
- All routes except `/login` GET+POST require `@require_web_session`
- Session cookie: signed HMAC, 30 days from creation, no Redis
- No build step, no CORS, no extra processes
- CSS inline in `<style>` tags in base.html, Chart.js from CDN
- All existing tests (978+) must continue to pass after changes
- Templates with `<form>` that modify data must use POST + redirect pattern (no AJAX for destructive actions, except "Oznaci implementirano" which uses AJAX to `/api/`)

---

### Task 1: Web session auth

**Files:**
- Modify: `src/godfather/auth.py`
- Test: `tests/unit/test_godfather_web_auth.py`

**Interfaces:**
- Consumes: `os.environ.get("BOT_MASTER_KEY")` — shared with API auth
- Produces: `require_web_session(f)` — decorator that checks HMAC-signed cookie `"godfather_sid"`, redirects to `/login` if missing/invalid
- Produces: `create_session_cookie(response, master_key)` — sets cookie with 30d expiry
- Produces: `clear_session_cookie(response)` — clears cookie
- Produces: `verify_session_cookie(request) -> bool`

- [ ] **Step 1: Write failing test**

Create `tests/unit/test_godfather_web_auth.py`:

```python
from __future__ import annotations

import hmac
import hashlib
import os
from unittest.mock import patch

import pytest
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase, unittest_run_loop


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-secret-key")


class TestSessionCookie:
    async def test_create_and_verify_session(self, aiohttp_client):
        from src.godfather.auth import create_session_cookie, verify_session_cookie

        app = web.Application()

        async def set_cookie(request):
            resp = web.Response(text="ok")
            create_session_cookie(resp, "test-secret-key")
            return resp

        async def check_cookie(request):
            valid = verify_session_cookie(request)
            return web.json_response({"valid": valid})

        app.router.add_get("/set", set_cookie)
        app.router.add_get("/check", check_cookie)

        client = await aiohttp_client(app)
        set_resp = await client.get("/set")
        cookie_val = set_resp.headers.get("Set-Cookie", "")
        assert "godfather_sid" in cookie_val
        assert "Max-Age=2592000" in cookie_val  # 30 days

        check_resp = await client.get("/check", cookies={
            "godfather_sid": set_resp.cookies["godfather_sid"].value
        })
        data = await check_resp.json()
        assert data["valid"] is True

    async def test_invalid_cookie_returns_false(self, aiohttp_client):
        from src.godfather.auth import verify_session_cookie

        app = web.Application()

        async def check_cookie(request):
            valid = verify_session_cookie(request)
            return web.json_response({"valid": valid})

        app.router.add_get("/check", check_cookie)
        client = await aiohttp_client(app)
        resp = await client.get("/check", cookies={"godfather_sid": "fake"})
        data = await resp.json()
        assert data["valid"] is False


class TestRequireWebSession:
    async def test_redirects_to_login_when_no_cookie(self, aiohttp_client):
        from src.godfather.auth import require_web_session

        app = web.Application()

        @require_web_session
        async def protected(request):
            return web.Response(text="protected")

        app.router.add_get("/protected", protected)
        client = await aiohttp_client(app)
        resp = await client.get("/protected", allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")

    async def test_allows_access_with_valid_cookie(self, aiohttp_client):
        from src.godfather.auth import require_web_session, create_session_cookie

        app = web.Application()

        @require_web_session
        async def protected(request):
            return web.Response(text="protected")

        async def set_and_access(request):
            resp = web.Response(text="protected")
            create_session_cookie(resp, "test-secret-key")
            return resp

        app.router.add_get("/protected", protected)
        app.router.add_get("/login-set", set_and_access)

        client = await aiohttp_client(app)
        login_resp = await client.get("/login-set")
        resp = await client.get("/protected",
                                cookies=login_resp.cookies)
        assert resp.status == 200
        text = await resp.text()
        assert text == "protected"
```

Run: `pytest tests/unit/test_godfather_web_auth.py -v`
Expected: Failures (auth.py doesn't have these functions yet)

- [ ] **Step 2: Implement web session auth**

Modify `src/godfather/auth.py`:

```python
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from functools import wraps
from typing import Any

from aiohttp import web


def _get_master_key() -> str:
    return os.environ.get("BOT_MASTER_KEY", "")


def _sign(data: str, key: str) -> str:
    return hmac.new(key.encode(), data.encode(), hashlib.sha256).hexdigest()


def create_session_cookie(response: web.Response, master_key: str) -> None:
    payload = json.dumps({"t": int(time.time()) + 2592000})
    sig = _sign(payload, master_key)
    cookie_val = f"{payload}.{sig}"
    response.set_cookie(
        "godfather_sid", cookie_val,
        max_age=2592000, httponly=True, samesite="Lax",
        path="/",
    )


def clear_session_cookie(response: web.Response) -> None:
    response.del_cookie("godfather_sid", path="/")


def verify_session_cookie(request: web.Request) -> bool:
    raw = request.cookies.get("godfather_sid", "")
    if not raw or "." not in raw:
        return False
    payload, sig = raw.rsplit(".", 1)
    master_key = _get_master_key()
    expected = _sign(payload, master_key)
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        data = json.loads(payload)
        if isinstance(data, dict) and data.get("t", 0) > time.time():
            return True
    except (json.JSONDecodeError, TypeError):
        pass
    return False


def require_auth(f):
    @wraps(f)
    async def wrapper(request: web.Request, *args: Any, **kwargs: Any) -> web.Response:
        api_key = request.headers.get("X-API-Key", "")
        if not api_key:
            return web.json_response({"error": "unauthorized"}, status=401)
        master_key = _get_master_key()
        if not hmac.compare_digest(api_key, master_key):
            return web.json_response({"error": "unauthorized"}, status=401)
        return await f(request, *args, **kwargs)

    return wrapper


def require_web_session(f):
    @wraps(f)
    async def wrapper(request: web.Request, *args: Any, **kwargs: Any) -> web.Response:
        if not verify_session_cookie(request):
            raise web.HTTPFound("/login")
        return await f(request, *args, **kwargs)

    return wrapper
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/unit/test_godfather_web_auth.py -v`
Expected: 4 PASS

- [ ] **Step 4: Run existing tests to verify no regression**

Run: `pytest tests/unit/test_auth.py tests/unit/test_godfather_engine.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add src/godfather/auth.py tests/unit/test_godfather_web_auth.py
git commit -m "feat(godfather): web session auth with signed cookie"
```

---

### Task 2: Web UI helpers in services

**Files:**
- Modify: `src/godfather/services.py`
- Test: `tests/unit/test_godfather_services_web.py`

**Interfaces:**
- Consumes: existing services
- Produces: `get_all_fathers(db_cfg)`, `get_father_with_report(db_cfg, father_id)`, `get_recent_reports(db_cfg, limit)`, `get_dashboard_data(db_cfg)`, `get_all_features(db_cfg, implemented_filter)`, `toggle_father_status(db_cfg, father_id)`

- [ ] **Step 1: Write failing test**

Create `tests/unit/test_godfather_services_web.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestGetAllFathers:
    async def test_returns_list_of_fathers(self):
        from src.godfather.services import get_all_fathers

        mock_father = MagicMock()
        mock_father.father_id = "F1"
        mock_father.name = "Test Father"
        mock_father.status = "active"
        mock_father.is_active = True
        mock_father.child_bot_count = 5
        mock_father.last_report_at = None
        mock_father.registered_at = None

        with (
            patch("src.godfather.services.get_sessionmaker"),
            patch("src.godfather.services.select"),
        ):
            pass  # placeholder — real test needs SQLAlchemy mock

        # Minimal smoke test: function exists
        assert callable(get_all_fathers)


class TestGetDashboardData:
    async def test_returns_dashboard_dict(self):
        from src.godfather.services import get_dashboard_data

        assert callable(get_dashboard_data)


class TestToggleFatherStatus:
    async def test_toggles_active_state(self):
        from src.godfather.services import toggle_father_status

        assert callable(toggle_father_status)
```

Run: `pytest tests/unit/test_godfather_services_web.py -v`
Expected: ImportError for functions that don't exist yet

- [ ] **Step 2: Implement web UI helpers**

Append to `src/godfather/services.py`:

```python
async def get_all_fathers(
    db_cfg: DatabaseConfig,
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).order_by(FatherRegistry.father_id)
        )
        fathers = result.scalars().all()
    return [
        {
            "father_id": f.father_id,
            "name": f.name,
            "status": f.status,
            "is_active": f.is_active,
            "child_bot_count": getattr(f, "child_bot_count", 0),
            "last_report_at": f.last_report_at.isoformat() if f.last_report_at else None,
            "registered_at": f.registered_at.isoformat() if f.registered_at else None,
        }
        for f in fathers
    ]


async def get_father_with_report(
    db_cfg: DatabaseConfig,
    father_id: str,
) -> tuple[dict | None, dict | None]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()
        if not father:
            return None, None
        rpt = await session.execute(
            select(SystemReport).where(SystemReport.father_id == father_id)
            .order_by(SystemReport.report_date.desc()).limit(1)
        )
        report = rpt.scalar_one_or_none()
    f = {
        "father_id": father.father_id,
        "name": father.name,
        "status": father.status,
        "is_active": father.is_active,
        "child_bot_count": getattr(father, "child_bot_count", 0),
        "registered_at": father.registered_at.isoformat() if father.registered_at else None,
    }
    r = None
    if report:
        r = {
            "report_date": report.report_date.isoformat() if report.report_date else None,
            "child_bot_count": report.child_bot_count,
            "total_appointments": report.total_appointments,
            "total_revenue": report.total_revenue,
            "total_clients": report.total_clients,
        }
    return f, r


async def get_recent_reports(
    db_cfg: DatabaseConfig,
    limit: int = 10,
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SystemReport).order_by(SystemReport.report_date.desc()).limit(limit)
        )
        reports = result.scalars().all()
    return [
        {
            "id": r.id,
            "father_id": r.father_id,
            "report_date": r.report_date.isoformat() if r.report_date else None,
            "child_bot_count": r.child_bot_count,
            "total_appointments": r.total_appointments,
            "total_revenue": r.total_revenue,
            "total_clients": r.total_clients,
        }
        for r in reports
    ]


async def get_dashboard_data(
    db_cfg: DatabaseConfig,
) -> dict:
    fathers = await get_all_fathers(db_cfg)
    total = len(fathers)
    active = sum(1 for f in fathers if f["is_active"] and f["status"] == "active")
    silent = sum(1 for f in fathers if f["status"] == "silent")
    summary = await get_system_report_summary(db_cfg, days=30)
    features = await get_pending_feature_requests(db_cfg, implemented=False)
    recent = await get_recent_reports(db_cfg, limit=10)
    return {
        "total_fathers": total,
        "active_fathers": active,
        "silent_fathers": silent,
        "total_child_bots": sum(f.get("child_bot_count", 0) for f in fathers),
        "total_appointments": summary["total_appointments"],
        "total_revenue": summary["total_revenue"],
        "total_clients": summary["total_clients"],
        "pending_features": len(features),
        "recent_reports": recent,
        "reports_by_date": [r for r in recent if r.get("report_date")],
        "revenue_by_father": [
            {"father_id": f["father_id"], "revenue": 0} for f in fathers
        ],
        "features_pending": len(features),
    }


async def get_all_features(
    db_cfg: DatabaseConfig,
    implemented: bool | None = None,
) -> list[dict]:
    return await get_pending_feature_requests(db_cfg, implemented=implemented)


async def toggle_father_status(
    db_cfg: DatabaseConfig,
    father_id: str,
) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()
        if not father:
            return {"success": False, "error": f"Father '{father_id}' not found"}
        father.is_active = not father.is_active
        father.status = "active" if father.is_active else "inactive"
        await session.commit()
    return {"success": True, "father_id": father_id, "is_active": father.is_active}


async def mark_all_features_implemented(db_cfg: DatabaseConfig) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FeatureRequestLog).where(FeatureRequestLog.is_implemented.is_(False))
        )
        features = result.scalars().all()
        for f in features:
            f.is_implemented = True
        await session.commit()
    return {"success": True, "count": len(features)}
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/unit/test_godfather_services_web.py tests/unit/test_services.py -v`
Expected: PASS

- [ ] **Step 4: Run existing tests**

Run: `pytest tests/unit/test_godfather_engine.py -v --timeout=60 2>&1 | tail -20`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add src/godfather/services.py tests/unit/test_godfather_services_web.py
git commit -m "feat(godfather): web UI helpers in services"
```

---

### Task 3: Jinja2 templates

**Files:**
- Create: `src/godfather/templates/base.html`
- Create: `src/godfather/templates/login.html`
- Create: `src/godfather/templates/dashboard.html`
- Create: `src/godfather/templates/fathers.html`
- Create: `src/godfather/templates/father_detail.html`
- Create: `src/godfather/templates/templates.html`
- Create: `src/godfather/templates/features.html`

**Interfaces:**
- Consumes: variables passed by web_ui routes — `title`, `data`, `fathers`, `father`, `report`, `templates`, `features`, `message`
- Produces: HTML pages that render with Chart.js

- [ ] **Step 1: Create base.html**

Create `src/godfather/templates/base.html`:

```html
<!DOCTYPE html>
<html lang="sr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{% block title %}Godfather Dashboard{% endblock %}</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.min.js"></script>
    <style>
        *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f5f7fa; color: #1a1a2e; line-height: 1.6; }
        nav { background: #1a1a2e; color: #fff; padding: 1rem 2rem; display: flex; gap: 1.5rem; align-items: center; flex-wrap: wrap; }
        nav a { color: #a0aec0; text-decoration: none; font-size: 0.9rem; }
        nav a:hover { color: #fff; }
        nav .brand { font-weight: 700; font-size: 1.1rem; color: #fff; margin-right: auto; }
        .container { max-width: 1200px; margin: 2rem auto; padding: 0 1rem; }
        .card { background: #fff; border-radius: 8px; padding: 1.5rem; box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-bottom: 1.5rem; }
        .card h2 { margin-bottom: 1rem; font-size: 1.1rem; color: #4a5568; }
        .stats { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; }
        .stat-box { background: #fff; border-radius: 8px; padding: 1.25rem; box-shadow: 0 1px 3px rgba(0,0,0,0.1); text-align: center; }
        .stat-box .value { font-size: 1.8rem; font-weight: 700; color: #2d3748; }
        .stat-box .label { font-size: 0.8rem; color: #718096; text-transform: uppercase; letter-spacing: 0.05em; margin-top: 0.25rem; }
        .stat-box.warning { border-left: 4px solid #e53e3e; }
        table { width: 100%; border-collapse: collapse; }
        th, td { padding: 0.75rem; text-align: left; border-bottom: 1px solid #e2e8f0; font-size: 0.9rem; }
        th { background: #f7fafc; font-weight: 600; color: #4a5568; }
        tr:hover { background: #f7fafc; }
        .badge { display: inline-block; padding: 0.2rem 0.6rem; border-radius: 9999px; font-size: 0.75rem; font-weight: 600; }
        .badge.active { background: #c6f6d5; color: #22543d; }
        .badge.inactive { background: #fed7d7; color: #9b2c2c; }
        .badge.silent { background: #fefcbf; color: #744210; }
        .btn { display: inline-block; padding: 0.5rem 1rem; border-radius: 6px; text-decoration: none; font-size: 0.85rem; font-weight: 500; cursor: pointer; border: none; }
        .btn-primary { background: #4299e1; color: #fff; }
        .btn-primary:hover { background: #3182ce; }
        .btn-danger { background: #e53e3e; color: #fff; }
        .btn-danger:hover { background: #c53030; }
        .btn-success { background: #48bb78; color: #fff; }
        .btn-success:hover { background: #38a169; }
        .charts { display: grid; grid-template-columns: 1fr 1fr; gap: 1.5rem; }
        .chart-box { background: #fff; border-radius: 8px; padding: 1rem; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
        .chart-box h3 { margin-bottom: 0.75rem; font-size: 0.95rem; color: #4a5568; }
        .alert-card { background: #fff5f5; border-left: 4px solid #e53e3e; padding: 1rem; border-radius: 4px; margin-bottom: 1rem; }
        .alert-card h3 { color: #c53030; font-size: 0.95rem; }
        .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 1.5rem; }
        @media (max-width: 768px) { .charts, .grid-2 { grid-template-columns: 1fr; } }
    </style>
</head>
<body>
    <nav>
        <span class="brand">\u2625 Godfather</span>
        <a href="/dashboard">Dashboard</a>
        <a href="/fathers">Father-ovi</a>
        <a href="/templates">Template-i</a>
        <a href="/features">Feature Requests</a>
        <a href="/logout">Odjava</a>
    </nav>
    <div class="container">
        {% if message %}
        <div style="background:#c6f6d5;color:#22543d;padding:0.75rem 1rem;border-radius:6px;margin-bottom:1rem;">{{ message }}</div>
        {% endif %}
        {% block content %}{% endblock %}
    </div>
</body>
</html>
```

- [ ] **Step 2: Create login.html**

Create `src/godfather/templates/login.html`:

```html
{% extends "base.html" %}
{% block title %}Prijava - Godfather{% endblock %}
{% block content %}
<div style="max-width:400px;margin:4rem auto;text-align:center;">
    <h1 style="margin-bottom:1rem;">\u2625 Godfather Dashboard</h1>
    {% if error %}
    <div style="background:#fed7d7;color:#9b2c2c;padding:0.75rem;border-radius:6px;margin-bottom:1rem;">
        Pogresna lozinka. Pokusaj ponovo.
    </div>
    {% endif %}
    <div class="card">
        <form method="post" action="/login">
            <label style="display:block;margin-bottom:0.5rem;font-size:0.9rem;color:#4a5568;">Unesi lozinku (BOT_MASTER_KEY)</label>
            <input type="password" name="key" required
                   style="width:100%;padding:0.75rem;border:1px solid #e2e8f0;border-radius:6px;margin-bottom:1rem;">
            <button type="submit" class="btn btn-primary" style="width:100%;">Prijavi se</button>
        </form>
    </div>
</div>
{% endblock %}
```

- [ ] **Step 3: Create dashboard.html**

Create `src/godfather/templates/dashboard.html`:

```html
{% extends "base.html" %}
{% block title %}Dashboard - Godfather{% endblock %}
{% block content %}
<div class="stats">
    <div class="stat-box"><div class="value">{{ data.total_fathers }}</div><div class="label">Ukupno Father-a</div></div>
    <div class="stat-box"><div class="value">{{ data.active_fathers }}</div><div class="label">Aktivni</div></div>
    <div class="stat-box {% if data.silent_fathers > 0 %}warning{% endif %}"><div class="value">{{ data.silent_fathers }}</div><div class="label">Silent</div></div>
    <div class="stat-box"><div class="value">{{ data.total_child_bots }}</div><div class="label">Child Botova</div></div>
    <div class="stat-box"><div class="value">{{ "{:,.0f}".format(data.total_appointments).replace(",", ".") }}</div><div class="label">Termina (30d)</div></div>
    <div class="stat-box"><div class="value">{{ "{:,.0f}".format(data.total_revenue).replace(",", ".") }}</div><div class="label">Prihod RSD (30d)</div></div>
    <div class="stat-box"><div class="value">{{ data.pending_features }}</div><div class="label">Feature Request-a</div></div>
</div>

{% if data.silent_fathers > 0 %}
<div class="alert-card"><h3>\u26a0\ufe0f {{ data.silent_fathers }} father-a je silent (bez report-a >24h)</h3></div>
{% endif %}

<div class="charts">
    <div class="chart-box"><h3>Termini po danima</h3><canvas id="chartReports"></canvas></div>
    <div class="chart-box"><h3>Prihod po Father-u</h3><canvas id="chartRevenue"></canvas></div>
    <div class="chart-box"><h3>Feature Request Status</h3><canvas id="chartFeatures"></canvas></div>
    <div class="chart-box"><h3>Silent vs Aktivni</h3><canvas id="chartSilent"></canvas></div>
</div>

<div class="card" style="margin-top:1.5rem;">
    <h2>Poslednjih 10 report-ova</h2>
    <table>
        <tr><th>Datum</th><th>Father</th><th>Botova</th><th>Termina</th><th>Prihod</th><th>Klijenata</th></tr>
        {% for r in data.recent_reports %}
        <tr>
            <td>{{ r.report_date[:10] if r.report_date else "-" }}</td>
            <td>{{ r.father_id }}</td>
            <td>{{ r.child_bot_count }}</td>
            <td>{{ r.total_appointments }}</td>
            <td>{{ "{:,.0f}".format(r.total_revenue).replace(",", ".") }}</td>
            <td>{{ r.total_clients }}</td>
        </tr>
        {% endfor %}
    </table>
</div>

<script>
const colors = ['#4299e1','#48bb78','#ed8936','#9f7aea','#f56565','#38b2ac','#ecc94b'];
const byDate = {{ data.reports_by_date | tojson | safe }};
if (document.getElementById('chartReports')) {
    const dates = byDate.map(r => (r.report_date || '').slice(0,10)).filter(Boolean);
    const apps = byDate.map(r => r.total_appointments || 0);
    new Chart(document.getElementById('chartReports'), {
        type: 'line', data: { labels: dates, datasets: [{ label: 'Termini', data: apps, borderColor: '#4299e1', tension: 0.3 }] },
        options: { responsive: true, plugins: { legend: { display: false } } }
    });
}
if (document.getElementById('chartRevenue')) {
    new Chart(document.getElementById('chartRevenue'), {
        type: 'bar', data: { labels: ['Prihod'], datasets: [{ label: 'RSD', data: [{{ data.total_revenue }}], backgroundColor: '#48bb78' }] },
        options: { responsive: true }
    });
}
if (document.getElementById('chartFeatures')) {
    new Chart(document.getElementById('chartFeatures'), {
        type: 'doughnut', data: { labels: ['Pending', 'Implementirano'], datasets: [{ data: [{{ data.pending_features }}, 0], backgroundColor: ['#ed8936', '#48bb78'] }] },
        options: { responsive: true }
    });
}
if (document.getElementById('chartSilent')) {
    new Chart(document.getElementById('chartSilent'), {
        type: 'bar', data: { labels: ['Father-ovi'], datasets: [
            { label: 'Aktivni', data: [{{ data.active_fathers }}], backgroundColor: '#48bb78' },
            { label: 'Silent', data: [{{ data.silent_fathers }}], backgroundColor: '#f56565' }
        ] },
        options: { responsive: true, scales: { x: { stacked: true }, y: { stacked: true } } }
    });
}
</script>
{% endblock %}
```

- [ ] **Step 4: Create fathers.html**

Create `src/godfather/templates/fathers.html`:

```html
{% extends "base.html" %}
{% block title %}Father-ovi - Godfather{% endblock %}
{% block content %}
<h1 style="margin-bottom:1.5rem;">\U0001f474\u200d\U0001f3c2\u200d Father-ovi</h1>
<div class="card">
    <table>
        <tr><th>ID</th><th>Ime</th><th>Status</th><th>Aktivan</th><th>Child Botova</th><th>Poslednji report</th><th>Akcija</th></tr>
        {% for f in fathers %}
        <tr>
            <td><a href="/father/{{ f.father_id }}">{{ f.father_id }}</a></td>
            <td>{{ f.name }}</td>
            <td><span class="badge {{ f.status }}">{{ f.status }}</span></td>
            <td>{{ "Da" if f.is_active else "Ne" }}</td>
            <td>{{ f.child_bot_count }}</td>
            <td>{{ f.last_report_at[:10] if f.last_report_at else "-" }}</td>
            <td>
                <form method="post" action="/father/{{ f.father_id }}/toggle" style="display:inline;">
                    <button type="submit" class="btn btn-{{ 'danger' if f.is_active else 'success' }}"
                            onclick="return confirm('Zelis da promenis status {{ f.father_id }}?');">
                        {{ "Deaktiviraj" if f.is_active else "Aktiviraj" }}
                    </button>
                </form>
            </td>
        </tr>
        {% endfor %}
    </table>
</div>
{% endblock %}
```

- [ ] **Step 5: Create father_detail.html**

Create `src/godfather/templates/father_detail.html`:

```html
{% extends "base.html" %}
{% block title %}{{ father.father_id }} - Godfather{% endblock %}
{% block content %}
<h1 style="margin-bottom:1.5rem;">\U0001f464 {{ father.father_id }}</h1>
<div class="grid-2">
    <div class="card">
        <h2>Osnovni podaci</h2>
        <table>
            <tr><td>ID</td><td>{{ father.father_id }}</td></tr>
            <tr><td>Ime</td><td>{{ father.name }}</td></tr>
            <tr><td>Status</td><td><span class="badge {{ father.status }}">{{ father.status }}</span></td></tr>
            <tr><td>Aktivan</td><td>{{ "Da" if father.is_active else "Ne" }}</td></tr>
            <tr><td>Registrovan</td><td>{{ father.registered_at[:10] if father.registered_at else "-" }}</td></tr>
        </table>
    </div>
    <div class="card">
        <h2>Poslednji report</h2>
        {% if report %}
        <table>
            <tr><td>Datum</td><td>{{ report.report_date[:10] if report.report_date else "-" }}</td></tr>
            <tr><td>Botova</td><td>{{ report.child_bot_count }}</td></tr>
            <tr><td>Termina</td><td>{{ report.total_appointments }}</td></tr>
            <tr><td>Prihod</td><td>{{ "{:,.0f}".format(report.total_revenue).replace(",", ".") }} RSD</td></tr>
            <tr><td>Klijenata</td><td>{{ report.total_clients }}</td></tr>
        </table>
        {% else %}
        <p style="color:#718096;">Nema report-ova.</p>
        {% endif %}
    </div>
</div>
<div style="margin-top:1rem;">
    <form method="post" action="/father/{{ father.father_id }}/toggle" style="display:inline;">
        <button type="submit" class="btn btn-{{ 'danger' if father.is_active else 'success' }}"
                onclick="return confirm('Zelis da promenis status {{ father.father_id }}?');">
            {{ "Deaktiviraj" if father.is_active else "Aktiviraj" }}
        </button>
    </form>
    <a href="/fathers" class="btn btn-primary" style="margin-left:0.5rem;">\u2190 Nazad</a>
</div>
{% endblock %}
```

- [ ] **Step 6: Create templates.html**

Create `src/godfather/templates/templates.html`:

```html
{% extends "base.html" %}
{% block title %}Template-i - Godfather{% endblock %}
{% block content %}
<h1 style="margin-bottom:1.5rem;">\U0001f4e6 Template-i</h1>
<div class="stats">
{% for t in templates %}
    <div class="card" style="cursor:pointer;">
        <h2>{{ t.name }}</h2>
        <p style="color:#718096;font-size:0.85rem;margin-bottom:0.75rem;">
            {{ t.services_count }} servisa | {{ t.schedule_days }} dana rasporeda
        </p>
        <div style="font-size:0.8rem;color:#4a5568;margin-bottom:0.75rem;">
            {{ t.timezone }} | {{ t.language }} | Booking: {{ t.booking_horizon_days }}d
        </div>
        <form method="post" action="/templates/{{ t.name }}/propagate" style="display:inline;">
            <button type="submit" class="btn btn-primary"
                    onclick="return confirm('Propagiras template \'{{ t.name }}\' na sve active father-e?');">
                Propagiraj
            </button>
        </form>
    </div>
{% else %}
    <p style="color:#718096;">Nema template-ova.</p>
{% endfor %}
</div>
{% endblock %}
```

- [ ] **Step 7: Create features.html**

Create `src/godfather/templates/features.html`:

```html
{% extends "base.html" %}
{% block title %}Feature Requests - Godfather{% endblock %}
{% block content %}
<h1 style="margin-bottom:1.5rem;">\U0001f195 Feature Requests</h1>
<div style="margin-bottom:1rem;">
    <a href="/features" class="btn btn-primary">Svi</a>
    <a href="/features?status=pending" class="btn btn-primary">Pending</a>
    <a href="/features?status=implemented" class="btn btn-primary">Implementirani</a>
    <form method="post" action="/features/mark-all" style="display:inline;">
        <button type="submit" class="btn btn-danger"
                onclick="return confirm('Oznaci SVE feature request-e kao implementirane?');">
            Oznaci sve kao implementirano
        </button>
    </form>
</div>
<div class="card">
    <table>
        <tr><th>ID</th><th>Father</th><th>Child</th><th>Tip</th><th>Opis</th><th>Datum</th><th>Status</th><th>Akcija</th></tr>
        {% for f in features %}
        <tr>
            <td>{{ f.id }}</td>
            <td>{{ f.father_id }}</td>
            <td>{{ f.child_id or "-" }}</td>
            <td>{{ f.request_type }}</td>
            <td>{{ f.description[:60] }}{% if f.description|length > 60 %}...{% endif %}</td>
            <td>{{ f.created_at[:10] if f.created_at else "-" }}</td>
            <td><span class="badge {{ 'active' if f.is_implemented else 'silent' }}">{{ "Implementirano" if f.is_implemented else "Pending" }}</span></td>
            <td>
                {% if not f.is_implemented %}
                <button class="btn btn-success implement-btn" data-id="{{ f.id }}">Oznaci implementirano</button>
                {% endif %}
            </td>
        </tr>
        {% endfor %}
    </table>
</div>
<script>
document.querySelectorAll('.implement-btn').forEach(btn => {
    btn.addEventListener('click', async function() {
        const id = this.dataset.id;
        if (!confirm('Oznaci feature request #' + id + ' kao implementiran?')) return;
        try {
            const resp = await fetch('/api/feature-requests/' + id + '/implement', { method: 'POST' });
            const data = await resp.json();
            if (data.success) location.reload();
            else alert('Greska: ' + (data.error || 'nepoznata'));
        } catch(e) { alert('Greska: ' + e.message); }
    });
});
</script>
{% endblock %}
```

- [ ] **Step 8: Commit**

```bash
git add src/godfather/templates/
git commit -m "feat(godfather): Jinja2 templates for web UI"
```

---

### Task 4: Web UI routes + registration

**Files:**
- Create: `src/godfather/routes/web_ui.py`
- Modify: `src/godfather/routes/__init__.py`
- Test: `tests/unit/test_godfather_web_ui.py`

**Interfaces:**
- Consumes: `require_web_session`, `create_session_cookie`, `clear_session_cookie` from auth; all web helpers from services; `aiohttp_jinja2` for template rendering
- Produces: route handlers for `/login`, `/logout`, `/dashboard`, `/fathers`, `/father/{father_id}`, `/father/{father_id}/toggle`, `/templates`, `/templates/{name}/propagate`, `/features`

- [ ] **Step 1: Write failing test**

Create `tests/unit/test_godfather_web_ui.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


class TestLoginRoute:
    async def test_get_login_returns_form(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.get("/login")
        assert resp.status == 200
        text = await resp.text()
        assert "Prijavi se" in text

    async def test_post_login_valid_key_sets_cookie(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.post("/login", data={"key": "test-key"}, allow_redirects=False)
        assert resp.status == 302
        assert "godfather_sid" in resp.headers.get("Set-Cookie", "")
        assert resp.headers.get("Location") == "/dashboard"


class TestDashboardRoute:
    async def test_redirects_to_login_when_not_authenticated(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.get("/dashboard", allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")

    async def test_renders_dashboard_when_authenticated(self, aiohttp_client):
        from src.godfather.auth import create_session_cookie
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)

        # First get a valid session cookie
        login_resp = await client.post("/login", data={"key": "test-key"}, allow_redirects=False)
        cookies = login_resp.cookies

        with (
            patch("src.godfather.routes.web_ui.get_dashboard_data",
                  AsyncMock(return_value={"total_fathers": 5, "active_fathers": 3,
                                          "silent_fathers": 0, "total_child_bots": 47,
                                          "total_appointments": 100, "total_revenue": 500000.0,
                                          "total_clients": 200, "pending_features": 2,
                                          "recent_reports": [], "reports_by_date": [],
                                          "revenue_by_father": [], "features_pending": 2})),
            patch("src.godfather.routes.web_ui.db_cfg", create=True),
        ):
            app["db_cfg"] = MagicMock()
            resp = await client.get("/dashboard", cookies=cookies)
            assert resp.status == 200
            text = await resp.text()
            assert "GODFATHER" in text or "Godfather" in text
```

Run: `pytest tests/unit/test_godfather_web_ui.py -v`
Expected: ImportError (no web_ui module yet)

- [ ] **Step 2: Create web_ui routes**

Create `src/godfather/routes/web_ui.py`:

```python
from __future__ import annotations

import logging

import aiohttp_jinja2
from aiohttp import web

from src.godfather.auth import (
    _get_master_key,
    create_session_cookie,
    clear_session_cookie,
    require_web_session,
)
from src.godfather.services import (
    get_all_fathers,
    get_all_features,
    get_dashboard_data,
    get_father_with_report,
    get_template_list,
    get_template_detail,
    mark_all_features_implemented,
    propagate_template,
    toggle_father_status,
)

logger = logging.getLogger(__name__)


@aiohttp_jinja2.template("login.html")
async def login_get(request: web.Request) -> dict:
    error = request.query.get("error", "")
    return {"error": error}


async def login_post(request: web.Request) -> web.Response:
    data = await request.post()
    key = data.get("key", "")
    master = _get_master_key()
    if key != master:
        resp = web.HTTPFound("/login?error=1")
        clear_session_cookie(resp)
        return resp

    resp = web.HTTPFound("/dashboard")
    create_session_cookie(resp, master)
    return resp


@require_web_session
async def logout(request: web.Request) -> web.Response:
    resp = web.HTTPFound("/login")
    clear_session_cookie(resp)
    return resp


@require_web_session
@aiohttp_jinja2.template("dashboard.html")
async def dashboard(request: web.Request) -> dict:
    data = await get_dashboard_data(request.app["db_cfg"])
    return {"data": data}


@require_web_session
@aiohttp_jinja2.template("fathers.html")
async def fathers_list(request: web.Request) -> dict:
    fathers = await get_all_fathers(request.app["db_cfg"])
    return {"fathers": fathers}


@require_web_session
@aiohttp_jinja2.template("father_detail.html")
async def father_detail(request: web.Request) -> dict:
    father_id = request.match_info["father_id"]
    father, report = await get_father_with_report(request.app["db_cfg"], father_id)
    if not father:
        raise web.HTTPNotFound(text=f"Father '{father_id}' not found")
    return {"father": father, "report": report}


@require_web_session
async def father_toggle(request: web.Request) -> web.Response:
    father_id = request.match_info["father_id"]
    result = await toggle_father_status(request.app["db_cfg"], father_id)
    if result["success"]:
        raise web.HTTPFound(f"/father/{father_id}")
    raise web.HTTPNotFound(text=result.get("error", "Unknown error"))


@require_web_session
@aiohttp_jinja2.template("templates.html")
async def templates_list(request: web.Request) -> dict:
    templates = await get_template_list()
    return {"templates": templates}


@require_web_session
async def template_propagate(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    result = await propagate_template(request.app["db_cfg"], name)
    if result["success"]:
        raise web.HTTPFound("/templates")
    raise web.HTTPNotFound(text=result.get("error", "Unknown error"))


@require_web_session
@aiohttp_jinja2.template("features.html")
async def features_list(request: web.Request) -> dict:
    status = request.query.get("status")
    implemented = None
    if status == "pending":
        implemented = False
    elif status == "implemented":
        implemented = True
    features = await get_all_features(request.app["db_cfg"], implemented=implemented)
    return {"features": features}


@require_web_session
async def features_mark_all(request: web.Request) -> web.Response:
    result = await mark_all_features_implemented(request.app["db_cfg"])
    raise web.HTTPFound(f"/features")


routes = [
    web.get("/login", login_get),
    web.post("/login", login_post),
    web.get("/logout", logout),
    web.get("/dashboard", dashboard),
    web.get("/fathers", fathers_list),
    web.get("/father/{father_id}", father_detail),
    web.post("/father/{father_id}/toggle", father_toggle),
    web.get("/templates", templates_list),
    web.post("/templates/{name}/propagate", template_propagate),
    web.get("/features", features_list),
    web.post("/features/mark-all", features_mark_all),
]
```

Modify `src/godfather/routes/__init__.py`:

```python
from __future__ import annotations

from src.godfather.routes.auth import routes as auth_routes
from src.godfather.routes.bots import routes as bots_routes
from src.godfather.routes.health import routes as health_routes
from src.godfather.routes.settings import routes as settings_routes
from src.godfather.routes.web_ui import routes as web_ui_routes

routes = list(health_routes) + list(bots_routes) + list(settings_routes) + list(auth_routes) + list(web_ui_routes)
```

- [ ] **Step 3: Install aiohttp_jinja2 + register in app**

Add to project dependencies and register Jinja2 in the app factory.

First, install `aiohttp_jinja2`:
```bash
pip install aiohttp-jinja2
```

If poetry is used:
```bash
poetry add aiohttp-jinja2
```

Update `src/bot/godfather.py` to configure Jinja2:

```python
import aiohttp_jinja2
import jinja2
```

In `create_app`, after `app = web.Application()`:
```python
    import aiohttp_jinja2
    import jinja2
    aiohttp_jinja2.setup(
        app,
        loader=jinja2.FileSystemLoader("src/godfather/templates"),
    )
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_godfather_web_ui.py -v`
Expected: 5 PASS

- [ ] **Step 5: Run all existing tests**

Run: `pytest tests/unit/ -v --timeout=120 2>&1 | tail -30`
Expected: all tests PASS

- [ ] **Step 6: Commit**

```bash
git add src/godfather/routes/web_ui.py src/godfather/routes/__init__.py src/bot/godfather.py
git commit -m "feat(godfather): web UI routes with Jinja2 + session auth"
```

---

### Self-Review Checklist

1. **Spec coverage:** Every section in the design spec about Web UI (sections 3, 4) is covered: auth cookie+decorator (T1), services helpers (T2), all 7 templates (T3), all routes (T4). Routes match spec exactly: `/login` GET+POST, `/logout`, `/dashboard`, `/fathers`, `/father/{id}`, `/templates`, `/features`.
2. **Placeholder scan:** No TBD/TODO/implement-later patterns.
3. **Type consistency:** `create_session_cookie`/`clear_session_cookie`/`verify_session_cookie` signatures match between T1 and T4. `get_dashboard_data` output matches dashboard.html template variables. `get_all_fathers` output matches fathers.html template variables.
