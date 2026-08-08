from __future__ import annotations

import re
from pathlib import Path

from scripts.verify_commands import extract_code_commands, extract_doc_commands, main
from src.commands.registry import registry


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _registry_names() -> set[str]:
    return {
        name
        for spec in registry.for_bot("child") + registry.for_bot("godfather")
        for name in registry.names(spec.id)
    }


class TestExtractCodeCommands:
    def test_returns_every_registry_name(self):
        assert extract_code_commands() == _registry_names()

    def test_includes_sr_en_and_aliases_of_one_command(self):
        cmds = extract_code_commands()
        assert {"pomoc", "help"} <= cmds
        assert {"dodaj_uslugu", "add_service", "dodaj_usluga"} <= cmds
        assert {"ponisti_uvoz", "cancel_import", "ponisti_import"} <= cmds

    def test_includes_godfather_commands(self):
        cmds = extract_code_commands()
        assert {"pregled", "dashboard"} <= cmds
        assert {"propagiraj", "propagate"} <= cmds

    def test_counts_all_names(self):
        assert len(extract_code_commands()) >= len(_registry_names())


class TestExtractDocCommands:
    def test_collects_backticked_commands(self, monkeypatch, tmp_path: Path):
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "## 1\n\n`/start` pokrece tok\n\n| `/dodaj_uslugu` | — |\n")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert extract_doc_commands() == {"start", "dodaj_uslugu"}

    def test_ignores_slash_inside_words(self, monkeypatch, tmp_path: Path):
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "datum/vreme, zaposlenih/rasporeda\n")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert extract_doc_commands() == set()

    def test_missing_doc_returns_empty(self, monkeypatch, tmp_path: Path):
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", tmp_path / "nema.md")
        assert extract_doc_commands() == set()


class TestMain:
    def test_all_registry_names_documented_returns_zero(self, monkeypatch, tmp_path: Path, capsys):
        names = sorted(_registry_names())
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "\n".join(f"`/{n}`" for n in names) + "\n")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert main() == 0
        out = capsys.readouterr().out
        assert "OK" in out
        assert f"svih {len(names)}" in out

    def test_missing_in_doc_returns_one(self, monkeypatch, tmp_path: Path, capsys):
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "`/start`\n")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert main() == 1
        assert "NISU dokumentovane" in capsys.readouterr().out

    def test_extra_in_doc_returns_one(self, monkeypatch, tmp_path: Path, capsys):
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "\n".join(f"`/{n}`" for n in sorted(_registry_names())) + "\n`/nepostojeci`\n")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert main() == 1
        assert "NE postoje u kodu" in capsys.readouterr().out

    def test_no_src_returns_one(self, monkeypatch, tmp_path: Path, capsys):
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", tmp_path / "nema")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", tmp_path / "nema.md")
        assert main() == 1
        assert "nije pronadjen src/" in capsys.readouterr().out


class TestDocsInSync:
    def test_registry_matches_documented_commands(self):
        doc = Path("docs/vlasnik-komande.md").read_text(encoding="utf-8")
        doc_cmds = set(re.findall(r"`/([a-z][a-z0-9_]*)`", doc))
        reg_cmds = _registry_names()
        missing = reg_cmds - doc_cmds
        extra = doc_cmds - reg_cmds
        assert not missing, f"Nedokumentovane: {sorted(missing)}"
        assert not extra, f"U dokumentu, a nema u registru: {sorted(extra)}"
