""".env.example template (GR-8 DoD): ključevi moraju postojati kao AKTIVNI redovi.

Template je dokumentovani ugovor za deploy (novi owner/klonira): svaki ključ
koji sistem čita iz okruženja mora biti dokumentovan. Tajne NIKAD u git-u
(.env u .gitignore); .env.example nosi samo prazne vrednosti/komentare.
"""

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENV_EXAMPLE = REPO / ".env.example"

REQUIRED_KEYS = (
    "GODFATHER_BOT_TOKEN",
    "DB_HOST",
    "DB_PASSWORD",
    "BOT_MASTER_KEY",
)


def _active_lines(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def test_env_example_has_required_keys():
    assert ENV_EXAMPLE.exists(), ".env.example nedostaje"
    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    active = _active_lines(text)
    for key in REQUIRED_KEYS:
        assert any(line.startswith(f"{key}=") for line in active), (
            f".env.example nema aktivan ključ {key} (GR-8 DoD)"
        )
