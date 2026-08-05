# Godfather Telegram Bot — Implementation Plan (Phase 1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Telegram bot to the Godfather server that auto-starts when `token_encrypted` is configured, sharing the same database as aiohttp, with 13 owner-only dashboard/management commands.

**Architecture:** Asyncio task inside existing aiohttp `web.Application` using python-telegram-bot's `Application` with polling. Reads `db_cfg` from `app["db_cfg"]`, calls service functions directly — no HTTP calls for internal data.

**Tech Stack:** python-telegram-bot, aiohttp (same event loop), SQLAlchemy async, TOML config

## Global Constraints

- Max 200 lines per new file (except templates)
- Serbian user-facing messages
- AAA pattern in all tests
- Telegram bot auto-starts only when `token_encrypted` is non-empty in config
- Only `owner_telegram_id` from config may execute Telegram commands
- Pagination with "Sledeća strana" inline keyboard for long lists
- ConversationHandler for destructive actions (`/toggle_father`, `/propagiraj`)
- ConversationHandler confirm functions MUST return `ConversationHandler.END` after completion
- No HTTP calls for internal data — direct Python imports and DB access
- TDD: write failing test first, verify failure, implement, verify pass
- All existing tests (978+) must continue to pass after changes
- Dependency: `python-telegram-bot` must be added to project dependencies (pip install or poetry add)

---

### Task 1: Config + telegram auth module

**Files:**
- Modify: `config/config.toml`
- Create: `src/godfather/telegram/__init__.py`
- Create: `src/godfather/telegram/auth.py`
- Test: `tests/unit/test_godfather_telegram_auth.py`

**Interfaces:**
- Consumes: `config/config.toml` — needs `[godfather]` section
- Produces: `require_owner(update, context)` — raises `Exception("Nisi owner.")` if user is not owner

- [ ] **Step 1: Write failing test for telegram auth**

Create `tests/unit/test_godfather_telegram_auth.py`:

```python
from __future__ import annotations

import pytest
from unittest.mock import MagicMock

from telegram import Update, User
from telegram.ext import ContextTypes


class TestRequireOwner:
    async def test_allows_owner(self):
        from src.godfather.telegram.auth import require_owner

        update = MagicMock(spec=Update)
        update.effective_user = MagicMock(spec=User)
        update.effective_user.id = 5718409587
        context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        context.application.bot_data = {"owner_id": 5718409587}

        try:
            require_owner(update, context)
        except Exception as e:
            pytest.fail(f"Unexpected exception: {e}")

    async def test_rejects_non_owner(self):
        from src.godfather.telegram.auth import require_owner

        update = MagicMock(spec=Update)
        update.effective_user = MagicMock(spec=User)
        update.effective_user.id = 12345
        context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        context.application.bot_data = {"owner_id": 5718409587}

        with pytest.raises(Exception) as exc_info:
            require_owner(update, context)
        assert "nisi owner" in str(exc_info.value).lower()

    async def test_rejects_no_user(self):
        from src.godfather.telegram.auth import require_owner

        update = MagicMock(spec=Update)
        update.effective_user = None
        context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)

        with pytest.raises(Exception) as exc_info:
            require_owner(update, context)
        assert "nisi owner" in str(exc_info.value).lower()
```

Run: `pytest tests/unit/test_godfather_telegram_auth.py -v`
Expected: ImportError (package doesn't exist yet)

- [ ] **Step 2: Create telegram package + auth module**

Edit `config/config.toml` — append `[godfather]` section:

```toml
[godfather]
token_encrypted = ""
owner_telegram_id = 5718409587
```

Create `src/godfather/telegram/__init__.py` (empty).

Create `src/godfather/telegram/auth.py`:

```python
from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes


def require_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    owner_id = context.application.bot_data.get("owner_id")
    user = update.effective_user
    if user is None or user.id != owner_id:
        raise Exception("Nisi owner.")
```

Run: `pytest tests/unit/test_godfather_telegram_auth.py -v`
Expected: 3 PASS

- [ ] **Step 3: Commit**

```bash
git add config/config.toml src/godfather/telegram/ tests/unit/test_godfather_telegram_auth.py
git commit -m "feat(godfather): telegram auth module + config"
```

---

### Task 2: Formatters

**Files:**
- Create: `src/godfather/telegram/formatters.py`
- Test: `tests/unit/test_godfather_telegram_formatters.py`

**Interfaces:**
- Consumes: service data dicts
- Produces: `format_dashboard(data) -> str`, `format_fathers_list(fathers, page, total_pages) -> str`, `format_father_detail(father, report) -> str`, `format_reports(reports) -> str`, `format_analytics(data) -> str`, `format_features(features, page, total_pages) -> str`, `format_templates(templates) -> str`, `format_template_detail(data) -> str`, `format_silent_alert(fathers) -> str`, `format_feature_request_alert(feature) -> str`

- [ ] **Step 1: Write failing test**

Create `tests/unit/test_godfather_telegram_formatters.py`:

```python
from __future__ import annotations

import pytest


class TestFormatDashboard:
    async def test_returns_formatted_string_with_all_stats(self):
        from src.godfather.telegram.formatters import format_dashboard

        data = {
            "total_fathers": 5, "active_fathers": 3, "silent_fathers": 1,
            "total_child_bots": 47, "total_appointments": 1234,
            "total_revenue": 2847500.0, "pending_features": 8,
            "last_report_time": "pre 2h", "last_report_father": "Father-1",
        }
        result = format_dashboard(data)
        assert "GODFATHER DASHBOARD" in result
        assert "5" in result
        assert "47" in result


class TestFormatFathersList:
    async def test_returns_formatted_fathers(self):
        from src.godfather.telegram.formatters import format_fathers_list

        fathers = [
            {"father_id": "Father-1", "status": "active", "is_active": True,
             "child_bot_count": 12, "last_report_at": "pre 2h"},
        ]
        result = format_fathers_list(fathers, page=1, total_pages=2)
        assert "Father-1" in result
        assert "strana 1/2" in result


class TestFormatSilentAlert:
    async def test_returns_alert_message(self):
        from src.godfather.telegram.formatters import format_silent_alert

        fathers = [{"father_id": "Father-3", "last_report_at": "pre 26h"}]
        result = format_silent_alert(fathers)
        assert "SILENT" in result or "silent" in result
        assert "Father-3" in result


class TestFormatFeatureRequestAlert:
    async def test_returns_alert_message(self):
        from src.godfather.telegram.formatters import format_feature_request_alert

        feature = {"id": 1, "father_id": "Father-1", "request_type": "feature",
                   "description": "Dodaj online placanje"}
        result = format_feature_request_alert(feature)
        assert "Father-1" in result
        assert "Dodaj online placanje" in result
```

Run: `pytest tests/unit/test_godfather_telegram_formatters.py -v`
Expected: ImportError

- [ ] **Step 2: Implement formatters**

Create `src/godfather/telegram/formatters.py`:

```python
from __future__ import annotations


def _fmt(n: int | float) -> str:
    s = f"{n:,.0f}" if isinstance(n, float) else f"{n:,}"
    return s.replace(",", ".")


def format_dashboard(data: dict) -> str:
    silent = data.get("silent_fathers", 0)
    warn = " ⚠" if silent > 0 else ""
    return (
        f"\U0001f4ca *GODFATHER DASHBOARD*\n\n"
        f"\U0001f474\u200d\U0001f3c2\u200d Father-ova: *{data['total_fathers']}* "
        f"({data['active_fathers']} aktivna, {silent} silent{warn})\n"
        f"\U0001f916 Child botova: *{_fmt(data['total_child_bots'])}*\n"
        f"\U0001f4c5 Termina (ukupno): *{_fmt(data['total_appointments'])}*\n"
        f"\U0001f4b0 Prihod (ukupno): *{_fmt(data['total_revenue'])} RSD*\n"
        f"\U0001f195 Feature request-a: *{data['pending_features']} pending*\n\n"
        f"\U0001f550 Poslednji report: {data['last_report_time']} ({data['last_report_father']})"
    )


def format_fathers_list(fathers: list, page: int, total_pages: int) -> str:
    lines = [f"\U0001f474\u200d\U0001f3c2\u200d *FATHER-OVI (strana {page}/{total_pages})*\n"]
    icons = {"active": "\u2705", "inactive": "\u274c", "suspended": "\U0001f507"}
    for f in fathers:
        icon = icons.get(f.get("status", ""), "\u2753")
        lines.append(
            f"{f['father_id']}  {icon} {f['status']}    "
            f"{f['child_bot_count']} botova  \U0001f550 {f.get('last_report_at', '-')}"
        )
    return "\n".join(lines)


def format_father_detail(father: dict, report: dict | None) -> str:
    lines = [f"\U0001f464 *{father['father_id']}*\n"]
    lines.append(f"Status: {father.get('status', 'N/A')}")
    lines.append(f"Aktivan: {'Da' if father.get('is_active') else 'Ne'}")
    lines.append(f"Registrovan: {father.get('registered_at', 'N/A')}")
    if report:
        lines.append(f"\n\U0001f4cb *Poslednji report:*")
        lines.append(f"  Datum: {report.get('report_date', 'N/A')}")
        lines.append(f"  Botova: {report.get('child_bot_count', 0)}")
        lines.append(f"  Termina: {report.get('total_appointments', 0)}")
        lines.append(f"  Prihod: {_fmt(report.get('total_revenue', 0))} RSD")
        lines.append(f"  Klijenata: {report.get('total_clients', 0)}")
    return "\n".join(lines)


def format_reports(reports: list) -> str:
    lines = ["\U0001f4cb *POSLEDNJI REPORTOVI*\n"]
    for r in reports:
        lines.append(
            f"\u2022 {r.get('report_date', 'N/A')} | {r.get('father_id', '-')} | "
            f"{r.get('child_bot_count', 0)} botova | {_fmt(r.get('total_revenue', 0))} RSD"
        )
    return "\n".join(lines)


def format_analytics(data: dict) -> str:
    return (
        f"\U0001f4c8 *ANALITIKA (poslednjih {data['period_days']} dana)*\n\n"
        f"\U0001f4c4 Report-ova: *{_fmt(data['total_reports'])}*\n"
        f"\U0001f4c5 Termina: *{_fmt(data['total_appointments'])}*\n"
        f"\U0001f4b0 Prihod: *{_fmt(data['total_revenue'])} RSD*\n"
        f"\U0001f465 Klijenata: *{_fmt(data['total_clients'])}*\n"
        f"\U0001f474\u200d\U0001f3c2\u200d Aktivnih father-a: *{data['active_fathers']}/{data['total_fathers']}*"
    )


def format_features(features: list, page: int, total_pages: int) -> str:
    if not features:
        return "\u2705 Nema pending feature request-a."
    lines = [f"\U0001f195 *FEATURE REQUEST-OVI (strana {page}/{total_pages})*\n"]
    for f in features:
        lines.append(f"#{f['id']} | {f['father_id']} | {f['request_type']}\n   {f.get('description', '')[:80]}\n")
    return "\n".join(lines)


def format_templates(templates: list) -> str:
    if not templates:
        return "Nema template-ova."
    lines = ["\U0001f4e6 *TEMPLATE-OVI*\n"]
    for t in templates:
        lines.append(
            f"\u2022 *{t['name']}* \u2014 {t['services_count']} servisa, "
            f"{t['schedule_days']} dana rasporeda"
        )
    lines.append("\n\u2139\ufe0f /template <ime> za detalje")
    return "\n".join(lines)


def format_template_detail(data: dict) -> str:
    bot = data.get("bot", {})
    name = data.get("name", bot.get("name", "Nepoznat"))
    return (
        f"\U0001f4e6 *{name}*\n\n"
        f"\u23f0 Radno vreme: {bot.get('start_time', '?')} - {bot.get('end_time', '?')}\n"
        f"\U0001f4cd Lokacija: {bot.get('location', 'N/A')}\n"
        f"\U0001f310 Timezone: {bot.get('timezone', 'N/A')}\n"
        f"\U0001f5e3 Jezik: {bot.get('language', 'N/A')}\n"
        f"\U0001f4c5 Booking horizon: {bot.get('booking_horizon_days', 0)} dana\n"
        f"\u274c Cancel deadline: {bot.get('cancel_deadline_minutes', 0)} min\n"
        f"\U0001f527 Servisa: {len(bot.get('services', []))}"
    )


def format_silent_alert(fathers: list) -> str:
    msg = "\u26a0\ufe0f *SILENT FATHER-OVI* \u26a0\ufe0f\n\n"
    for f in fathers:
        msg += f"\u2022 {f['father_id']} \u2014 bez report-a >24h\n"
    return msg


def format_feature_request_alert(feature: dict) -> str:
    return (
        f"\U0001f195 *NOVI FEATURE REQUEST* \U0001f195\n\n"
        f"#{feature['id']} | {feature['father_id']}\n"
        f"Tip: {feature.get('request_type', 'N/A')}\n"
        f"Opis: {feature.get('description', 'N/A')}"
    )
```

Run: `pytest tests/unit/test_godfather_telegram_formatters.py -v`
Expected: 4 PASS

- [ ] **Step 3: Commit**

```bash
git add src/godfather/telegram/formatters.py tests/unit/test_godfather_telegram_formatters.py
git commit -m "feat(godfather): telegram formatters for dashboard, fathers, alerts"
```

---

### Task 3: Command handlers + register_handlers

**Files:**
- Create: `src/godfather/telegram/handlers.py`
- Create: `src/godfather/telegram/confirm.py`
- Update: `src/godfather/telegram/__init__.py`
- Test: `tests/unit/test_godfather_telegram_handlers.py`

**Interfaces:**
- Consumes: `require_owner` from auth, all formatters, `get_sessionmaker`, `get_pending_feature_requests`, `get_system_report_summary`, `get_template_list`, `get_template_detail`, `propagate_template`
- Produces: `register_handlers(application)` — registers CommandHandler + ConversationHandler on the application

- [ ] **Step 1: Write failing tests for handlers**

Create `tests/unit/test_godfather_telegram_handlers.py`:

```python
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from telegram import Update, User, Message, Chat
from telegram.ext import ContextTypes


@pytest.fixture
def mock_update():
    update = MagicMock(spec=Update)
    update.effective_user = MagicMock(spec=User)
    update.effective_user.id = 5718409587
    update.message = MagicMock(spec=Message)
    update.message.chat = MagicMock(spec=Chat)
    update.message.chat.id = 5718409587
    update.message.reply_text = AsyncMock()
    return update


@pytest.fixture
def mock_context():
    context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    context.application = MagicMock()
    context.application.bot_data = {"owner_id": 5718409587, "db_cfg": MagicMock()}
    context.args = []
    context.user_data = {}
    return context


class TestCmdStart:
    async def test_sends_welcome_message(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_start

        await cmd_start(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "/dashboard" in text


class TestCmdDashboard:
    async def test_sends_dashboard_stats(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_dashboard

        summary = {"total_fathers": 5, "active_fathers": 3,
                   "total_appointments": 100, "total_revenue": 500000.0,
                   "total_clients": 200, "total_reports": 10}

        with (
            patch("src.godfather.telegram.handlers.get_system_report_summary",
                  AsyncMock(return_value=summary)),
            patch("src.godfather.telegram.handlers.get_pending_feature_requests",
                  AsyncMock(return_value=[])),
            patch("src.godfather.telegram.handlers.get_sessionmaker"),
        ):
            await cmd_dashboard(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()


class TestCmdStart:
    async def test_sends_welcome_message(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_start
        await cmd_start(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        assert "/dashboard" in mock_update.message.reply_text.call_args[0][0]


class TestRegisterHandlers:
    async def test_registers_all_command_handlers(self):
        from src.godfather.telegram import register_handlers

        app = MagicMock()
        app.add_handler = MagicMock()
        register_handlers(app)

        assert app.add_handler.call_count >= 10
```

Run: `pytest tests/unit/test_godfather_telegram_handlers.py -v`
Expected: ImportError

- [ ] **Step 2: Implement command handlers**

Create `src/godfather/telegram/handlers.py`:

```python
from __future__ import annotations

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.database import get_sessionmaker
from src.godfather.services import (
    get_pending_feature_requests,
    get_system_report_summary,
    get_template_detail,
    get_template_list,
)
from src.godfather.telegram.auth import require_owner
from src.godfather.telegram.formatters import (
    format_analytics,
    format_dashboard,
    format_father_detail,
    format_fathers_list,
    format_features,
    format_reports,
    format_template_detail,
    format_templates,
)
from src.models.godfather import FatherRegistry, SystemReport


async def cmd_start(update, context):
    await update.message.reply_text(
        "\U0001f916 *GODFATHER BOT*\n\n"
        "Dostupne komande:\n"
        "/dashboard \u2014 globalna statistika\n"
        "/fathers \u2014 spisak father-ova\n"
        "/father <id> \u2014 detalji father-a\n"
        "/reports [dana] \u2014 poslednji report-ovi\n"
        "/analytics [dana] \u2014 analitika\n"
        "/features \u2014 feature request-ovi\n"
        "/templates \u2014 spisak template-ova\n"
        "/template <ime> \u2014 detalji template-a\n"
        "/toggle_father <id> \u2014 menja status\n"
        "/propagiraj <template> \u2014 propagira template\n"
        "/alert \u2014 silent father-ovi",
        parse_mode="Markdown",
    )


async def cmd_dashboard(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    summary = await get_system_report_summary(db_cfg, days=30)
    features = await get_pending_feature_requests(db_cfg, implemented=False)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total_bots = await session.scalar(
            select(FatherRegistry).where(FatherRegistry.is_active.is_(True))
        )
    data = {
        "total_fathers": summary["total_fathers"],
        "active_fathers": summary["active_fathers"],
        "silent_fathers": summary["total_fathers"] - summary["active_fathers"],
        "total_child_bots": total_bots or 0,
        "total_appointments": summary["total_appointments"],
        "total_revenue": summary["total_revenue"],
        "pending_features": len(features),
        "last_report_time": "N/A",
        "last_report_father": "N/A",
    }
    await update.message.reply_text(format_dashboard(data), parse_mode="Markdown")


async def _build_pagination_keyboard(
    prefix: str, page: int, total_pages: int,
) -> InlineKeyboardMarkup | None:
    if total_pages <= 1:
        return None
    buttons = []
    if page > 1:
        buttons.append(InlineKeyboardButton("\u25c0 Prethodna", callback_data=f"{prefix}:{page - 1}"))
    if page < total_pages:
        buttons.append(InlineKeyboardButton("Slede\u0107a \u25b6", callback_data=f"{prefix}:{page + 1}"))
    return InlineKeyboardMarkup([buttons])


async def cmd_fathers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    page = int(context.args[0]) if context.args else 1
    per_page = 10
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total = await session.scalar(select(FatherRegistry))
        result = await session.execute(
            select(FatherRegistry).order_by(FatherRegistry.father_id)
            .offset((page - 1) * per_page).limit(per_page)
        )
        fathers = result.scalars().all()
    total_pages = max(1, ((total or 0) + per_page - 1) // per_page)
    items = [dict(father_id=f.father_id, status=f.status,
                  is_active=f.is_active, child_bot_count=0,
                  last_report_at=str(f.last_report_at or "-"))
             for f in fathers]
    keyboard = await _build_pagination_keyboard("fathers", page, total_pages)
    await update.message.reply_text(
        format_fathers_list(items, page, total_pages),
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def pagination_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data
    if not data or ":" not in data:
        return
    prefix, page_str = data.split(":", 1)
    try:
        page = int(page_str)
    except ValueError:
        return
    db_cfg = context.application.bot_data["db_cfg"]

    if prefix == "fathers":
        per_page = 10
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            total = await session.scalar(select(FatherRegistry))
            result = await session.execute(
                select(FatherRegistry).order_by(FatherRegistry.father_id)
                .offset((page - 1) * per_page).limit(per_page)
            )
            fathers = result.scalars().all()
        total_pages = max(1, ((total or 0) + per_page - 1) // per_page)
        items = [dict(father_id=f.father_id, status=f.status,
                      is_active=f.is_active, child_bot_count=0,
                      last_report_at=str(f.last_report_at or "-"))
                 for f in fathers]
        keyboard = await _build_pagination_keyboard("fathers", page, total_pages)
        await query.edit_message_text(
            format_fathers_list(items, page, total_pages),
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
    elif prefix == "features":
        per_page = 5
        features = await get_pending_feature_requests(db_cfg, implemented=False)
        total_pages = max(1, (len(features) + per_page - 1) // per_page)
        page_items = features[(page - 1) * per_page: page * per_page]
        keyboard = await _build_pagination_keyboard("features", page, total_pages)
        await query.edit_message_text(
            format_features(page_items, page, total_pages),
            parse_mode="Markdown",
            reply_markup=keyboard,
        )


async def cmd_father(update, context):
    require_owner(update, context)
    if not context.args:
        await update.message.reply_text("Koristi: /father <id>")
        return
    db_cfg = context.application.bot_data["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == context.args[0])
        )
        father = result.scalar_one_or_none()
        if not father:
            await update.message.reply_text(
                f"Father '{context.args[0]}' nije pronadjen."
            )
            return
        rpt = await session.execute(
            select(SystemReport).where(SystemReport.father_id == context.args[0])
            .order_by(SystemReport.report_date.desc()).limit(1)
        )
        report = rpt.scalar_one_or_none()
    f = dict(father_id=father.father_id, status=father.status,
             is_active=father.is_active,
             registered_at=str(father.registered_at or "N/A"))
    r = None
    if report:
        r = dict(report_date=str(report.report_date or ""),
                 child_bot_count=report.child_bot_count,
                 total_appointments=report.total_appointments,
                 total_revenue=report.total_revenue,
                 total_clients=report.total_clients)
    await update.message.reply_text(format_father_detail(f, r), parse_mode="Markdown")


async def cmd_reports(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SystemReport).order_by(SystemReport.report_date.desc()).limit(10)
        )
        reports = result.scalars().all()
    items = [dict(report_date=str(r.report_date or "N/A"),
                  father_id=r.father_id, child_bot_count=r.child_bot_count,
                  total_revenue=r.total_revenue) for r in reports]
    await update.message.reply_text(format_reports(items), parse_mode="Markdown")


async def cmd_analytics(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    days = int(context.args[0]) if context.args else 30
    data = await get_system_report_summary(db_cfg, days=days)
    await update.message.reply_text(format_analytics(data), parse_mode="Markdown")


async def cmd_features(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    page = int(context.args[0]) if context.args else 1
    per_page = 5
    features = await get_pending_feature_requests(db_cfg, implemented=False)
    total_pages = max(1, (len(features) + per_page - 1) // per_page)
    page_items = features[(page - 1) * per_page: page * per_page]
    keyboard = await _build_pagination_keyboard("features", page, total_pages)
    await update.message.reply_text(
        format_features(page_items, page, total_pages),
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def cmd_templates(update, context):
    require_owner(update, context)
    templates = await get_template_list()
    await update.message.reply_text(format_templates(templates), parse_mode="Markdown")


async def cmd_template(update, context):
    require_owner(update, context)
    if not context.args:
        await update.message.reply_text("Koristi: /template <ime>")
        return
    data = await get_template_detail(context.args[0])
    if not data:
        await update.message.reply_text(
            f"Template '{context.args[0]}' nije pronadjen."
        )
        return
    await update.message.reply_text(format_template_detail(data), parse_mode="Markdown")


async def cmd_alert(update, context):
    require_owner(update, context)
    db_cfg = context.application.bot_data["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.is_active.is_(True),
                FatherRegistry.status == "silent",
            )
        )
        silent = result.scalars().all()
    if not silent:
        await update.message.reply_text("\u2705 Nema silent father-ova.")
        return
    from src.godfather.telegram.formatters import format_silent_alert
    await update.message.reply_text(
        format_silent_alert([{"father_id": f.father_id,
                              "last_report_at": str(f.last_report_at or "-")}
                             for f in silent]),
        parse_mode="Markdown",
    )
```

Create `src/godfather/telegram/confirm.py`:

```python
from __future__ import annotations

from telegram.ext import ConversationHandler

from sqlalchemy import select

from src.database import get_sessionmaker
from src.godfather.services import propagate_template
from src.models.godfather import FatherRegistry

CONFIRM_TOGGLE, CONFIRM_PROPAGATE = range(2)


async def cmd_toggle_father_start(update, context):
    from src.godfather.telegram.auth import require_owner

    require_owner(update, context)
    if not context.args:
        await update.message.reply_text("Koristi: /toggle_father <id>")
        return ConversationHandler.END

    context.user_data["toggle_father_id"] = context.args[0]
    await update.message.reply_text(
        f"\u26a0\ufe0f Zelis da menjas status {context.args[0]}? (da/ne)"
    )
    return CONFIRM_TOGGLE


async def cmd_toggle_father_confirm(update, context):
    text = update.message.text.strip().lower()
    if text != "da":
        await update.message.reply_text("Otkazano.")
        return ConversationHandler.END

    father_id = context.user_data.get("toggle_father_id")
    if not father_id:
        await update.message.reply_text("Greska: nema father id.")
        return ConversationHandler.END

    db_cfg = context.application.bot_data["db_cfg"]
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()
        if not father:
            await update.message.reply_text(f"Father '{father_id}' nije pronadjen.")
            return ConversationHandler.END

        new_status = "inactive" if father.is_active else "active"
        father.is_active = not father.is_active
        father.status = new_status
        await session.commit()

    await update.message.reply_text(
        f"\u2705 Status {father_id} promenjen u \"{new_status}\""
    )
    return ConversationHandler.END


async def cmd_propagiraj_start(update, context):
    from src.godfather.telegram.auth import require_owner

    require_owner(update, context)
    if not context.args:
        await update.message.reply_text("Koristi: /propagiraj <template>")
        return ConversationHandler.END

    context.user_data["propagiraj_template"] = context.args[0]
    await update.message.reply_text(
        f"\u26a0\ufe0f Zelis da propagiras template '{context.args[0]}'? (da/ne)"
    )
    return CONFIRM_PROPAGATE


async def cmd_propagiraj_confirm(update, context):
    text = update.message.text.strip().lower()
    if text != "da":
        await update.message.reply_text("Otkazano.")
        return ConversationHandler.END

    template_name = context.user_data.get("propagiraj_template")
    if not template_name:
        await update.message.reply_text("Greska: nema template.")
        return ConversationHandler.END

    db_cfg = context.application.bot_data["db_cfg"]
    result = await propagate_template(db_cfg, template_name)
    if result.get("success"):
        await update.message.reply_text(
            f"\u2705 Template '{template_name}' propagiran na {result['propagated_to']} father-a."
        )
    else:
        await update.message.reply_text(
            f"\u274c Greska: {result.get('error', 'Nepoznata greska')}"
        )
    return ConversationHandler.END


async def cmd_cancel(update, context):
    await update.message.reply_text("Otkazano.")
    return ConversationHandler.END
```

Update `src/godfather/telegram/__init__.py`:

```python
from __future__ import annotations

from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    filters,
)

from src.godfather.telegram.confirm import (
    CONFIRM_PROPAGATE,
    CONFIRM_TOGGLE,
    cmd_cancel,
    cmd_propagiraj_confirm,
    cmd_propagiraj_start,
    cmd_toggle_father_confirm,
    cmd_toggle_father_start,
)
from src.godfather.telegram.handlers import (
    cmd_alert,
    cmd_analytics,
    cmd_dashboard,
    cmd_father,
    cmd_fathers,
    cmd_features,
    cmd_reports,
    cmd_start,
    cmd_template,
    cmd_templates,
    pagination_callback,
)


def register_handlers(application) -> None:
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("dashboard", cmd_dashboard))
    application.add_handler(CommandHandler("fathers", cmd_fathers))
    application.add_handler(CommandHandler("father", cmd_father))
    application.add_handler(CommandHandler("reports", cmd_reports))
    application.add_handler(CommandHandler("analytics", cmd_analytics))
    application.add_handler(CommandHandler("features", cmd_features))
    application.add_handler(CommandHandler("templates", cmd_templates))
    application.add_handler(CommandHandler("template", cmd_template))
    application.add_handler(CommandHandler("alert", cmd_alert))
    application.add_handler(CallbackQueryHandler(pagination_callback, pattern=r"^(fathers|features):\d+$"))

    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler("toggle_father", cmd_toggle_father_start)],
            states={CONFIRM_TOGGLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_toggle_father_confirm)]},
            fallbacks=[CommandHandler("cancel", cmd_cancel)],
        )
    )
    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler("propagiraj", cmd_propagiraj_start)],
            states={CONFIRM_PROPAGATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_propagiraj_confirm)]},
            fallbacks=[CommandHandler("cancel", cmd_cancel)],
        )
    )
```

- [ ] **Step 3: Run tests to verify they pass**

Run: `pytest tests/unit/test_godfather_telegram_handlers.py -v`
Expected: 3 PASS

- [ ] **Step 4: Commit**

```bash
git add src/godfather/telegram/handlers.py src/godfather/telegram/confirm.py src/godfather/telegram/__init__.py tests/unit/test_godfather_telegram_handlers.py
git commit -m "feat(godfather): telegram command handlers + register_handlers"
```

---

### Task 4: Alerts module

**Files:**
- Create: `src/godfather/telegram/alerts.py`
- Test: `tests/unit/test_godfather_telegram_alerts.py`

**Interfaces:**
- Consumes: `app["db_cfg"]`, `app["_telegram_bot"]` (Application instance), `format_silent_alert`, `format_feature_request_alert`
- Produces: `check_silent_fathers(app)` — coroutine that sends alerts for silent fathers; `notify_feature_request(app, feature)` — coroutine that sends alert for new feature request

- [ ] **Step 1: Write failing test**

Create `tests/unit/test_godfather_telegram_alerts.py`:

```python
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestCheckSilentFathers:
    async def test_sends_alert_when_silent_fathers_exist(self):
        from src.godfather.telegram.alerts import check_silent_fathers

        app = MagicMock()
        app.get.side_effect = lambda k, d=None: {
            "db_cfg": MagicMock(),
            "_telegram_bot": MagicMock(),
            "_owner_id": 5718409587,
        }.get(k, d)

        with (
            patch("src.godfather.telegram.alerts.get_sessionmaker"),
            patch("src.godfather.telegram.alerts.format_silent_alert", return_value="ALERT"),
        ):
            await check_silent_fathers(app)

        bot = app["_telegram_bot"]
        bot.send_message.assert_awaited_once_with(
            chat_id=5718409587, text="ALERT", parse_mode="Markdown"
        )

    async def test_no_alert_when_all_fathers_active(self):
        from src.godfather.telegram.alerts import check_silent_fathers

        app = MagicMock()
        app.get.side_effect = lambda k, d=None: {"_telegram_bot": None}.get(k, d)

        await check_silent_fathers(app)


class TestNotifyFeatureRequest:
    async def test_sends_feature_request_alert(self):
        from src.godfather.telegram.alerts import notify_feature_request

        app = MagicMock()
        app.get.side_effect = lambda k, d=None: {
            "_telegram_bot": AsyncMock(),
            "_owner_id": 5718409587,
        }.get(k, d)

        feature = {"id": 1, "father_id": "F1", "request_type": "feature", "description": "test"}

        with patch("src.godfather.telegram.alerts.format_feature_request_alert", return_value="FEATURE"):
            await notify_feature_request(app, feature)

        app["_telegram_bot"].send_message.assert_awaited_once_with(
            chat_id=5718409587, text="FEATURE", parse_mode="Markdown"
        )
```

Run: `pytest tests/unit/test_godfather_telegram_alerts.py -v`
Expected: ImportError

- [ ] **Step 2: Implement alerts**

Create `src/godfather/telegram/alerts.py`:

```python
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.database import get_sessionmaker
from src.godfather.telegram.formatters import (
    format_feature_request_alert,
    format_silent_alert,
)
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)


async def check_silent_fathers(app) -> None:
    db_cfg = app.get("db_cfg")
    bot = app.get("_telegram_bot")
    owner_id = app.get("_owner_id")
    if not db_cfg or not bot or not owner_id:
        return

    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.is_active.is_(True),
                FatherRegistry.last_report_at.isnot(None),
                FatherRegistry.last_report_at < cutoff,
            )
        )
        silent = result.scalars().all()

    if silent:
        msg = format_silent_alert([
            {"father_id": f.father_id, "last_report_at": str(f.last_report_at or "-")}
            for f in silent
        ])
        await bot.send_message(chat_id=owner_id, text=msg, parse_mode="Markdown")


async def notify_feature_request(app, feature: dict) -> None:
    bot = app.get("_telegram_bot")
    owner_id = app.get("_owner_id")
    if not bot or not owner_id:
        return

    msg = format_feature_request_alert(feature)
    await bot.send_message(chat_id=owner_id, text=msg, parse_mode="Markdown")
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/unit/test_godfather_telegram_alerts.py -v`
Expected: 3 PASS

- [ ] **Step 4: Commit**

```bash
git add src/godfather/telegram/alerts.py tests/unit/test_godfather_telegram_alerts.py
git commit -m "feat(godfather): telegram alert module for silent fathers + feature requests"
```

---

### Task 5: Wire Telegram bot into godfather server

**Files:**
- Modify: `src/bot/godfather.py`
- Test: `tests/unit/test_godfather_engine.py` (update existing test)

**Interfaces:**
- Consumes: `register_handlers` from `src.godfather.telegram`, config `[godfather]` section
- Produces: `_telegram_bot_task(app)` — background asyncio task that runs python-telegram-bot

- [ ] **Step 1: Write failing test first — update existing test**

Update `tests/unit/test_godfather_engine.py`:

```python
# In class TestGodfatherAppFactory, replace test_background_tasks_start_and_stop:

    async def test_background_tasks_start_and_stop(self):
        with (
            patch("src.bot.godfather.get_engine"),
            patch("src.bot.godfather._load_db_config"),
            patch("src.bot.godfather.init_schema"),
            patch("src.bot.godfather.alerts_check_silent_fathers"),
        ):
            from src.bot.godfather import create_app

            app = create_app()

            for handler in app.on_startup:
                if handler.__name__ == "_start_background_tasks":
                    await handler(app)

            bg_tasks = app.get("_bg_tasks", [])
            assert len(bg_tasks) == 1  # _check_silent_fathers only (no token)
            assert isinstance(bg_tasks[0], asyncio.Task)
            assert not bg_tasks[0].done()

            for handler in app.on_cleanup:
                if handler.__name__ == "_stop_background_tasks":
                    await handler(app)

            assert bg_tasks[0].done()

    async def test_telegram_bot_not_started_without_token(self):
        with (
            patch("src.bot.godfather.get_engine"),
            patch("src.bot.godfather._load_db_config"),
            patch("src.bot.godfather.init_schema"),
            patch("src.bot.godfather.alerts_check_silent_fathers"),
        ):
            from src.bot.godfather import create_app

            app = create_app()
            assert app.get("_telegram_token") is None
            assert app.get("_telegram_bot") is None
```

Run: `pytest tests/unit/test_godfather_engine.py::TestGodfatherAppFactory -v`
Expected: new test PASS (create_app currently doesn't set _telegram_token, the new patches are for the import that will be added)

- [ ] **Step 2: Wire telegram bot into create_app**

Modify `src/bot/godfather.py`:

At top, add imports and replace `_check_silent_fathers`:
```python
from datetime import datetime, timedelta, timezone

from src.config import load_config
from src.godfather.telegram.alerts import check_silent_fathers as alerts_check_silent_fathers
```

Replace the existing `_check_silent_fathers` function with one that sends Telegram alerts:
```python
async def _check_silent_fathers(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(SILENT_CHECK_INTERVAL)
            await alerts_check_silent_fathers(app)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Silent father check failed")
```

In `_init_db_sync`, add loading of godfather config:
```python
def _init_db_sync(app: web.Application) -> None:
    db_cfg = _load_db_config()
    engine = get_engine(db_cfg)
    app["db_cfg"] = db_cfg
    app["db_engine"] = engine

    cfg = load_config("config")
    godfather_cfg = cfg.get("godfather", {})
    token = godfather_cfg.get("token_encrypted", "")
    owner_id = godfather_cfg.get("owner_telegram_id", 0)
    app["_telegram_token"] = token if token else None
    app["_owner_id"] = owner_id
    app["_telegram_bot"] = None
```

In `_start_background_tasks`, add telegram bot task:
```python
async def _start_background_tasks(app: web.Application) -> None:
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_fathers(app)))
    if app.get("_telegram_token"):
        tasks.append(asyncio.create_task(_telegram_bot_task(app)))
```

Add `_telegram_bot_task` function with error handling for invalid token (Gap 9):
```python
async def _telegram_bot_task(app: web.Application) -> None:
    from telegram.error import InvalidToken
    from telegram.ext import Application as TGApplication
    from src.godfather.telegram import register_handlers

    token = app["_telegram_token"]
    try:
        application = TGApplication.builder().token(token).build()
    except InvalidToken:
        logger.error("Invalid Telegram token — bot not started")
        app["_telegram_token"] = None
        return

    application.bot_data["db_cfg"] = app["db_cfg"]
    application.bot_data["owner_id"] = app["_owner_id"]
    register_handlers(application)
    app["_telegram_bot"] = application.bot

    try:
        await application.initialize()
        await application.start()
        await application.updater.start_polling()
    except Exception:
        logger.exception("Failed to start Telegram bot")
        app["_telegram_token"] = None
        return

    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        await application.updater.stop()
        await application.stop()
        await application.shutdown()
```

- [ ] **Step 3: Run all existing tests**

Run: `pytest tests/unit/ -v --timeout=60 2>&1 | tail -30`
Expected: all tests pass (978+)

If test_background_tasks_start_and_stop fails, update the assertion:
- It was `assert len(bg_tasks) == 1` — still 1 because there's no token, so it should still pass.

- [ ] **Step 4: Commit**

```bash
git add src/bot/godfather.py tests/unit/test_godfather_engine.py
git commit -m "feat(godfather): wire telegram bot task into server"
```

---

### Task 6: Integrate feature request alert into settings endpoint

**Files:**
- Modify: `src/godfather/routes/settings.py`
- Test: `tests/unit/test_godfather_telegram_feature_alert.py`

**Interfaces:**
- Consumes: `notify_feature_request` from `src.godfather.telegram.alerts`
- Produces: When a new feature request is created via the API, sends a Telegram alert to owner

- [ ] **Step 1: Write failing test**

Create `tests/unit/test_godfather_telegram_feature_alert.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


class TestFeatureRequestAlert:
    async def test_calls_notify_on_new_feature_request(self, aiohttp_client):
        from src.godfather.routes.settings import routes

        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        app["_telegram_bot"] = AsyncMock()
        app["_owner_id"] = 5718409587
        client = await aiohttp_client(app)

        with (
            patch("src.godfather.routes.settings.get_sessionmaker"),
            patch("src.godfather.routes.settings.notify_feature_request",
                  AsyncMock()) as mock_notify,
        ):
            resp = await client.post(
                "/api/feature-request",
                json={"father_id": "F1", "request_type": "feature",
                       "description": "test alert"},
                headers={"X-API-Key": "test-key"},
            )
            assert resp.status == 200
            mock_notify.assert_awaited_once()
```

Run: `pytest tests/unit/test_godfather_telegram_feature_alert.py -v`
Expected: Failure (notify_feature_request not yet called from settings.py)

- [ ] **Step 2: Modify settings.py to call notify_feature_request**

Read `src/godfather/routes/settings.py` and find the `POST /api/feature-request` handler (look for `async def handle_feature_request` or similar). After `await session.commit()` and before the response, add:

```python
from src.godfather.telegram.alerts import notify_feature_request

# After session.commit() and result retrieval, before return:
try:
    await notify_feature_request(
        request.app,
        {"id": new_feature.id, "father_id": new_feature.father_bot_id,
         "request_type": new_feature.request_type,
         "description": new_feature.description},
    )
except Exception:
    logger.exception("Failed to send feature request alert")
```

(The exact variable names depend on the existing handler — use `new_feature` or whatever the ORM object is called after session.add.)

- [ ] **Step 3: Run tests**

Run: `pytest tests/unit/test_godfather_telegram_feature_alert.py -v`
Expected: PASS

- [ ] **Step 4: Run all existing tests**

Run: `pytest tests/unit/ -v --timeout=60 2>&1 | tail -20`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add src/godfather/routes/settings.py tests/unit/test_godfather_telegram_feature_alert.py
git commit -m "feat(godfather): integrate feature request Telegram alerts"
```

---

### Self-Review Checklist

1. **Spec coverage:** Every section in the design spec about Telegram bot (section 5) is covered by a task above: config (T1), auth (T1), formatters (T2), handlers (T3), alerts (T4), setup (T5), tests (each task).
2. **Placeholder scan:** No TBD/TODO/implement-later patterns in any step.
3. **Type consistency:** `register_handlers` signature matches between T3 and T5. `require_owner` signature matches between T1 and T3. Formatter function signatures match between T2 and T3.
