from src.commands.registry import (
    CommandRegistry as CommandRegistry,
)
from src.commands.registry import (
    CommandSpec as CommandSpec,
)
from src.commands.spec_data import COMMANDS as COMMANDS
from src.commands.spec_data import registry as registry
from src.commands.wiring import (
    register_commands as register_commands,
)
from src.commands.wiring import (
    register_unknown_command as register_unknown_command,
)
from src.shared.types import (
    DEFAULT_LANGUAGE,
    SUPPORTED_LANGUAGES,
    Language,
    get_user_language,
)

__all__ = [
    "CommandRegistry",
    "CommandSpec",
    "COMMANDS",
    "registry",
    "register_commands",
    "register_unknown_command",
    "DEFAULT_LANGUAGE",
    "SUPPORTED_LANGUAGES",
    "Language",
    "get_user_language",
]
