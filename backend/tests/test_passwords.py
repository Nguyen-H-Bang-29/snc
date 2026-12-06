"""Password hashing and policy (SPEC v0.9 §4 *Password*). Pure unit tests, no DB."""

from __future__ import annotations

import unicodedata

import pytest
from pydantic import ValidationError

from snc import passwords
from snc.schemas.identity import PasswordResetRedeem, PasswordSet


def test_hash_is_argon2id_phc_with_spec_parameters() -> None:
    """RFC 9106 §4 second option as written in SPEC §4 (m = 64 MiB, t = 3, p = 1)."""
    phc = passwords.hash_password("correct horse battery")

    assert phc.startswith("$argon2id$v=19$m=65536,t=3,p=1$")


def test_verify_round_trip_and_mismatch() -> None:
    phc = passwords.hash_password("correct horse battery")

    assert passwords.verify_password(phc, "correct horse battery")
    assert not passwords.verify_password(phc, "correct horse batterY")


@pytest.mark.parametrize("stored", [None, "", "not-a-phc-string", "$argon2id$v=19$garbage"])
def test_verify_without_a_usable_hash_is_false(stored: str | None) -> None:
    """None = unknown email or no password set: a dummy hash still runs (timing parity)."""
    assert not passwords.verify_password(stored, "whatever password")


def test_vietnamese_input_is_normalised_before_hashing() -> None:
    """iOS and Android keyboards can emit NFC or NFD for the same diacritics; both must match."""
    nfc = unicodedata.normalize("NFC", "Mật khẩu của tôi")
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd

    assert passwords.verify_password(passwords.hash_password(nfc), nfd)


def test_needs_rehash_when_parameters_change() -> None:
    cheap = passwords.hash_password("correct horse battery", params=passwords.TEST_PARAMS)

    assert passwords.needs_rehash(cheap)
    assert not passwords.needs_rehash(passwords.hash_password("correct horse battery"))


@pytest.mark.parametrize("pw", ["password", "PASSWORD1", "qwertyuiop", "Iloveyou"])
def test_common_passwords_are_flagged_case_insensitively(pw: str) -> None:
    assert passwords.is_common(pw)


def test_uncommon_passphrase_is_not_flagged() -> None:
    assert not passwords.is_common("cầu lông thứ bảy 7h")


class TestNewPasswordSchema:
    @pytest.mark.parametrize("pw", ["short7c", "x" * 129])
    def test_length_bounds(self, pw: str) -> None:
        with pytest.raises(ValidationError, match="new_password"):
            PasswordSet.model_validate({"new_password": pw})

    def test_length_counts_normalised_characters(self) -> None:
        """8 code points with combining accents collapse to 4 under NFKC: too short."""
        decomposed = "a\u0301" * 4
        assert len(decomposed) == 8

        with pytest.raises(ValidationError, match="new_password"):
            PasswordSet.model_validate({"new_password": decomposed})

    def test_common_password_rejected(self) -> None:
        with pytest.raises(ValidationError, match="common"):
            PasswordSet.model_validate({"new_password": "Password1"})

    def test_no_composition_rules_and_spaces_kept(self) -> None:
        """NIST SP 800-63B: spaces are part of the secret; the model must not strip them."""
        body = PasswordSet.model_validate({"new_password": "  all lower case words  "})

        assert body.new_password == "  all lower case words  "
        assert body.current_password is None

    def test_redeem_requires_token(self) -> None:
        with pytest.raises(ValidationError, match="token"):
            PasswordResetRedeem.model_validate({"new_password": "long enough phrase"})
