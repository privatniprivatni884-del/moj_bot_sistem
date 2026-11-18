# tests/unit/test_botops_cli.py

def test_cli_exists():
    # Just verify module can be imported
    from src.father.botops import cli
    assert hasattr(cli, 'main')
