from __future__ import annotations


def format_error(error: str, usage: str, example: str | None = None, prerequisite: str | None = None) -> str:
    parts = [error, f"Koristite: {usage}"]
    if example:
        parts.append(f"Primer: {example}")
    if prerequisite:
        parts.append(prerequisite)
    return "\n".join(parts)
