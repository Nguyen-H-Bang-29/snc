"""Bill split (SPEC §4 *Money*): largest-remainder method at 1,000 ₫ granularity.

Hamilton's method (largest remainder; Balinski & Young, *Fair Representation*, 2nd ed., 2001,
ch. 2) apportions ``K = total // 1000`` chunks by units: each participant gets ``floor(K·u/U)``
chunks, and the ``K - Σ floor`` leftover chunks go to the largest remainders ``(K·u) mod U``, ties
to the earliest participant. The sub-1,000 ₫ residue ``total mod 1000`` is the creditor's.
Integer arithmetic only.

Invariant: ``Σ amounts + residue = total``, and every amount is a multiple of 1,000 ₫.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

GRAIN: Final = 1000


@dataclass(frozen=True, slots=True)
class Split:
    amounts: tuple[int, ...]  # same order as the units given
    residue: int  # absorbed by the creditor (0 ≤ residue < GRAIN)


def equal(total: int, units: Sequence[int]) -> Split:
    if total < 1 or not units or any(u < 1 for u in units):
        raise ValueError("total ≥ 1 and at least one participant with units ≥ 1 are required")
    chunks, residue = divmod(total, GRAIN)
    whole = sum(units)
    base = [chunks * u // whole for u in units]
    remainders = [chunks * u % whole for u in units]
    leftover = chunks - sum(base)
    # Largest remainder first; ties to the earliest participant (stable on index).
    order = sorted(range(len(units)), key=lambda i: (-remainders[i], i))
    for i in order[:leftover]:
        base[i] += 1
    return Split(amounts=tuple(b * GRAIN for b in base), residue=residue)
