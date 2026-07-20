import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def _get_master_key() -> bytes:
    raw = os.environ.get("BOT_MASTER_KEY")
    if not raw:
        raise RuntimeError("BOT_MASTER_KEY environment variable not set")
    key = bytes.fromhex(raw)
    if len(key) != 32:
        raise RuntimeError("BOT_MASTER_KEY must be 32 bytes (64 hex chars)")
    return key


def encrypt_token(plaintext: str) -> str:
    key = _get_master_key()
    aesgcm = AESGCM(key)
    nonce = secrets.token_bytes(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode(), None)
    return (nonce + ciphertext).hex()


def decrypt_token(cipherhex: str) -> str:
    key = _get_master_key()
    data = bytes.fromhex(cipherhex)
    nonce, ciphertext = data[:12], data[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ciphertext, None).decode()
