from __future__ import annotations

from sqlalchemy import select
from telegram.ext import ConversationHandler

from src.database import get_sessionmaker
from src.godfather.services import propagate_template
from src.models.godfather import FatherRegistry

CONFIRM_TOGGLE, CONFIRM_PROPAGATE = range(2)
(
    ASK_CREATE_TEMPLATE,
    ASK_CREATE_BOT_ID,
    ASK_CREATE_OWNER,
    ASK_CREATE_TOKEN,
    ASK_CREATE_HOSTING,
    CONFIRM_CREATE,
    ASK_PUBLISH_BOT_ID,
    ASK_PUBLISH_TEMPLATE,
    ASK_PUBLISH_OWNER,
    ASK_PUBLISH_EMPLOYEES,
    CONFIRM_PUBLISH,
) = range(2, 13)

_KREIRAJ_KEYS = (
    "kreiraj_template",
    "kreiraj_bot_id",
    "kreiraj_owner_id",
    "kreiraj_token",
    "kreiraj_hosting",
)
_PUBLISH_KEYS = (
    "publish_bot_id",
    "publish_template",
    "publish_owner_id",
    "publish_employees",
)


def _clear_wizard_state(context, keys) -> None:
    for key in keys:
        context.user_data.pop(key, None)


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

    await update.message.reply_text(f'\u2705 Status {father_id} promenjen u "{new_status}"')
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
            f"\u2705 Template '{template_name}' propagiran na {result['propagated_to']} bot-a."
        )
    else:
        await update.message.reply_text(f"\u274c Greska: {result.get('error', 'Nepoznata greska')}")
    return ConversationHandler.END


async def cmd_cancel(update, context):
    await update.message.reply_text("Otkazano.")
    return ConversationHandler.END


async def cmd_kreiraj_bot_start(update, context):
    from src.godfather.telegram.auth import require_owner

    require_owner(update, context)
    await update.message.reply_text("Unesi naziv template-a (npr. frizer):")
    return ASK_CREATE_TEMPLATE


async def cmd_kreiraj_bot_template(update, context):
    template = update.message.text.strip()
    if not template:
        await update.message.reply_text("Template ne sme biti prazan. Unesi naziv template-a:")
        return ASK_CREATE_TEMPLATE
    context.user_data["kreiraj_template"] = template
    await update.message.reply_text("Bot ID (opciono, Enter za automatski):")
    return ASK_CREATE_BOT_ID


async def cmd_kreiraj_bot_bot_id(update, context):
    context.user_data["kreiraj_bot_id"] = update.message.text.strip()
    await update.message.reply_text("Owner Telegram ID:")
    return ASK_CREATE_OWNER


async def cmd_kreiraj_bot_owner(update, context):
    text = update.message.text.strip()
    try:
        owner_id = int(text)
    except (ValueError, TypeError):
        await update.message.reply_text("Neispravan Telegram ID. Unesi broj:")
        return ASK_CREATE_OWNER
    context.user_data["kreiraj_owner_id"] = owner_id
    await update.message.reply_text("Bot token (od @BotFather):")
    return ASK_CREATE_TOKEN


async def cmd_kreiraj_bot_token(update, context):
    context.user_data["kreiraj_token"] = update.message.text.strip()
    await update.message.reply_text("Hosting (client/self):")
    return ASK_CREATE_HOSTING


async def cmd_kreiraj_bot_hosting(update, context):
    context.user_data["kreiraj_hosting"] = update.message.text.strip() or "client"
    template = context.user_data.get("kreiraj_template", "?")
    await update.message.reply_text(
        f"Potvrda kreiranja bota:\n"
        f"Template: {template}\n"
        f"Bot ID: {context.user_data.get('kreiraj_bot_id') or '(automatski)'}\n"
        f"Owner: {context.user_data.get('kreiraj_owner_id')}\n"
        f"Hosting: {context.user_data.get('kreiraj_hosting')}\n"
        "Potvrdi sa 'da' ili otkazi sa /otkazi"
    )
    return CONFIRM_CREATE


async def cmd_kreiraj_bot_confirm(update, context):
    text = update.message.text.strip().lower()
    if text != "da":
        await update.message.reply_text("Otkazano.")
        _clear_wizard_state(context, _KREIRAJ_KEYS)
        return ConversationHandler.END

    template = context.user_data.get("kreiraj_template")
    owner_id = context.user_data.get("kreiraj_owner_id")
    token = context.user_data.get("kreiraj_token")
    if not template or owner_id is None or not token:
        await update.message.reply_text("Greska: nedostaju podaci.")
        _clear_wizard_state(context, _KREIRAJ_KEYS)
        return ConversationHandler.END

    from src.services.bot_publisher import create_bot, generate_bot_id

    bot_id = context.user_data.get("kreiraj_bot_id") or generate_bot_id(template)
    hosting = context.user_data.get("kreiraj_hosting") or "client"
    db_cfg = context.application.bot_data["db_cfg"]
    try:
        result = await create_bot(bot_id, token, owner_id, template, hosting, db_cfg=db_cfg)
    except FileNotFoundError:
        await update.message.reply_text(
            f"\u274c Greška pri kreiranju bota: template '{template}' nije pronadjen."
        )
        _clear_wizard_state(context, _KREIRAJ_KEYS)
        return ConversationHandler.END
    except Exception:
        await update.message.reply_text(
            "\u274c Greška pri kreiranju bota: nepoznata greška, pokušajte ponovo."
        )
        _clear_wizard_state(context, _KREIRAJ_KEYS)
        return ConversationHandler.END
    if result.get("success"):
        await update.message.reply_text(
            f"\u2705 Bot '{bot_id}' kreiran.\nConfig: {result.get('config_path', 'N/A')}"
        )
    else:
        error = result.get("error", "Nepoznata greska")
        code = result.get("code")
        prefix = f"Greska ({code}): " if code else "Greska: "
        await update.message.reply_text(f"\u274c {prefix}{error}")
    _clear_wizard_state(context, _KREIRAJ_KEYS)
    return ConversationHandler.END


async def cmd_publikuj_profil_start(update, context):
    from src.godfather.telegram.auth import require_owner

    require_owner(update, context)
    await update.message.reply_text("Unesi bot ID:")
    return ASK_PUBLISH_BOT_ID


async def cmd_publikuj_profil_bot_id(update, context):
    bot_id = update.message.text.strip()
    if not bot_id:
        await update.message.reply_text("Bot ID ne sme biti prazan. Unesi bot ID:")
        return ASK_PUBLISH_BOT_ID
    context.user_data["publish_bot_id"] = bot_id
    await update.message.reply_text("Unesi template (npr. frizer):")
    return ASK_PUBLISH_TEMPLATE


async def cmd_publikuj_profil_template(update, context):
    template = update.message.text.strip()
    if not template:
        await update.message.reply_text("Template ne sme biti prazan. Unesi template:")
        return ASK_PUBLISH_TEMPLATE
    context.user_data["publish_template"] = template
    await update.message.reply_text("Owner Telegram ID:")
    return ASK_PUBLISH_OWNER


async def cmd_publikuj_profil_owner(update, context):
    text = update.message.text.strip()
    try:
        owner_id = int(text)
    except (ValueError, TypeError):
        await update.message.reply_text("Neispravan Telegram ID. Unesi broj:")
        return ASK_PUBLISH_OWNER
    context.user_data["publish_owner_id"] = owner_id
    await update.message.reply_text(
        "Radnici: svaki u liniji kao 'ime:id' (id opciono), ili unesi 'preskoci':"
    )
    return ASK_PUBLISH_EMPLOYEES


async def cmd_publikuj_profil_employees(update, context):
    text = update.message.text.strip()
    if text.lower() in ("preskoci", "skip", "-"):
        employees = None
    else:
        employees = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            name, _, tg = line.partition(":")
            name = name.strip()
            tg = tg.strip()
            try:
                tg_id = int(tg) if tg else None
            except (ValueError, TypeError):
                tg_id = None
            if name:
                employees.append({"name": name, "telegram_id": tg_id})
        if not employees:
            employees = None
    context.user_data["publish_employees"] = employees
    count = 0 if employees is None else len(employees)
    await update.message.reply_text(
        f"Potvrda publikovanja profila:\n"
        f"Bot ID: {context.user_data.get('publish_bot_id')}\n"
        f"Template: {context.user_data.get('publish_template')}\n"
        f"Owner: {context.user_data.get('publish_owner_id')}\n"
        f"Radnika: {count}\n"
        "Potvrdi sa 'da' ili otkazi sa /otkazi"
    )
    return CONFIRM_PUBLISH


async def cmd_publikuj_profil_confirm(update, context):
    text = update.message.text.strip().lower()
    if text != "da":
        await update.message.reply_text("Otkazano.")
        _clear_wizard_state(context, _PUBLISH_KEYS)
        return ConversationHandler.END

    bot_id = context.user_data.get("publish_bot_id")
    owner_id = context.user_data.get("publish_owner_id")
    template = context.user_data.get("publish_template")
    if not bot_id or owner_id is None or not template:
        await update.message.reply_text("Greska: nedostaju podaci.")
        _clear_wizard_state(context, _PUBLISH_KEYS)
        return ConversationHandler.END

    from src.services.bot_publisher import publish_profile

    employees = context.user_data.get("publish_employees")
    db_cfg = context.application.bot_data["db_cfg"]
    try:
        result = await publish_profile(bot_id, owner_id, template, employees, db_cfg=db_cfg)
    except FileNotFoundError:
        await update.message.reply_text(
            f"\u274c Greška pri publikovanju profila: template '{template}' nije pronadjen."
        )
        _clear_wizard_state(context, _PUBLISH_KEYS)
        return ConversationHandler.END
    except Exception:
        await update.message.reply_text(
            "\u274c Greška pri publikovanju profila: "
            f"bot '{bot_id}' ne postoji ili greška u sistemu, pokušajte ponovo."
        )
        _clear_wizard_state(context, _PUBLISH_KEYS)
        return ConversationHandler.END

    employees_str = ", ".join(result.get("employees", [])) or "nema"
    await update.message.reply_text(
        f"\u2705 Profil publikovan.\n"
        f"Servisa: {result.get('services_created', 0)}\n"
        f"Radnici: {employees_str}"
    )
    _clear_wizard_state(context, _PUBLISH_KEYS)
    return ConversationHandler.END
