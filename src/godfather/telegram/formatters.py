from __future__ import annotations


def _fmt(n: int | float) -> str:
    s = f"{n:,.0f}" if isinstance(n, float) else f"{n:,}"
    return s.replace(",", ".")


def format_dashboard(data: dict) -> str:
    silent = data.get("silent_fathers", 0)
    warn = " ⚠" if silent > 0 else ""
    return (
        f"\U0001f4ca *GODFATHER DASHBOARD*\n\n"
        f"\U0001f474\u200d\U0001f3c2\u200d Father-ova: *{data['total_fathers']}* "
        f"({data['active_fathers']} aktivna, {silent} silent{warn})\n"
        f"\U0001f916 Child botova: *{_fmt(data['total_child_bots'])}*\n"
        f"\U0001f4c5 Termina (ukupno): *{_fmt(data['total_appointments'])}*\n"
        f"\U0001f4b0 Prihod (ukupno): *{_fmt(data['total_revenue'])} RSD*\n"
        f"\U0001f195 Feature request-a: *{data['pending_features']} pending*\n\n"
        f"\U0001f550 Poslednji report: {data['last_report_time']} ({data['last_report_father']})"
    )


def format_fathers_list(fathers: list, page: int, total_pages: int) -> str:
    lines = [f"\U0001f474\u200d\U0001f3c2\u200d *FATHER-OVI (strana {page}/{total_pages})*\n"]
    icons = {"active": "\u2705", "inactive": "\u274c", "suspended": "\U0001f507"}
    for f in fathers:
        icon = icons.get(f.get("status", ""), "\u2753")
        lines.append(
            f"{f['father_id']}  {icon} {f['status']}    "
            f"{f['child_bot_count']} botova  \U0001f550 {f.get('last_report_at', '-')}"
        )
    return "\n".join(lines)


def format_father_detail(father: dict, report: dict | None) -> str:
    lines = [f"\U0001f464 *{father['father_id']}*\n"]
    lines.append(f"Status: {father.get('status', 'N/A')}")
    lines.append(f"Aktivan: {'Da' if father.get('is_active') else 'Ne'}")
    lines.append(f"Registrovan: {father.get('registered_at', 'N/A')}")
    if report:
        lines.append("\n\U0001f4cb *Poslednji report:*")
        lines.append(f"  Datum: {report.get('report_date', 'N/A')}")
        lines.append(f"  Botova: {report.get('child_bot_count', 0)}")
        lines.append(f"  Termina: {report.get('total_appointments', 0)}")
        lines.append(f"  Prihod: {_fmt(report.get('total_revenue', 0))} RSD")
        lines.append(f"  Klijenata: {report.get('total_clients', 0)}")
    return "\n".join(lines)


def format_reports(reports: list) -> str:
    lines = ["\U0001f4cb *POSLEDNJI REPORTOVI*\n"]
    for r in reports:
        lines.append(
            f"\u2022 {r.get('report_date', 'N/A')} | {r.get('father_id', '-')} | "
            f"{r.get('child_bot_count', 0)} botova | {_fmt(r.get('total_revenue', 0))} RSD"
        )
    return "\n".join(lines)


def format_analytics(data: dict) -> str:
    return (
        f"\U0001f4c8 *ANALITIKA (poslednjih {data['period_days']} dana)*\n\n"
        f"\U0001f4c4 Report-ova: *{_fmt(data['total_reports'])}*\n"
        f"\U0001f4c5 Termina: *{_fmt(data['total_appointments'])}*\n"
        f"\U0001f4b0 Prihod: *{_fmt(data['total_revenue'])} RSD*\n"
        f"\U0001f465 Klijenata: *{_fmt(data['total_clients'])}*\n"
        f"\U0001f474\u200d\U0001f3c2\u200d Aktivnih father-a: *{data['active_fathers']}/{data['total_fathers']}*"
    )


def format_features(features: list, page: int, total_pages: int) -> str:
    if not features:
        return "\u2705 Nema pending feature request-a."
    lines = [f"\U0001f195 *FEATURE REQUEST-OVI (strana {page}/{total_pages})*\n"]
    for f in features:
        lines.append(
            f"#{f['id']} | {f['father_id']} | {f['request_type']}\n   {f.get('description', '')[:80]}\n"
        )
    return "\n".join(lines)


def _md_escape(text: str) -> str:
    for ch in ("\\", "`", "*", "_", "["):
        text = text.replace(ch, f"\\{ch}")
    return text


def format_templates(templates: list) -> str:
    if not templates:
        return "Nema template-ova."
    lines = ["\U0001f4e6 *TEMPLATE-OVI*\n"]
    for t in templates:
        display = t.get("display_name") or t["name"]
        label = (
            f"*{_md_escape(display)}*"
            if display == t["name"]
            else f"*{_md_escape(display)}* ({t['name']})"
        )
        lines.append(
            f"\u2022 {label} \u2014 {t['services_count']} servisa, "
            f"{t['schedule_days']} dana rasporeda"
        )
    lines.append("\n\u2139\ufe0f /template <ime> za detalje")
    return "\n".join(lines)


def format_template_detail(data: dict) -> str:
    bot = data.get("bot", {})
    name = data.get("name", bot.get("name", bot.get("template", "Nepoznat")))
    return (
        f"\U0001f4e6 *{_md_escape(name)}*\n\n"
        f"\u23f0 Radno vreme: {bot.get('start_time', '?')} - {bot.get('end_time', '?')}\n"
        f"\U0001f4cd Lokacija: {_md_escape(bot.get('location', 'N/A'))}\n"
        f"\U0001f310 Timezone: {bot.get('timezone', 'N/A')}\n"
        f"\U0001f5e3 Jezik: {bot.get('language', 'N/A')}\n"
        f"\U0001f4c5 Booking horizon: {bot.get('booking_horizon_days', 0)} dana\n"
        f"\u274c Cancel deadline: {bot.get('cancel_deadline_min', 0)} min\n"
        f"\U0001f527 Servisa: {len(bot.get('services', []))}"
    )


def format_silent_alert(fathers: list) -> str:
    msg = "\u26a0\ufe0f *SILENT FATHER-OVI* \u26a0\ufe0f\n\n"
    for f in fathers:
        msg += f"\u2022 {f['father_id']} \u2014 bez report-a >24h\n"
    return msg


def format_profile(profile: dict, bot_id: str) -> str:
    lines = [f"\U0001f464 *PROFIL {bot_id}*\n"]
    owner = profile.get("owner")
    if owner:
        lines.append(
            f"Vlasnik: {owner.get('name', 'N/A')} (id {owner.get('telegram_id', '?')})"
        )
    else:
        lines.append("Vlasnik: nije pronadjen")
    employees = profile.get("employees") or []
    lines.append(f"\U0001f465 Radnici ({len(employees)}): {', '.join(employees) or 'nema'}")
    services = profile.get("services") or []
    lines.append(f"\U0001f527 Usluge ({len(services)}):")
    for s in services:
        lines.append(
            f"  \u2022 {s.get('name', '?')} \u2014 {s.get('duration_minutes', 0)} min, "
            f"{_fmt(s.get('price', 0))} RSD"
        )
    return "\n".join(lines)


def format_feature_request_alert(feature: dict) -> str:
    return (
        f"\U0001f195 *NOVI FEATURE REQUEST* \U0001f195\n\n"
        f"#{feature['id']} | {feature['father_id']}\n"
        f"Tip: {feature.get('request_type', 'N/A')}\n"
        f"Opis: {feature.get('description', 'N/A')}"
    )
