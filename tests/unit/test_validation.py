from __future__ import annotations

from src.father.validation import is_valid_bot_id


class TestIsValidBotId:
    def test_valid_bot_ids(self):
        assert is_valid_bot_id("frizer-e276ed25")
        assert is_valid_bot_id("salon-b2")
        assert is_valid_bot_id("a")
        assert is_valid_bot_id("9leading-digit")
        assert is_valid_bot_id("a" * 63)

    def test_invalid_bot_ids(self):
        assert not is_valid_bot_id("")
        assert not is_valid_bot_id("Bad ID")
        assert not is_valid_bot_id("with_underscore")
        assert not is_valid_bot_id("UPPER")
        assert not is_valid_bot_id("x; DROP TABLE owners")
        assert not is_valid_bot_id("a" * 64)
        assert not is_valid_bot_id("-leading-hyphen")
        assert not is_valid_bot_id("has.dot")

    def test_non_string_input(self):
        assert not is_valid_bot_id(None)
        assert not is_valid_bot_id(123)
        assert not is_valid_bot_id(["frizer"])
