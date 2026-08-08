from __future__ import annotations


def evaluate_client_risk(cancellations: int, no_shows: int) -> tuple[str, str]:
    if cancellations >= 5 or no_shows >= 4:
        return "escalate", "critical"
    if cancellations >= 3:
        return "alert_client", "warning"
    if no_shows >= 2:
        return "suggest_reminder", "warning"
    return "nothing", "info"


def build_owner_message(business_name: str) -> str:
    name = business_name or "tvoj biznis"
    return f"Upozorenje za {name}:"


def check_client_rules(client: dict) -> list[dict]:
    action, severity = evaluate_client_risk(
        client.get("cancellations", 0), client.get("no_shows", 0)
    )
    if action == "nothing":
        return []
    messages = {
        "alert_client": "Klijent često otkazuje — razmotri razgovor.",
        "suggest_reminder": "Klijent često ne dolazi — predloži podsetnik.",
        "escalate": "Klijent ima ozbiljan obrazac otkazivanja — poslato dalje.",
    }
    return [
        {
            "action": action,
            "severity": severity,
            "message": messages[action],
            "client_name": client.get("client_name", ""),
        }
    ]


def check_owner_rules(owner: dict) -> list[dict]:
    results: list[dict] = []
    if owner.get("service_count", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "warning",
                "message": "Nemaš usluga — dodaj ih preko menija.",
            }
        )
    if owner.get("employee_count", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Nemaš zaposlenih — dodaj zaposlene.",
            }
        )
    if not owner.get("business_name"):
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Postavi ime biznisa u podešavanjima.",
            }
        )
    return results


def check_booking_level(upcoming: dict) -> list[dict]:
    results: list[dict] = []
    if upcoming.get("today", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "warning",
                "message": "Danas nemaš nijedan termin.",
            }
        )
    if upcoming.get("tomorrow", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Sutra nemaš nijedan termin.",
            }
        )
    return results


def build_daily_items(stats: dict) -> tuple[list[dict], list[dict]]:
    items: list[dict] = []
    critical: list[dict] = []
    items.append(
        {
            "action": "info",
            "severity": "info",
            "message": f"Dnevni izveštaj: {stats.get('total_bots', 0)} botova, "
            f"{stats.get('total_appointments', 0)} termina.",
        }
    )
    if stats.get("total_escalations", 0) > 0:
        items.append(
            {
                "action": "alert",
                "severity": "warning",
                "message": f"{stats.get('total_escalations', 0)} eskalacija danas.",
            }
        )
    if stats.get("silent_bots", 0) > 0:
        critical.append(
            {
                "action": "escalate",
                "severity": "critical",
                "message": f"{stats.get('silent_bots', 0)} botova ne šalje izveštaje.",
            }
        )
    return items, critical


def build_weekly_trends(cur: dict, prev: dict) -> tuple[list[dict], list[dict]]:
    items: list[dict] = []
    critical: list[dict] = []
    cur_appt = cur.get("total_appointments", 0)
    prev_appt = prev.get("total_appointments", 0)
    if prev_appt > 0:
        delta = (cur_appt - prev_appt) / prev_appt
        if delta < -0.2:
            critical.append(
                {
                    "action": "escalate",
                    "severity": "critical",
                    "message": "Termini opali preko 20% u odnosu na prethodnu nedelju.",
                }
            )
        elif delta > 0.2:
            items.append(
                {
                    "action": "info",
                    "severity": "info",
                    "message": f"rast termina od {int(delta * 100)}% u odnosu na "
                    "prethodnu nedelju.",
                }
            )
    return items, critical


def build_monthly_proposals(stats: dict) -> tuple[list[dict], list[dict]]:
    items: list[dict] = []
    critical: list[dict] = []
    items.append(
        {
            "action": "info",
            "severity": "info",
            "message": f"Mesečni izveštaj za {stats.get('month', '')}: "
            f"{stats.get('total_appointments', 0)} termina, "
            f"{stats.get('new_clients', 0)} novih klijenata.",
        }
    )
    revenue = stats.get("total_revenue", 0.0)
    if revenue and revenue < 0:
        critical.append(
            {
                "action": "escalate",
                "severity": "critical",
                "message": "Prihod u minusu ovog meseca.",
            }
        )
    return items, critical
