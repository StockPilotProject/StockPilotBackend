"""
Encryption for broker credentials at rest.

Used only for the personal, account-gated options-insights feature (see
docs/trades-execution-design.md §5) — the Robinhood refresh token this
encrypts is capable of more than reads (RH's OAuth scope is all-or-nothing),
so it must never be stored in plaintext. Access tokens minted from it stay
ephemeral (in memory, per-request) exactly like the existing holdings-sync
flow — only the refresh token is ever persisted, and only encrypted.
"""
import os
from functools import lru_cache
from cryptography.fernet import Fernet


@lru_cache
def _fernet() -> Fernet:
    key = os.environ["BROKER_CREDENTIAL_ENCRYPTION_KEY"]
    return Fernet(key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()
