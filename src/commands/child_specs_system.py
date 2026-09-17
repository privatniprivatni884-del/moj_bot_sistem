from src.bot.child.handlers import health, start
from src.commands.help_toggle import cmd_help_toggle
from src.commands.languages import cmd_language
from src.commands.registry import CommandSpec
from src.handlers.cancel import cmd_cancel
from src.handlers.guidance import cmd_help
from src.handlers.guidance_owner import cmd_setup
from src.handlers.online_payment import handle_online_payment_toggle
from src.handlers.owner_worker import cmd_toggle_owner_worker

CHILD_SYSTEM_COMMANDS: list[CommandSpec] = [
    CommandSpec(id="start", bot="child", handler=start,
                names={"sr": "start", "en": "start"}, category="sistem",
                help={"sr": "Pokreće bota i prikazuje meni.\nPrimer: /start",
                      "en": "Starts the bot and shows the menu.\nExample: /start"}),
    CommandSpec(id="health", bot="child", handler=health,
                names={"sr": "health", "en": "health"}, category="sistem",
                help={"sr": "Provera statusa bota (vraća OK).",
                      "en": "Bot health check (returns OK)."}),
    CommandSpec(id="help", bot="child", handler=cmd_help,
                names={"sr": "pomoc", "en": "help"}, category="sistem",
                help={"sr": "Prikazuje listu komandi i pomoć.\nPrimer: /pomoc",
                      "en": "Shows the list of commands and help.\nExample: /help"}),
    CommandSpec(id="help_toggle", bot="child", handler=cmd_help_toggle,
                names={"sr": "pomoc_nivo", "en": "help_level"}, category="sistem",
                help={"sr": "Uključuje/isključuje pomoć.\nPrimer: /pomoc_nivo",
                      "en": "Turns help on/off.\nExample: /help_level"}),
    CommandSpec(id="cancel", bot="child", handler=cmd_cancel,
                names={"sr": "otkazi", "en": "cancel"}, category="sistem", hidden=True,
                help={"sr": "Otkazuje termin (koristi se u toku zakazivanja).",
                      "en": "Cancels an appointment (used during booking)."}),
    CommandSpec(id="language", bot="child", handler=cmd_language,
                names={"sr": "jezik", "en": "language"}, category="sistem",
                help={"sr": "Menja jezik bota.\nUzima: <sr|en>\nPrimer: /jezik sr",
                      "en": "Changes bot language.\nTakes: <sr|en>\nExample: /language sr"}),
    CommandSpec(id="online_payment", bot="child", handler=handle_online_payment_toggle,
                names={"sr": "online_placanje", "en": "online_payment"}, owner_only=True,
                category="sistem",
                help={"sr": "Uključuje/isključuje online plaćanje.\nPrimer: /online_placanje",
                      "en": "Turns online payment on/off.\nExample: /online_payment"}),
    CommandSpec(id="toggle_owner_worker", bot="child", handler=cmd_toggle_owner_worker,
                names={"sr": "vlasnik_radnik", "en": "owner_worker"}, owner_only=True,
                category="sistem",
                help={"sr": "Uključuje/isključuje radnički pogled za vlasnika.",
                      "en": "Toggles worker view for the owner."}),
    CommandSpec(id="setup", bot="child", handler=cmd_setup,
                names={"sr": "podesavanje", "en": "setup"}, aliases=["setup"],
                owner_only=True, category="sistem",
                help={"sr": "Pokreće vodič za podešavanje (usluge, zaposleni, radno vreme).",
                      "en": "Starts the setup wizard (services, employees, hours)."}),
]
