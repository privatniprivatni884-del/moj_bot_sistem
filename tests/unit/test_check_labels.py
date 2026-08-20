from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LABELS_PATH = ROOT / "src" / "bot" / "child" / "ui_labels.py"
SPEC_DATA_PATH = ROOT / "src" / "commands" / "spec_data.py"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["python", "scripts/check_labels.py", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_check_labels_script_runs_clean():
    """Na trenutnom repou skript mora da prolazi (0) — inače imamo drift."""
    result = _run()
    assert result.returncode == 0, result.stdout[-2000:]
    assert "Labele:" in result.stdout


def test_check_labels_detects_missing_literal_key():
    """Referenciran literal ključ koji ne postoji u rečniku -> FAIL (exit 1)."""
    probe = ROOT / "src" / "bot" / "child" / "_label_probe_tmp.py"
    probe.write_text(
        "from src.bot.child.ui_labels import BUTTON_LABELS\n"
        "x = BUTTON_LABELS['ne_postoji_ovaj_kljuc']['sr']\n"
    )
    try:
        result = _run()
        assert result.returncode == 1, result.stdout[-2000:]
        assert "ne_postoji_ovaj_kljuc" in result.stdout
    finally:
        probe.unlink()


def test_check_labels_detects_missing_helper_key():
    """_label('k') poziv sa ključem koji ne postoji -> FAIL (exit 1)."""
    probe = ROOT / "src" / "bot" / "child" / "_label_probe_tmp.py"
    probe.write_text(
        "def _label(key):\n"
        "    from src.bot.child.ui_labels import BUTTON_LABELS\n"
        "    return BUTTON_LABELS[key]['sr']\n"
        "\n"
        "x = _label('ne_postoji_ovaj_kljuc')\n"
    )
    try:
        result = _run()
        assert result.returncode == 1, result.stdout[-2000:]
        assert "ne_postoji_ovaj_kljuc" in result.stdout
    finally:
        probe.unlink()


def test_check_labels_ignores_command_id_fallback():
    """Komandni ID-ovi (spec.id kroz _command_label) imaju fallback — nisu bug."""
    probe = ROOT / "src" / "bot" / "child" / "_label_probe_tmp.py"
    probe.write_text(
        "from src.bot.child.ui_labels import BUTTON_LABELS\n"
        "def _command_label(spec):\n"
        "    return BUTTON_LABELS.get(spec.id, {}).get('sr') or f'/{spec.id}'\n"
        "\n"
        "x = _command_label('setup')\n"
    )
    try:
        result = _run()
        assert result.returncode == 0, result.stdout[-2000:]
    finally:
        probe.unlink()


def test_check_labels_warns_on_dead_key():
    """Ključ u rečniku koji niko ne koristi -> WARN (ne blokira)."""
    probe = ROOT / "src" / "bot" / "child" / "_label_probe_tmp.py"
    probe.write_text(
        "from src.bot.child.ui_labels import BUTTON_LABELS\n"
        "x = BUTTON_LABELS['close']['sr']\n"
    )
    try:
        result = _run()
        assert result.returncode == 0, result.stdout[-2000:]
        assert "Nekorišćen" in result.stdout or "Nekoriscen" in result.stdout
    finally:
        probe.unlink()


def test_check_labels_detects_missing_menu_layout_key(tmp_path):
    """MENU_LAYOUT ključ koji ne postoji u MENU_LABELS -> FAIL (exit 1)."""
    fake_spec = tmp_path / "spec_data.py"
    content = SPEC_DATA_PATH.read_text(encoding="utf-8")
    # Zameni samo u MENU_LAYOUT delu (posle oznake MENU_LAYOUT), ne u MENU_LABELS
    head, sep, layout = content.partition("MENU_LAYOUT:")
    layout = layout.replace('"language"', '"ne_postoji_menu_kljuc"')
    fake_spec.write_text(head + sep + layout, encoding="utf-8")

    result = _run("--spec-data", str(fake_spec))
    assert result.returncode == 1, result.stdout[-2000:]
    assert "ne_postoji_menu_kljuc" in result.stdout


def test_check_labels_menu_layout_consistent():
    """Na trenutnom repou MENU_LAYOUT ključevi su konzistentni sa MENU_LABELS."""
    result = _run("--spec-data", str(SPEC_DATA_PATH))
    assert result.returncode == 0, result.stdout[-2000:]
