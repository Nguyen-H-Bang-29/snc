"""The routes FastAPI serves must match docs/openapi.yaml exactly: same (method, path),
same operationId, same success status. Prevents silent drift from the contract."""

from __future__ import annotations

from typing import Any, Final, cast, get_args

import pytest
import yaml
from fastapi import FastAPI

from snc.errors import ProblemCode
from snc.settings import API_PREFIX
from tests.conftest import REPO_ROOT

HTTP_METHODS: Final = frozenset({"get", "post", "put", "patch", "delete"})
Operation = tuple[str, str]  # (METHOD, path without /api)
OpInfo = tuple[str, str]  # (operationId, success status)


def _success_status(op: dict[str, Any]) -> str:
    codes = sorted(str(c) for c in cast("dict[str, Any]", op["responses"]))
    return next(c for c in codes if c.startswith(("2", "3")))


def _index(paths: dict[str, Any], strip_prefix: str = "") -> dict[Operation, OpInfo]:
    out: dict[Operation, OpInfo] = {}
    for raw_path, item in paths.items():
        path = raw_path.removeprefix(strip_prefix)
        for method, op in cast("dict[str, Any]", item).items():
            if method in HTTP_METHODS:
                op_dict = cast("dict[str, Any]", op)
                out[(method.upper(), path)] = (
                    str(op_dict["operationId"]),
                    _success_status(op_dict),
                )
    return out


@pytest.fixture(scope="module")
def spec_ops() -> dict[Operation, OpInfo]:
    doc = yaml.safe_load((REPO_ROOT / "docs" / "openapi.yaml").read_text(encoding="utf-8"))
    return _index(doc["paths"])


@pytest.fixture(scope="module")
def app_ops(app: FastAPI) -> dict[Operation, OpInfo]:
    return _index(app.openapi()["paths"], strip_prefix=API_PREFIX)


def test_every_spec_operation_is_routed(
    spec_ops: dict[Operation, OpInfo], app_ops: dict[Operation, OpInfo]
) -> None:
    assert sorted(spec_ops.keys() - app_ops.keys()) == []


def test_no_undocumented_routes(
    spec_ops: dict[Operation, OpInfo], app_ops: dict[Operation, OpInfo]
) -> None:
    assert sorted(app_ops.keys() - spec_ops.keys()) == []


def test_operation_ids_and_success_status_match(
    spec_ops: dict[Operation, OpInfo], app_ops: dict[Operation, OpInfo]
) -> None:
    mismatched = {k: (spec_ops[k], app_ops[k]) for k in spec_ops if spec_ops[k] != app_ops.get(k)}
    assert mismatched == {}


def test_problem_codes_match_spec() -> None:
    doc = yaml.safe_load((REPO_ROOT / "docs" / "openapi.yaml").read_text(encoding="utf-8"))
    spec_codes = doc["components"]["schemas"]["ProblemCode"]["enum"]
    assert sorted(get_args(ProblemCode)) == sorted(spec_codes)
