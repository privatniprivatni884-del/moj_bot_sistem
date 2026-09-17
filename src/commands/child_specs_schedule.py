from src.commands.registry import CommandSpec
from src.handlers.profile_completeness import cmd_profile_completeness
from src.handlers.profile_load import cmd_profile_load
from src.handlers.schedule_override import (
    cmd_non_working_day,
    cmd_non_working_period,
    cmd_working_day,
)
from src.handlers.schedule_overrides import cmd_delete_override, cmd_list_overrides, cmd_modify_day

CHILD_SCHEDULE_COMMANDS: list[CommandSpec] = [
    CommandSpec(id="working_day", bot="child", handler=cmd_working_day,
                names={"sr": "radni_dan", "en": "working_day"}, owner_only=True,
                category="raspored",
                params=[
                    {"name": "datum", "label": {"sr": "Datum (YYYY-MM-DD)", "en": "Date (YYYY-MM-DD)"}, "required": True, "type": "date"},
                    {"name": "od", "label": {"sr": "Vreme od (HH:MM)", "en": "Start time (HH:MM)"}, "required": True, "type": "time"},
                    {"name": "do", "label": {"sr": "Vreme do (HH:MM)", "en": "End time (HH:MM)"}, "required": True, "type": "time"},
                ],
                help={"sr": "Dodaje vanredni radni dan.\nUzima: <datum> <od> <do>\nPrimer: /radni_dan 2026-08-15 08:00 13:00",
                      "en": "Adds an extra working day.\nTakes: <date> <from> <to>\nExample: /working_day 2026-08-15 08:00 13:00"}),
    CommandSpec(id="non_working_day", bot="child", handler=cmd_non_working_day,
                names={"sr": "neradni_dan", "en": "non_working_day"}, owner_only=True,
                category="raspored",
                params=[
                    {"name": "datum", "label": {"sr": "Datum (YYYY-MM-DD)", "en": "Date (YYYY-MM-DD)"}, "required": True, "type": "date"},
                    {"name": "razlog", "label": {"sr": "Razlog (opciono)", "en": "Reason (optional)"}, "required": False, "type": "text"},
                ],
                help={"sr": "Postavlja neradni dan.\nUzima: <datum> [razlog]\nPrimer: /neradni_dan 2026-08-15",
                      "en": "Sets a non-working day.\nTakes: <date> [reason]\nExample: /non_working_day 2026-08-15"}),
    CommandSpec(id="non_working_period", bot="child", handler=cmd_non_working_period,
                names={"sr": "neradni_period", "en": "non_working_period"}, owner_only=True,
                category="raspored",
                help={"sr": "Postavlja period neradnih dana.\nUzima: <od> <do>\nPrimer: /neradni_period 2026-08-15 2026-08-20",
                      "en": "Sets a non-working period.\nTakes: <from> <to>\nExample: /non_working_period 2026-08-15 2026-08-20"}),
    CommandSpec(id="modify_day", bot="child", handler=cmd_modify_day,
                names={"sr": "izmeni_dan", "en": "modify_day"}, owner_only=True,
                category="raspored",
                params=[
                    {"name": "datum", "label": {"sr": "Datum (YYYY-MM-DD)", "en": "Date (YYYY-MM-DD)"}, "required": True, "type": "date"},
                    {"name": "od", "label": {"sr": "Vreme od (HH:MM)", "en": "Start time (HH:MM)"}, "required": True, "type": "time"},
                    {"name": "do", "label": {"sr": "Vreme do (HH:MM)", "en": "End time (HH:MM)"}, "required": True, "type": "time"},
                ],
                help={"sr": "Menja radno vreme za dan.\nUzima: <datum> <od> <do>\nPrimer: /izmeni_dan 2026-08-15 08:00 13:00",
                      "en": "Changes working hours for a day.\nTakes: <date> <from> <to>\nExample: /modify_day 2026-08-15 08:00 13:00"}),
    CommandSpec(id="schedule_override", bot="child", handler=cmd_list_overrides,
                names={"sr": "raspored_override", "en": "schedule_override"}, owner_only=True,
                category="raspored",
                help={"sr": "Prikazuje izuzetke rasporeda (kalendar).",
                      "en": "Shows schedule overrides (calendar)."}),
    CommandSpec(id="delete_override", bot="child", handler=cmd_delete_override,
                names={"sr": "obrisi_izuzetak", "en": "delete_override"}, owner_only=True,
                category="raspored",
                params=[
                    {"name": "datum", "label": {"sr": "Datum (YYYY-MM-DD)", "en": "Date (YYYY-MM-DD)"}, "required": True, "type": "date"},
                ],
                help={"sr": "Briše izuzetak rasporeda.\nUzima: <datum>\nPrimer: /obrisi_izuzetak 2026-08-15",
                      "en": "Deletes a schedule override.\nTakes: <date>\nExample: /delete_override 2026-08-15"}),
    CommandSpec(id="profile", bot="child", handler=cmd_profile_load,
                names={"sr": "profil", "en": "profile"}, owner_only=True, category="profil",
                params=[
                    {"name": "naziv", "label": {"sr": "Naziv šablona", "en": "Template name"}, "required": True, "type": "text"},
                ],
                help={"sr": "Učitava šablon delatnosti.\nUzima: <naziv>\nPrimer: /profil frizer",
                      "en": "Loads a business template.\nTakes: <name>\nExample: /profile frizer"}),
    CommandSpec(id="profile_completeness", bot="child", handler=cmd_profile_completeness,
                names={"sr": "popunjenost_profila", "en": "profile_completeness"},
                aliases=["popunjenost"], owner_only=True, category="profil",
                help={"sr": "Prikazuje popunjenost profila (vlasnik + zaposleni).",
                      "en": "Shows profile completeness (owner + employees)."}),
]
