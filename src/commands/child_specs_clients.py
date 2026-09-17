from src.commands.registry import CommandSpec
from src.handlers.blacklist import cmd_block, cmd_list_blocked, cmd_unblock
from src.handlers.client_commands import (
    cmd_client,
    cmd_client_search,
    cmd_mark_arrival,
    cmd_my_clients,
)
from src.handlers.unmet_demand import _neostvareni_cmd

CHILD_CLIENTS_COMMANDS: list[CommandSpec] = [
    CommandSpec(id="client", bot="child", handler=cmd_client,
                names={"sr": "klijent", "en": "client"}, owner_only=True, category="klijenti",
                params=[
                    {"name": "telegram_id", "label": {"sr": "Ime ili Telegram ID klijenta", "en": "Client name or Telegram ID"}, "required": True, "type": "telegram_id"},
                ],
                help={"sr": "Prikazuje profil klijenta.\nUzima: <ime ili id>\nPrimer: /klijent Marko",
                      "en": "Shows client profile.\nTakes: <name or id>\nExample: /client Marko"}),
    CommandSpec(id="my_clients", bot="child", handler=cmd_my_clients,
                names={"sr": "moji_klijenti", "en": "my_clients"}, owner_only=True,
                category="klijenti",
                help={"sr": "Prikazuje listu klijenata.",
                      "en": "Shows the list of clients."}),
    CommandSpec(id="mark_arrival", bot="child", handler=cmd_mark_arrival,
                names={"sr": "oznaci_dolazak", "en": "mark_arrival"}, owner_only=True,
                category="klijenti",
                params=[
                    {"name": "id", "label": {"sr": "ID termina", "en": "Appointment ID"}, "required": True, "type": "int"},
                ],
                help={"sr": "Označava da je klijent došao na termin.\nUzima: <id termina>\nPrimer: /oznaci_dolazak 12",
                      "en": "Marks that a client arrived for an appointment.\nTakes: <appointment id>\nExample: /mark_arrival 12"}),
    CommandSpec(id="client_search", bot="child", handler=cmd_client_search,
                names={"sr": "klijent_pretraga", "en": "client_search"}, owner_only=True,
                category="klijenti",
                params=[
                    {"name": "upit", "label": {"sr": "Upit za pretragu", "en": "Search query"}, "required": True, "type": "text"},
                ],
                help={"sr": "Pretražuje klijente.\nUzima: <upit>\nPrimer: /klijent_pretraga Marko",
                      "en": "Searches clients.\nTakes: <query>\nExample: /client_search Marko"}),
    CommandSpec(id="unmet_requests", bot="child", handler=_neostvareni_cmd,
                names={"sr": "neostvareni_zahtevi", "en": "unmet_requests"}, owner_only=True,
                category="klijenti",
                help={"sr": "Prikazuje poslednje neostvarene zahteve klijenata.",
                      "en": "Shows recent unmet client requests."}),
    CommandSpec(id="block", bot="child", handler=cmd_block,
                names={"sr": "blokiraj", "en": "block"}, owner_only=True, category="blacklist",
                params=[
                    {"name": "telegram_id", "label": {"sr": "Telegram ID korisnika", "en": "User Telegram ID"}, "required": True, "type": "telegram_id"},
                    {"name": "razlog", "label": {"sr": "Razlog (opciono)", "en": "Reason (optional)"}, "required": False, "type": "text"},
                ],
                help={"sr": "Blokira klijenta.\nUzima: <telegram_id> [razlog]\nPrimer: /blokiraj 123456789",
                      "en": "Blocks a client.\nTakes: <telegram_id> [reason]\nExample: /block 123456789"}),
    CommandSpec(id="unblock", bot="child", handler=cmd_unblock,
                names={"sr": "odblokiraj", "en": "unblock"}, owner_only=True, category="blacklist",
                params=[
                    {"name": "telegram_id", "label": {"sr": "Telegram ID korisnika", "en": "User Telegram ID"}, "required": True, "type": "telegram_id"},
                ],
                help={"sr": "Odblokira klijenta.\nUzima: <telegram_id>\nPrimer: /odblokiraj 123456789",
                      "en": "Unblocks a client.\nTakes: <telegram_id>\nExample: /unblock 123456789"}),
    CommandSpec(id="list_blocked", bot="child", handler=cmd_list_blocked,
                names={"sr": "lista_blokiranih", "en": "list_blocked"}, owner_only=True,
                category="blacklist",
                help={"sr": "Prikazuje listu blokiranih klijenata.",
                      "en": "Shows the list of blocked clients."}),
]
