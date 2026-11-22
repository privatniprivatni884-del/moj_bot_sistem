# tests/test_cli_entry.py
from main_flow.__main__ import app
from typer.testing import CliRunner


def test_cli_help():
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "main-flow" in result.output
    assert "grill" in result.output
    assert "spec" in result.output
    assert "tickets" in result.output
    assert "implement" in result.output
