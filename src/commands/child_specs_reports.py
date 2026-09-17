from src.commands.registry import CommandSpec
from src.handlers.report import (
    cmd_daily_report,
    cmd_employee_report,
    cmd_schedule_report,
    cmd_service_report,
    cmd_statistics,
)

CHILD_REPORTS_COMMANDS: list[CommandSpec] = [
    CommandSpec(id="daily_report", bot="child", handler=cmd_daily_report,
                names={"sr": "dnevni_izvestaj", "en": "daily_report"}, owner_only=True,
                category="izvestaji",
                params=[],
                help={"sr": "Prikazuje današnji izveštaj (termini, prihod, klijenti).",
                      "en": "Shows today's report (appointments, revenue, clients)."}),
    CommandSpec(id="statistics", bot="child", handler=cmd_statistics,
                names={"sr": "statistika", "en": "statistics"}, owner_only=True,
                category="izvestaji",
                params=[],
                help={"sr": "Prikazuje analitiku bota (termini, otkazivanja, prihod, klijenti).",
                      "en": "Shows bot analytics (appointments, cancellations, revenue, clients)."}),
    CommandSpec(id="izvestaj_usluge", bot="child", handler=cmd_service_report,
                names={"sr": "izvestaj_usluge", "en": "service_report"}, owner_only=True,
                category="izvestaji",
                params=[
                    {"name": "dana", "label": {"sr": "Broj dana", "en": "Days"}, "required": False, "type": "int"},
                ],
                help={"sr": "Prikazuje analitiku usluga (top usluge, prihod, efikasnost).\nUzima: [dana]\nPrimer: /izvestaj_usluge 30",
                      "en": "Shows service analytics (top services, revenue, efficiency).\nTakes: [days]\nExample: /service_report 30"}),
    CommandSpec(id="izvestaj_raspored", bot="child", handler=cmd_schedule_report,
                names={"sr": "izvestaj_raspored", "en": "schedule_report"}, owner_only=True,
                category="izvestaji",
                params=[
                    {"name": "dana", "label": {"sr": "Broj dana", "en": "Days"}, "required": False, "type": "int"},
                ],
                help={"sr": "Prikazuje analitiku raspoređivanja (peak hours, day-of-week).\nUzima: [dana]\nPrimer: /izvestaj_raspored 30",
                      "en": "Shows schedule analytics (peak hours, day-of-week).\nTakes: [days]\nExample: /schedule_report 30"}),
    CommandSpec(id="izvestaj_zaposleni", bot="child", handler=cmd_employee_report,
                names={"sr": "izvestaj_zaposleni", "en": "employee_report"}, owner_only=True,
                category="izvestaji",
                params=[
                    {"name": "dana", "label": {"sr": "Broj dana", "en": "Days"}, "required": False, "type": "int"},
                ],
                help={"sr": "Prikazuje performanse zaposlenih (broj termina, prihod, no-show).\nUzima: [dana]\nPrimer: /izvestaj_zaposleni 30",
                      "en": "Shows employee performance (appointments, revenue, no-show).\nTakes: [days]\nExample: /employee_report 30"}),
]
