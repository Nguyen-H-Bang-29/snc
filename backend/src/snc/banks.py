"""NAPAS bank list for VietQR: the committed snapshot ``data/banks.json`` (see data/README.md).

Loaded once and validated, so a bad hand refresh fails on first use with a clear error.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class BankEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bin: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    code: Annotated[str, Field(min_length=1)]
    short_name: Annotated[str, Field(min_length=1)]
    name: Annotated[str, Field(min_length=1)]


class _Snapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    fetched: str
    filter: str
    banks: Annotated[list[BankEntry], Field(min_length=1)]


_ADAPTER = TypeAdapter(_Snapshot)


@cache
def all_banks() -> tuple[BankEntry, ...]:
    text = resources.files("snc.data").joinpath("banks.json").read_text(encoding="utf-8")
    snapshot = _ADAPTER.validate_python(json.loads(text))
    bins = [b.bin for b in snapshot.banks]
    if len(set(bins)) != len(bins):
        raise ValueError("banks.json has duplicate BINs")
    return tuple(snapshot.banks)


@cache
def by_bin() -> dict[str, BankEntry]:
    return {b.bin: b for b in all_banks()}
