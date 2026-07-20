from __future__ import annotations

import os

import pytest

from src.security import _get_master_key, decrypt_token, encrypt_token


def _set_key(hex_key: str) -> None:
    os.environ["BOT_MASTER_KEY"] = hex_key


def _make_valid_key() -> str:
    return "aa" * 32


class TestGetMasterKey:
    def test_returns_32_bytes_from_env(self):
        key_hex = _make_valid_key()
        _set_key(key_hex)
        assert _get_master_key() == bytes.fromhex(key_hex)

    def test_raises_if_env_not_set(self):
        os.environ.pop("BOT_MASTER_KEY", None)
        with pytest.raises(RuntimeError, match="BOT_MASTER_KEY"):
            _get_master_key()

    def test_raises_if_key_not_32_bytes(self):
        _set_key("aabb")
        with pytest.raises(RuntimeError, match="32 bytes"):
            _get_master_key()


class TestEncryptDecrypt:
    def test_roundtrip(self):
        _set_key(_make_valid_key())
        original = "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11"
        encrypted = encrypt_token(original)
        assert encrypted != original
        assert decrypt_token(encrypted) == original

    def test_different_nonce_each_time(self):
        _set_key(_make_valid_key())
        token = "token123"
        e1 = encrypt_token(token)
        e2 = encrypt_token(token)
        assert e1 != e2

    def test_empty_string(self):
        _set_key(_make_valid_key())
        assert decrypt_token(encrypt_token("")) == ""

    def test_invalid_ciphertext_raises(self):
        _set_key(_make_valid_key())
        with pytest.raises(Exception):
            decrypt_token("nothex")

    def test_tampered_ciphertext_raises(self):
        _set_key(_make_valid_key())
        encrypted = encrypt_token("secret")
        mangled = encrypted[:-2] + "00"
        with pytest.raises(Exception):
            decrypt_token(mangled)
