# Spec dizajna: Faza 2b — Pomoć u koracima + `/pomoc` toggle

> **Status:** DRAFT — na potvrdi vlasnika pre implementacije.
> **Datum:** 2026-08-16
> **Nadovezuje se na:** `docs/plans/2026-08-16-ptb-handler-shadowing.md` (Faza 2b sekcija)
> **Odluke vlasnika:** O5 rešeno — baza (trajno), 2 nivoa on/off.

---

## 1. Problem

Korisnik koji je savladao komande ne želi svaki put uputstvo i sugestiju; novi
korisnik želi pomoć. Trenutno su poruke fiksne — svi dobijaju istu količinu
uputstva bez obzira na potrebe.

## 2. Cilj

Korisnik može da uključi/isključi pomoć (`/pomoc`). Kada je pomoć ON
(podrazumevano) — poruke sadrže uputstvo/primer/sugestiju. Kada je OFF —
samo odgovor, bez uputstva/sugestije. Meni i dugmad ostaju u oba slučaja.

## 3. Odluke (brainstorm sesija)

| # | Odluka | Zaključak |
|---|--------|-----------|
| D1 | Obim | Sve: toggle + guidance/fallback/schedule/edit prilagođavaju poruke |
| D2 | "Pomoć OFF" znači | Samo odgovor bez uputstva, primera i sugestije; meni ostaje |
| D3 | Gde nivo deluje | AI odgovori (sugestija) + poruke o grešci/unosu (format) |
| D4 | Podrazumevano | ON |
| D5 | Početni obim | `/pomoc` + schedule/edit poruke + father sugestija po nivou |
| O5 | Čuvanje toggle-a | `user_data` → DBPersistence (trajno u bazi per-korisnik) |

## 4. Arhitektura

### 4.1 Nivo pomoći — `user_data` + DBPersistence

Nivo se čuva u `context.user_data["help_enabled"]: bool`. `DBPersistence`
(već aktivna) pickle-uje `user_data` po `user_id` u bazi (persistence.py:203) —
istim mehanizmom kao `lang`. Nema nove tabele. Default: `True` (kada ključ ne
postoji).

> **Napomena (rizik):** `user_data` se može očistiti (`drop_user_data`) ili
> resetovati — toggle se vraća na default (ON). Isti behavior kao `lang`.
> Prihvatljivo.

### 4.2 Komponente

| Jedinica | Odgovornost | Zavisi od |
|----------|-------------|-----------|
| `src/services/help.py` | `is_help_enabled(context) -> bool`, `help_suffix(context, base, help_text) -> str` | `context.user_data` |
| `src/commands/help_toggle.py` | `/pomoc_nivo` handler (toggle on/off) | `help.py` |
| `schedule_override.py` | koristi `help_suffix` na porukama o grešci/unosu | `help.py` |
| `edit/*.py` | koristi `help_suffix` na porukama | `help.py` |
| `fallback.py` (child) | šalje `help_enabled` u POST payload | `help.py` |
| `fallback.py` (father) | `_maybe_append_suggestion` po `help_enabled` | payload |

> **Napomena (ime):** `/pomoc` je već zauzeto kao alias za `/help`
> (spec_data_child.py:58). Toggle komanda se zove **`/pomoc_nivo`** —
> jasno odvojeno od `/pomoc`.

### 4.3 Interfejsi

**Child `src/services/help.py`:**

```python
def is_help_enabled(context: ContextTypes.DEFAULT_TYPE) -> bool:
    ud = context.user_data or {}
    return ud.get("help_enabled", True)

def help_suffix(context: ContextTypes.DEFAULT_TYPE, base: str, help_text: str) -> str:
    """Vraća base; ako je pomoć ON, dodaje help_text."""
    if is_help_enabled(context):
        return f"{base}\n{help_text}"
    return base
```

**Child `/pomoc_nivo` handler (`src/commands/help_toggle.py`):**

```python
async def cmd_help_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    new_value = not is_help_enabled(context)
    context.user_data["help_enabled"] = new_value
    text = "Pomoć: uključena ✅" if new_value else "Pomoć: isključena ❌"
    await update.message.reply_text(text)
```

**Child → father payload (fallback.py):** dodati `"help_enabled": is_help_enabled(context)`.

**Father `_maybe_append_suggestion(father fallback.py):`**

```python
def _maybe_append_suggestion(text: str, role: str, help_enabled: bool) -> str:
    if not help_enabled:
        return text
    if re.search(r"\n?\s*(slede[cć]a akcija:|sugestij)", text, re.IGNORECASE):
        return text
    suggestion = {
        "owner": "\n\nSledeća akcija: /setup ili /help",
        "employee": "\n\nSledeća akcija: proverite svoj raspored preko menija",
        "client": "\n\nSledeća akcija: /help ili zakazivanje preko menija",
    }.get(role, "\n\nSledeća akcija: /help")
    return f"{text}{suggestion}"
```

Primenjuje se na: (1) KB-hit odgovor (fallback.py:268), (2) LLM odgovor
(pre vraćanja), (3) budget/circuit fallback tekstove (bez sugestije kad je OFF).

### 4.4 Primena po handleru (D5 — početni obim)

| Handler | Poruka | ON | OFF |
|---------|--------|----|-----|
| `schedule_override` `_handle_working_day_time` | "Neispravan format vremena" | + "\nKoristite: HH:MM HH:MM (npr. 10:00 15:00)" | samo base |
| `schedule_override` `cmd_non_working_period` | "Neispravan format datuma" | + "\nKoristite YYYY-MM-DD ili DD.MM.YYYY" | samo base |
| `edit` `change.py` | "Nema slobodnih termina" | + "\nProbajte drugi datum" | samo base |
| father fallback | bilo koji odgovor | + sugestija | bez sugestije |

**Princip:** svaki handler koji ima "kratku poruku o grešci" poziva
`help_suffix(context, base, "uputstvo")`. AI sugestija ide kroz father
`_maybe_append_suggestion`.

## 5. Tok

```
/pomoc_nivo → "Pomoć: uključena ✅" (čuva u user_data, trajno)

Korisnik unese pogrešan format vremena:
  ON  → "Neispravan format vremena.\nKoristite: HH:MM HH:MM (npr. 10:00 15:00)."
  OFF → "Neispravan format vremena."

Father fallback odgovor:
  ON  → "Cena šišanja je 500 RSD.\n\nSledeća akcija: /help"
  OFF → "Cena šišanja je 500 RSD."
```

## 6. Testovi

- `is_help_enabled`: default True, čita user_data, False kad je postavljeno.
- `help_suffix`: dodaje help_text kad ON, ne dodaje kad OFF.
- `/pomoc_nivo` toggle: menja vrednost u user_data, poruka odgovara novom stanju.
- Child → father payload sadrži `help_enabled` (test_fallback_handler.py).
- Father `_maybe_append_suggestion`: dodaje kad ON+bez sugestije, ne duplira kad
  već ima sugestiju, ne dodaje kad OFF (test_father_fallback_routes.py).
- Poruke o grešci (schedule/edit): ON ima uputstvo, OFF nema.
- `/pomoc_nivo` ne konfliktuje sa `/pomoc` (help): oba registrovana u CommandSpec.

## 7. Rizici

| Rizik | Verovatnoća | Mitigacija |
|-------|-------------|------------|
| `user_data` reset vraća toggle na ON | Niska | Isti kao `lang`; dokumentovano |
| Father payload promena lomi stare child verzije | Niska — `help_enabled` ima default True na father strani | `data.get("help_enabled", True)` |
| Previše poruka za ručno prilagođavanje | Srednja | Početni obim (D5): samo schedule/edit; ostali kasnije |

## 8. Van opsega

- Ne uvodi se 3-nivo (visoka/niska) — samo on/off.
- Ne menja se `/help` sadržaj.
- Faza 3 (self-improving) je zaseban plan.
