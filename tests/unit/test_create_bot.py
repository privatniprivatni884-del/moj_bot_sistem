"""F5-9: create_bot CLI father/godfather arg parsing."""
from __future__ import annotations

import pytest

from scripts.create_bot import parse_args


def test_mutually_exclusive_template_father():
    """--template i --father ne mogu zajedno."""
    with pytest.raises(SystemExit):
        parse_args(["--template", "frizer", "--father", "--owner-id", "123", "--token", "TOKEN"])


def test_mutually_exclusive_father_godfather():
    """--father i --godfather ne mogu zajedno."""
    with pytest.raises(SystemExit):
        parse_args(["--father", "--godfather", "--owner-id", "123", "--token", "TOKEN"])


def test_father_args_parsed():
    """--father parsira father-id, port, schema."""
    args = parse_args([
        "--father", "--owner-id", "123", "--token", "TOKEN",
        "--father-id", "father2", "--port", "8003", "--schema", "father2"
    ])
    assert args.father is True
    assert args.father_id == "father2"
    assert args.port == 8003
    assert args.schema == "father2"
    assert args.template is None


def test_godfather_args_parsed():
    """--godfather parsira port."""
    args = parse_args([
        "--godfather", "--owner-id", "123", "--token", "TOKEN",
        "--port", "8005"
    ])
    assert args.godfather is True
    assert args.port == 8005
    assert args.father is False


def test_default_father_port():
    """Father default port 8001."""
    args = parse_args(["--father", "--owner-id", "123", "--token", "TOKEN"])
    assert args.port == 8001


def test_default_godfather_port():
    """Godfather default port 8002."""
    args = parse_args(["--godfather", "--owner-id", "123", "--token", "TOKEN"])
    assert args.port == 8002


def test_father_requires_owner_token():
    """--father zahteva --owner-id i --token."""
    with pytest.raises(SystemExit):
        parse_args(["--father"])
