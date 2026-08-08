"""
security/wallet_crypto.py
--------------------------
This file locks and unlocks user private keys using the ENCRYPTION_KEY
from your .env file.

Analogy: think of every user's private key as a diamond, and this file
as the safe. The diamond never sits out in the open (never stored
"plain" in the database) - it always goes into the safe first
(encrypt_private_key) and only comes out briefly, in memory, the
moment the bot needs to sign a transaction (decrypt_private_key).

The safe's combination is the ENCRYPTION_KEY. Without it, the
encrypted data in the database is just meaningless scrambled text -
which is exactly what we want if the database ever leaked.
"""

from cryptography.fernet import Fernet
from config import ENCRYPTION_KEY

_fernet = Fernet(ENCRYPTION_KEY.encode())


def encrypt_private_key(raw_key_bytes: bytes) -> str:
    """Locks a private key (raw bytes) into an encrypted string safe to store in the database."""
    return _fernet.encrypt(raw_key_bytes).decode()


def decrypt_private_key(encrypted_key: str) -> bytes:
    """Unlocks an encrypted private key back into raw bytes, only when actually needed to sign something."""
    return _fernet.decrypt(encrypted_key.encode())
