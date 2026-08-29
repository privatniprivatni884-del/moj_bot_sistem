from src.models.child import Owner
from src.models.father import BotRegistry


async def seed_cross_bot_env(sm, template="frizer", n_bots=3, opted_out=()):
    """Seed template bots + owners and return dict of bot_id -> owner_telegram_id."""
    mapping = {}
    async with sm() as session:
        for i in range(n_bots):
            tid = i + 1
            bot_id = f"{template}-{i + 1}"
            owner = Owner(telegram_id=tid, name=f"Vlasnik {tid}")
            session.add(owner)
            await session.flush()
            session.add(
                BotRegistry(
                    bot_id=bot_id,
                    token_encrypted="",
                    owner_telegram_id=tid,
                    template=template,
                    is_active=True,
                    cross_learning_enabled=(bot_id not in opted_out),
                )
            )
            mapping[bot_id] = tid
        await session.commit()
    return mapping
