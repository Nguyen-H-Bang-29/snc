"""Password hashing and policy (SPEC §4 *Password*).

Hashing: Argon2id (RFC 9106) via argon2-cffi. The PHC string stores the parameters, so raising
them later only needs ``needs_rehash`` on the next successful login. Argon2 is CPU- and
memory-bound (~64 MiB per call), so async callers use the ``*_async`` wrappers, which run in
Starlette's threadpool instead of blocking the event loop, at most ``MAX_CONCURRENT_HASHES`` at a
time.

Policy: NIST SP 800-63B §3.1.1.2 (rev. 4: §5.1.1.2): 8-128 characters, no composition rules,
reject known-common passwords. Input is NFKC-normalised before hashing (same section: "Unicode
characters SHOULD be normalized"), so a Vietnamese password typed with precomposed (NFC) or
combining (NFD) diacritics, as different phone keyboards emit, verifies either way.
"""

from __future__ import annotations

import asyncio
import contextlib
import unicodedata
from functools import cache
from importlib import resources
from typing import Final

from argon2 import Parameters, PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.profiles import CHEAPEST
from starlette.concurrency import run_in_threadpool

MIN_LENGTH: Final = 8
MAX_LENGTH: Final = 128

# SPEC §4: m = 64 MiB, t = 3, p = 1. (RFC 9106 §4's second option says p = 4; see SPEC.)
PARAMS: Parameters = Parameters(
    type=Type.ID,
    version=19,
    salt_len=16,
    hash_len=32,
    time_cost=3,
    memory_cost=64 * 1024,  # KiB
    parallelism=1,
)
TEST_PARAMS: Final = CHEAPEST
"""For tests only: hashes in microseconds. Never use for stored passwords."""


# argon2's Parameters is an unfrozen dataclass (unhashable), so caches key on its fields.
_Key = tuple[Type, int, int, int, int, int, int]


def _key(p: Parameters) -> _Key:
    return (p.type, p.version, p.salt_len, p.hash_len, p.time_cost, p.memory_cost, p.parallelism)


@cache
def _hasher_for(key: _Key) -> PasswordHasher:
    type_, version, salt_len, hash_len, time_cost, memory_cost, parallelism = key
    return PasswordHasher.from_parameters(
        Parameters(
            type=type_,
            version=version,
            salt_len=salt_len,
            hash_len=hash_len,
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
        )
    )


def _hasher(params: Parameters) -> PasswordHasher:
    return _hasher_for(_key(params))


@cache
def _dummy_hash_for(key: _Key) -> str:
    return _hasher_for(key).hash("dummy password for timing parity")


def _dummy_hash(params: Parameters) -> str:
    return _dummy_hash_for(_key(params))


def normalize(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def hash_password(password: str, *, params: Parameters | None = None) -> str:
    """PHC string (``$argon2id$v=19$m=...,t=...,p=...$salt$hash``)."""
    return _hasher(params or PARAMS).hash(normalize(password))


def verify_password(stored: str | None, password: str) -> bool:
    """Constant-work check: with no usable stored hash (unknown email, no password set,
    corrupt row) a dummy hash is verified anyway, so timing does not reveal accounts."""
    candidate = normalize(password)
    hasher = _hasher(PARAMS)
    if stored:
        try:
            return hasher.verify(stored, candidate)
        except VerifyMismatchError:
            return False
        except (InvalidHashError, VerificationError):
            pass  # corrupt row: fall through so the work done still matches a real verify
    with contextlib.suppress(VerifyMismatchError):
        hasher.verify(_dummy_hash(PARAMS), candidate)
    return False


def needs_rehash(stored: str) -> bool:
    return _hasher(PARAMS).check_needs_rehash(stored)


MAX_CONCURRENT_HASHES: Final = 4
"""Each Argon2 call holds m = 64 MiB; 4 at once caps it at 256 MiB on a small VPS, whatever the
threadpool size (~40). Excess callers queue here instead of in memory."""
_slots = asyncio.Semaphore(MAX_CONCURRENT_HASHES)


async def hash_password_async(password: str) -> str:
    async with _slots:
        return await run_in_threadpool(hash_password, password)


async def verify_password_async(stored: str | None, password: str) -> bool:
    async with _slots:
        return await run_in_threadpool(verify_password, stored, password)


@cache
def _common() -> frozenset[str]:
    """SecLists 10k-most-common (danielmiessler/SecLists, MIT), casefolded."""
    text = resources.files("snc.data").joinpath("common_passwords.txt").read_text("ascii")
    return frozenset(line.strip().casefold() for line in text.splitlines() if line.strip())


def is_common(password: str) -> bool:
    """Case-insensitive, so ``Password1`` is caught along with ``password1``."""
    return normalize(password).casefold() in _common()


def check_new_password(password: str) -> str:
    """Pydantic AfterValidator for passwords being set: SPEC §4 policy on the NFKC form, so the
    length counts what is hashed (8 code points of letter + combining accent are 4 characters).
    Returns the normalised text; hashing normalises again, which is idempotent."""
    normalized = normalize(password)
    if not MIN_LENGTH <= len(normalized) <= MAX_LENGTH:
        raise ValueError(f"password must be {MIN_LENGTH}-{MAX_LENGTH} characters")
    if normalized.casefold() in _common():
        raise ValueError("password is too common; choose a longer, less predictable phrase")
    return normalized
