"""Privacy granular controls + explicit owner consent (SI-4-v2 §3.11)."""
from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA, BotRegistry, PrivacyControl

__all__ = ["grant_consent", "revoke_consent", "get_effective_privacy", "DATA_TYPES"]

DATA_TYPES = ("kb_propagation", "schedule_mining", "missing_service_detection")


def _default_opt_in() -> bool:
    return os.environ.get("CROSS_BOT_PRIVACY_DEFAULT", "false").lower() == "true"


def _get_template_for_bot(bot_id: str | None, db_cfg: DatabaseConfig) -> str | None:
    """Resolve template from BotRegistry by bot_id."""
    if bot_id is None:
        return None
    sm = get_sessionmaker(db_cfg)
    # This is a sync helper; caller must be in async context with session
    # For simplicity, we'll handle template resolution in the main functions
    return None  # placeholder


async def _audit(session, *, actor_type: str, actor_id: str, action: str,
                 bot_id: str | None, template: str | None,
                 before: dict, after: dict, reason: str | None = None) -> None:
    """Best-effort audit write; crossbot_audit ships in Task 4."""
    try:
        from src.father.selfimprove.crossbot_audit import write_audit
        await write_audit(actor_type=actor_type, actor_id=actor_id, action=action,
                          entity_type="privacy_control", bot_id=bot_id,
                          template=template, before=before, after=after,
                          reason=reason, db_cfg=None, session=session)
    except ImportError:
        pass


async def grant_consent(db_cfg: DatabaseConfig, bot_id: str | None, data_type: str,
                        changed_by: str, source: str = "telegram_command") -> PrivacyControl:
    if data_type not in DATA_TYPES:
        raise ValueError(f"unknown data_type: {data_type}")
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Resolve template from bot_id
        template = None
        if bot_id is not None:
            bot = (await session.execute(
                select(BotRegistry).where(BotRegistry.bot_id == bot_id)
            )).scalar_one_or_none()
            if bot:
                template = bot.template

        # Template-level consent if bot_id is None
        where_clause = [PrivacyControl.data_type == data_type]
        if bot_id is not None:
            where_clause.append(PrivacyControl.bot_id == bot_id)
        else:
            where_clause.append(PrivacyControl.bot_id.is_(None))
        if template is not None:
            where_clause.append(PrivacyControl.template == template)
        else:
            where_clause.append(PrivacyControl.template.is_(None))

        row = (await session.execute(
            select(PrivacyControl).where(*where_clause)
        )).scalar_one_or_none()

        before = {"owner_consent": row.owner_consent if row else False,
                  "enabled": row.enabled if row else _default_opt_in()}
        if row:
            row.owner_consent = True
            row.enabled = True
            row.consented_at = datetime.now(timezone.utc)
            row.consent_source = source
            row.consent_changed_by = changed_by
            row.updated_at = datetime.now(timezone.utc)
        else:
            row = PrivacyControl(
                bot_id=bot_id,
                template=template or "",
                data_type=data_type,
                enabled=True,
                owner_consent=True,
                consent_source=source,
                consent_changed_by=changed_by,
                consented_at=datetime.now(timezone.utc),
            )
            session.add(row)
        await session.flush()
        after = {"owner_consent": True, "enabled": True}
        await _audit(session, actor_type="owner" if source == "telegram_command" else "system",
                     actor_id=changed_by, action="consent_granted",
                     bot_id=bot_id, template=template, before=before, after=after,
                     reason=f"consent granted via {source}")
        await session.commit()
        return row


async def revoke_consent(db_cfg: DatabaseConfig, bot_id: str | None, data_type: str,
                         changed_by: str) -> PrivacyControl:
    if data_type not in DATA_TYPES:
        raise ValueError(f"unknown data_type: {data_type}")
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        template = None
        if bot_id is not None:
            bot = (await session.execute(
                select(BotRegistry).where(BotRegistry.bot_id == bot_id)
            )).scalar_one_or_none()
            if bot:
                template = bot.template

        where_clause = [PrivacyControl.data_type == data_type]
        if bot_id is not None:
            where_clause.append(PrivacyControl.bot_id == bot_id)
        else:
            where_clause.append(PrivacyControl.bot_id.is_(None))
        if template is not None:
            where_clause.append(PrivacyControl.template == template)
        else:
            where_clause.append(PrivacyControl.template.is_(None))

        row = (await session.execute(
            select(PrivacyControl).where(*where_clause)
        )).scalar_one_or_none()

        before = {"owner_consent": row.owner_consent if row else False,
                  "enabled": row.enabled if row else _default_opt_in()}
        if row:
            row.owner_consent = False
            row.enabled = False
            row.consent_changed_by = changed_by
            row.updated_at = datetime.now(timezone.utc)
            await session.flush()
        after = {"owner_consent": False, "enabled": False}
        await _audit(session, actor_type="owner", actor_id=changed_by, action="consent_revoked",
                     bot_id=bot_id, template=template, before=before, after=after,
                     reason="consent revoked")
        await session.commit()
        return row if row else PrivacyControl(bot_id=bot_id, template=template or "",
                                               data_type=data_type, enabled=False, owner_consent=False)


async def get_effective_privacy(bot_id: str, data_type: str, db_cfg: DatabaseConfig) -> bool:
    if data_type not in DATA_TYPES:
        raise ValueError(f"unknown data_type: {data_type}")
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Check bot-level consent
        bot = (await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )).scalar_one_or_none()
        if not bot:
            return _default_opt_in()

        template = bot.template

        # Bot-level privacy row
        bot_privacy = (await session.execute(
            select(PrivacyControl).where(
                PrivacyControl.bot_id == bot_id,
                PrivacyControl.template == template,
                PrivacyControl.data_type == "kb_propagation" if data_type == "kb_propagation"
                else PrivacyControl.data_type == "schedule_mining" if data_type == "schedule_mining"
                else PrivacyControl.data_type == "missing_service_detection"
            )
        )).scalar_one_or_none()

        if bot_privacy is not None:
            # Bot-level consent explicitly set
            return bot_privacy.enabled and bot_privacy.owner_consent

        # Fallback to template-level (bot_id=None)
        template_privacy = (await session.execute(
            select(PrivacyControl).where(
                PrivacyControl.bot_id.is_(None),
                PrivacyControl.template == template,
                PrivacyControl.data_type == "kb_propagation" if data_type == "kb_propagation"
                else PrivacyControl.data_type == "schedule_mining" if data_type == "schedule_mining"
                else PrivacyControl.data_type == "missing_service_detection"
            )
        )).scalar_one_or_none()

        if template_privacy is not None:
            return template_privacy.enabled and template_privacy.owner_consent

        # No explicit consent → default
        return _default_opt_in()
