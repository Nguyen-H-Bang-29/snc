"""Opaque bearer tokens (sessions, invites): random on the wire, SHA-256 at rest."""

from __future__ import annotations

import hashlib
import secrets
from typing import Final

TOKEN_BYTES: Final = 32  # 256 bits of entropy


def new_token() -> str:
    """Opaque URL-safe random token for sessions and invites."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(token: str) -> bytes:
    """SHA-256 of the token; only the hash is stored (a DB leak yields no usable sessions)."""
    return hashlib.sha256(token.encode()).digest()
