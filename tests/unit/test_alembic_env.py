from __future__ import annotations

import ast
from pathlib import Path

ENV_SRC = Path("alembic/env.py").read_text()


def test_env_has_compare_type_enabled():
    tree = ast.parse(ENV_SRC)
    source_txt = ast.unparse(tree)
    assert "compare_type=True" in source_txt


def test_env_defines_both_schemas():
    assert "GODFATHER_SCHEMA" in ENV_SRC
    assert "FATHER_SCHEMA" in ENV_SRC


def test_env_scopes_autogenerate_to_known_schemas():
    assert "include_object" in ENV_SRC
