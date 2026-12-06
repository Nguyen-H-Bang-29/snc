"""Pure bill building blocks: split (SPEC §4 Money), ASCII fold and VietQR (SPEC §4 VietQR)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from snc import split, vietqr
from snc.textfold import ascii_upper


# ---------------------------------------------------------------- split
@given(
    total=st.integers(min_value=1, max_value=10**12),
    units=st.lists(st.integers(min_value=1, max_value=100), min_size=1, max_size=100),
)
def test_split_invariant(total: int, units: list[int]) -> None:
    s = split.equal(total, units)
    assert sum(s.amounts) + s.residue == total
    assert all(a % split.GRAIN == 0 for a in s.amounts)
    assert 0 <= s.residue < split.GRAIN
    # Hamilton quota rule: each share is within one chunk of its exact quota.
    chunks = total // split.GRAIN
    for a, u in zip(s.amounts, units, strict=True):
        exact = chunks * u / sum(units)
        assert exact - 1 < a / split.GRAIN < exact + 1


def test_split_examples() -> None:
    assert split.equal(100_000, [1, 1, 1]) == split.Split((34_000, 33_000, 33_000), 1_000 * 0)
    assert split.equal(100_500, [1, 1, 1]) == split.Split((34_000, 33_000, 33_000), 500)
    # units weight it: 2 + 1 + 1 of 250k
    assert split.equal(250_000, [2, 1, 1]).amounts == (125_000, 63_000, 62_000)
    # ties go to the earliest participant
    assert split.equal(2_000, [1, 1, 1]).amounts == (1_000, 1_000, 0)
    assert split.equal(999, [1]) == split.Split((0,), 999)


@pytest.mark.parametrize("units", [[], [0], [1, -1]])
def test_split_rejects_bad_units(units: list[int]) -> None:
    with pytest.raises(ValueError, match="participant"):
        split.equal(1_000, units)


# ---------------------------------------------------------------- fold + memo
@pytest.mark.parametrize(
    ("name", "folded"),
    [
        ("Nguyễn Thị Ánh Đào", "NGUYEN THI ANH DAO"),
        ("đặng  văn-đức", "DANG VAN DUC"),
        ("Bang 😀 #2", "BANG 2"),
        ("😀", ""),
        ("  Lê\tHữu  ", "LE HUU"),
    ],
)
def test_ascii_upper(name: str, folded: str) -> None:
    assert ascii_upper(name) == folded


@pytest.mark.parametrize(
    ("no", "name", "memo"),
    [
        (12, "Minh", "SNC B12 MINH"),
        (12, "Nguyễn Thị Ánh Đào", "SNC B12 NGUYEN THI ANH DA"),  # cut at 25
        (12345, "Nguyễn Văn A", "SNC B12345 NGUYEN VAN A"),
        (7, "Lê Thị Bích Ngọc Hà", "SNC B7 LE THI BICH NGOC HA"[:25].rstrip()),
        (12, "😀", "SNC B12"),  # name folds to nothing
        (1234567, "Trần Văn Bình", "SNC B1234567 TRAN VAN BIN"),  # exactly 25
        (
            123456,
            "Abcdefghijkl Mnò",
            "SNC B123456 ABCDEFGHIJKL",
        ),  # cut on a space: no trailing space
    ],
)
def test_memo(no: int, name: str, memo: str) -> None:
    got = vietqr.memo(no, name)
    assert got == memo
    assert len(got) <= vietqr.MEMO_MAX
    assert got == got.strip()
    assert got.isascii()


# ---------------------------------------------------------------- VietQR
def test_crc_check_value() -> None:
    assert vietqr.crc16("123456789") == "29B1"  # CRC-16/CCITT-FALSE catalogue check value


def _parse(s: str) -> dict[str, str]:
    out: dict[str, str] = {}
    i = 0
    while i < len(s):
        tag, n = s[i : i + 2], int(s[i + 2 : i + 4])
        out[tag] = s[i + 4 : i + 4 + n]
        i += 4 + n
    return out


def test_payload_structure_and_crc() -> None:
    p = vietqr.payload(
        bin_="970436", account_no="0011001234567", amount_vnd=125_000, purpose="SNC B12 MINH"
    )
    top = _parse(p)
    assert list(top) == ["00", "01", "38", "53", "54", "58", "62", "63"]
    assert (top["00"], top["01"], top["53"], top["54"], top["58"]) == (
        "01", "12", "704", "125000", "VN",
    )  # fmt: skip
    acct = _parse(top["38"])
    assert acct == {
        "00": "A000000727",
        "01": "00069704360113" + "0011001234567",
        "02": "QRIBFTTA",
    }
    assert _parse(top["62"]) == {"08": "SNC B12 MINH"}
    assert top["63"] == vietqr.crc16(p[:-4])
    assert p == (
        "00020101021238570010A000000727012700069704360113001100123456702"
        "08QRIBFTTA530370454061250005802VN621608" + "12SNC B12 MINH" + "6304" + top["63"]
    ).replace("621608" + "12", "6216" + "0812")


def test_payload_rejects_non_ascii_and_empty() -> None:
    with pytest.raises(ValueError, match="ASCII"):
        vietqr.payload(bin_="970436", account_no="1", amount_vnd=1, purpose="Đào")
    with pytest.raises(ValueError, match="negative"):
        vietqr.payload(bin_="970436", account_no="1", amount_vnd=-1, purpose="x")
    with pytest.raises(ValueError, match="bad tag"):
        vietqr.tlv("6", "x")


def test_zero_amount_is_a_static_qr_without_tag_54() -> None:
    top = _parse(vietqr.payload(bin_="970436", account_no="1", amount_vnd=0, purpose="SNC B1"))
    assert top["01"] == "11"
    assert "54" not in top
