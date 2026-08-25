from __future__ import annotations

from telegram import ReplyKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.services.auth import UserScope, resolve_scope

SCOPE_KEY: str = "user_scope"


def build_role_keyboard(lang: str, role: str, is_worker: bool = False) -> ReplyKeyboardMarkup:
    from src.commands.registry import registry

    rows = registry.build_menu(lang, role)
    if role == "owner" and is_worker:
        rows = rows + registry.build_menu(lang, "employee")
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def _owner_is_worker(context: ContextTypes.DEFAULT_TYPE) -> bool:
    bot_data = context.bot_data
    if isinstance(bot_data, dict):
        return bool(bot_data.get("_owner_is_worker", False))
    return False


class _MenuHandlers:
    def _map(self) -> dict[str, str]:
        from src.commands.registry import registry

        return registry.menu_inverse()

    def __contains__(self, label: object) -> bool:
        return label in self._map()

    def __iter__(self):
        return iter(self._map())


MENU_HANDLERS = _MenuHandlers()


def _menu_action(text: str) -> str | None:
    from src.commands.registry import registry

    return registry.menu_inverse().get(text)


def _get_scope(update: Update, owner_id: int) -> UserScope:
    from src.services.auth import UserScope
    user = update.effective_user
    if user is None:
        return UserScope.UNKNOWN
    return resolve_scope(user.id, owner_id=owner_id)


def _store_scope(context: ContextTypes.DEFAULT_TYPE, scope: UserScope) -> None:
    context.user_data[SCOPE_KEY] = scope.value
