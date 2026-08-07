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
        "alert_client": "Klijent cesto otkazuje — razmotri razgovor.",
        "suggest_reminder": "Klijent cesto ne dolaazi — predlozi podsetnik.",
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
                "message": "Nemas usluga — dodaj ih preko menija.",
            }
        )
    if owner.get("employee_count", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Nemas zaposlenih — dodaj zaposlene.",
            }
        )
    if not owner.get("business_name"):
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Postavi ime biznisa u podesavanjima.",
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
                "message": "Danas nemas nijedan termin.",
            }
        )
    if upcoming.get("tomorrow", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Sutra nemas nijedan termin.",
            }
        )
    return results
