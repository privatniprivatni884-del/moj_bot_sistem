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
