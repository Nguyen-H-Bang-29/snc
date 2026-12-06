"""Pure manage-rule logic (SPEC §4), no DB."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

import pytest

from snc.tree import is_strict_ancestor, manages

_NIL: Final = UUID(int=0)


@dataclass(frozen=True, slots=True)
class _Caller:
    path: str
    user_id: UUID = _NIL
    is_root: bool = False
    can_invite: bool = True


@pytest.mark.parametrize(
    ("ancestor", "path", "expected"),
    [
        ("u1", "u1.u2", True),
        ("u1", "u1.u2.u3", True),
        ("u1", "u1", False),  # not strict
        ("u1.u2", "u1", False),  # descendant of target
        ("u1", "u10", False),  # string prefix, not label prefix
        ("u1", "u10.u2", False),
        ("u1.u2", "u1.u20.u3", False),
        ("u1.u2", "u1.u3", False),  # peer
    ],
)
def test_strict_ancestor_is_label_wise(ancestor: str, path: str, expected: bool) -> None:
    assert is_strict_ancestor(ancestor, path) is expected


def test_nobody_manages_themselves() -> None:
    assert manages(_Caller(path="u1.u2"), "u1.u2") is False
