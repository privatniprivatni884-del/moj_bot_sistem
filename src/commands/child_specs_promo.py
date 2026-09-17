from src.commands.registry import CommandSpec
from src.handlers.notify_clients import cmd_notify_clients
from src.handlers.promotion import cmd_promotion, cmd_remove_promotion

CHILD_PROMO_COMMANDS: list[CommandSpec] = [
    CommandSpec(id="notify_clients", bot="child", handler=cmd_notify_clients,
                names={"sr": "obavesti_klijente", "en": "notify_clients"},
                aliases=["obavesti"], owner_only=True, category="promo",
                params=[
                    {"name": "poruka", "label": {"sr": "Poruka", "en": "Message"}, "required": True, "type": "text"},
                    {"name": "template", "label": {"sr": "Šablon", "en": "Template"}, "required": False, "type": "text"},
                ],
                help={"sr": "Šalje obaveštenje klijentima.\nUzima: <poruka> [šablon]\nPrimer: /obavesti_klijente \"Dobro jutro!\"",
                      "en": "Sends notification to clients.\nTakes: <message> [template]\nExample: /notify_clients \"Hello!\""}),
    CommandSpec(id="promotion", bot="child", handler=cmd_promotion,
                names={"sr": "promocija", "en": "promotion"},
                aliases=["akcija"], owner_only=True, category="promo",
                params=[
                    {"name": "naziv", "label": {"sr": "Naziv akcije", "en": "Promotion name"}, "required": True, "type": "text"},
                    {"name": "start", "label": {"sr": "Početak", "en": "Start date"}, "required": True, "type": "date"},
                    {"name": "kraj", "label": {"sr": "Kraj", "en": "End date"}, "required": True, "type": "date"},
                    {"name": "popust", "label": {"sr": "Popust (%)", "en": "Discount (%)"}, "required": True, "type": "float"},
                    {"name": "usluga_id", "label": {"sr": "ID usluge", "en": "Service ID"}, "required": True, "type": "int"},
                ],
                help={"sr": "Kreirajte promociju za uslugu.\nUzima: <naziv> <start> <kraj> <popust> <usluga_id>\nPrimer: /promocija \"Letnja akcija\" 2024-07-01 2024-08-31 20 1",
                      "en": "Creates a promotion for a service.\nTakes: <name> <start> <end> <discount> <service_id>\nExample: /promotion \"Summer Sale\" 2024-07-01 2024-08-31 20 1"}),
    CommandSpec(id="remove_promotion", bot="child", handler=cmd_remove_promotion,
                names={"sr": "obrisi_promociju", "en": "remove_promotion"}, owner_only=True,
                category="promo",
                help={"sr": "Uklanja aktivnu promociju.",
                      "en": "Removes the active promotion."}),
]
