from __future__ import annotations

from pathlib import Path

from scripts.verify_commands import extract_code_commands, extract_doc_commands, main


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class TestExtractCodeCommands:
    def test_collects_command_handler(self, monkeypatch, tmp_path: Path):
        src = tmp_path / "src"
        _write(
            src / "bot" / "main.py",
            'app.add_handler(CommandHandler("start", s))\n'
            "app.add_handler(CommandHandler('raspored_zaposlenog', r))\n",
        )
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", src)
        assert extract_code_commands() == {"start", "raspored_zaposlenog"}

    def test_collects_regex_message_handler(self, monkeypatch, tmp_path: Path):
        src = tmp_path / "src"
        _write(
            src / "h.py",
            'MessageHandler(filters.COMMAND & filters.Regex(r"^/raspored_zaposlenog"), h)\n',
        )
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", src)
        assert extract_code_commands() == {"raspored_zaposlenog"}

    def test_ignores_other_handler_names(self, monkeypatch, tmp_path: Path):
        src = tmp_path / "src"
        _write(
            src / "h.py",
            "app.add_handler(OtherHandler(\"start\"))\n"
            "filters.Regex(r\"/start\")\n"
            "MessageHandler(filters.COMMAND, h)\n",
        )
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", src)
        assert extract_code_commands() == set()

    def test_ignores_uppercase_command(self, monkeypatch, tmp_path: Path):
        src = tmp_path / "src"
        _write(src / "h.py", 'CommandHandler("Start", s)\n')
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", src)
        assert extract_code_commands() == set()

    def test_no_src_dir(self, monkeypatch, tmp_path: Path):
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", tmp_path / "nema")
        assert extract_code_commands() == set()


class TestExtractDocCommands:
    def test_collects_backticked_commands(self, monkeypatch, tmp_path: Path):
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "## 1\n\n`/start` pokrece tok\n\n| `/dodaj_usluga` | — |\n")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert extract_doc_commands() == {"start", "dodaj_usluga"}

    def test_ignores_slash_inside_words(self, monkeypatch, tmp_path: Path):
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "datum/vreme, zaposlenih/rasporeda\n")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert extract_doc_commands() == set()

    def test_missing_doc_returns_empty(self, monkeypatch, tmp_path: Path):
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", tmp_path / "nema.md")
        assert extract_doc_commands() == set()


class TestMain:
    def test_in_sync_returns_zero(self, monkeypatch, tmp_path: Path, capsys):
        src = tmp_path / "src"
        _write(src / "m.py", 'CommandHandler("start", s)\n')
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "`/start`\n")
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", src)
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert main() == 0
        assert "OK" in capsys.readouterr().out

    def test_missing_in_doc_returns_one(self, monkeypatch, tmp_path: Path, capsys):
        src = tmp_path / "src"
        _write(src / "m.py", 'CommandHandler("start", s)\n')
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "# prazno\n")
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", src)
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert main() == 1
        assert "NISU dokumentovane" in capsys.readouterr().out

    def test_extra_in_doc_returns_one(self, monkeypatch, tmp_path: Path, capsys):
        src = tmp_path / "src"
        _write(src / "m.py", 'CommandHandler("start", s)\n')
        doc = tmp_path / "docs" / "vlasnik-komande.md"
        _write(doc, "`/start`\n`/nepostojeci`\n")
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", src)
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", doc)
        assert main() == 1
        assert "NE postoje u kodu" in capsys.readouterr().out

    def test_no_src_returns_one(self, monkeypatch, tmp_path: Path, capsys):
        monkeypatch.setattr("scripts.verify_commands.SRC_DIR", tmp_path / "nema")
        monkeypatch.setattr("scripts.verify_commands.DOC_PATH", tmp_path / "nema.md")
        assert main() == 1
        assert "nije pronadjen src/" in capsys.readouterr().out
