"""Shape-level request validation (no DB)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from snc.schemas.bills import Bank, BillDraft, SharePayment, VietQr
from snc.schemas.common import UserRef
from snc.schemas.events import EventCreate, EventPatch, Rsvp
from snc.schemas.identity import MePatch

ICT = timezone(timedelta(hours=7))  # Asia/Ho_Chi_Minh, no DST


def _draft(**overrides: object) -> str:
    base: dict[str, object] = {
        "title": "Sân 3",
        "total_vnd": 300_000,
        "split": "equal",
        "participants": [{"user_id": str(uuid4())}, {"user_id": str(uuid4())}],
    }
    return json.dumps(base | overrides)


class TestBillDraft:
    def test_equal_split_minimal(self) -> None:
        draft = BillDraft.model_validate_json(_draft())

        assert [p.units for p in draft.participants] == [1, 1]

    def test_creditor_is_not_choosable(self) -> None:
        """v0.6: the caller is always the creditor, so creditor_id is an unknown field."""
        with pytest.raises(ValidationError, match="creditor_id"):
            BillDraft.model_validate_json(_draft(creditor_id=str(uuid4())))

    def test_duplicate_participants_rejected(self) -> None:
        uid = str(uuid4())
        with pytest.raises(ValidationError, match="unique"):
            BillDraft.model_validate_json(_draft(participants=[{"user_id": uid}, {"user_id": uid}]))

    def test_exact_split_must_sum_to_total(self) -> None:
        parts = [
            {"user_id": str(uuid4()), "amount_vnd": 100_000},
            {"user_id": str(uuid4()), "amount_vnd": 150_000},
        ]
        with pytest.raises(ValidationError, match="sum"):
            BillDraft.model_validate_json(_draft(split="exact", participants=parts))

    def test_exact_split_requires_every_amount(self) -> None:
        parts = [{"user_id": str(uuid4()), "amount_vnd": 300_000}, {"user_id": str(uuid4())}]
        with pytest.raises(ValidationError, match="amount_vnd"):
            BillDraft.model_validate_json(_draft(split="exact", participants=parts))

    @pytest.mark.parametrize("total", [0, 1.5, "300000", 10**13])
    def test_total_must_be_positive_integer_vnd(self, total: object) -> None:
        with pytest.raises(ValidationError):
            BillDraft.model_validate_json(_draft(total_vnd=total))


class TestEventCreate:
    def test_activity_defaults_to_badminton(self) -> None:
        ev = EventCreate.model_validate_json(
            '{"title": "T", "starts_at": "2026-12-06T19:00:00+07:00", "location": "Sân A"}'
        )

        assert ev.activity == "Cầu lông"

    def test_naive_timestamp_rejected(self) -> None:
        with pytest.raises(ValidationError, match="offset"):
            EventCreate.model_validate_json(
                '{"title": "T", "starts_at": "2026-12-06T19:00:00", "location": "Sân A"}'
            )

    @pytest.mark.parametrize("field", ["rsvp_cutoff"])
    def test_deferred_time_fields_are_unknown(self, field: str) -> None:
        """v0.7 defers the RSVP cutoff, so it is rejected like any unknown field (the end time
        came back in v0.22)."""
        with pytest.raises(ValidationError, match=field):
            EventCreate.model_validate_json(
                '{"title": "T", "location": "L", "starts_at": "2026-12-06T19:00:00+07:00",'
                f' "{field}": "2026-12-06T18:00:00+07:00"}}'
            )

    def test_repeat_weeks_defaults_to_none(self) -> None:
        ev = EventCreate.model_validate_json(
            '{"title": "T", "starts_at": "2026-12-06T19:00:00+07:00", "location": "L"}'
        )

        assert ev.repeat_weeks == 0

    @pytest.mark.parametrize("weeks", [4, 8, 12])
    def test_repeat_weeks_accepts_offered_choices(self, weeks: int) -> None:
        ev = EventCreate.model_validate_json(
            '{"title": "T", "starts_at": "2026-12-06T19:00:00+07:00", "location": "L",'
            f' "repeat_weeks": {weeks}}}'
        )

        assert ev.repeat_weeks == weeks

    @pytest.mark.parametrize("weeks", ["1", "-4", "13", '"4"'])
    def test_repeat_weeks_rejects_other_values(self, weeks: str) -> None:
        with pytest.raises(ValidationError, match="repeat_weeks"):
            EventCreate.model_validate_json(
                '{"title": "T", "starts_at": "2026-12-06T19:00:00+07:00", "location": "L",'
                f' "repeat_weeks": {weeks}}}'
            )


class TestPatches:
    def test_empty_patch_rejected(self) -> None:
        with pytest.raises(ValidationError, match="at least one"):
            MePatch.model_validate_json("{}")

    def test_bank_null_is_distinguishable_from_absent(self) -> None:
        patch = MePatch.model_validate_json('{"bank": null}')

        assert "bank" in patch.model_fields_set
        assert patch.bank is None

    def test_display_name_cannot_be_null(self) -> None:
        with pytest.raises(ValidationError, match="display_name"):
            MePatch.model_validate_json('{"display_name": null}')

    def test_event_patch_capacity_may_be_cleared(self) -> None:
        patch = EventPatch.model_validate_json('{"capacity": null}')

        assert patch.capacity is None

    def test_event_patch_end_null_clears_and_differs_from_absent(self) -> None:
        cleared = EventPatch.model_validate_json('{"ends_at": null}')
        untouched = EventPatch.model_validate_json('{"title": "T"}')

        assert "ends_at" in cleared.model_fields_set
        assert "ends_at" not in untouched.model_fields_set

    def test_event_patch_cannot_repeat(self) -> None:
        """Copies are made only on create; a patch edits one event (no series, SPEC B1)."""
        with pytest.raises(ValidationError, match="repeat_weeks"):
            EventPatch.model_validate_json('{"repeat_weeks": 4}')

    def test_event_patch_title_cannot_be_null(self) -> None:
        with pytest.raises(ValidationError, match="title"):
            EventPatch.model_validate_json('{"title": null}')


def test_timestamps_serialize_as_utc() -> None:
    rsvp = Rsvp(
        user=UserRef(id=uuid4(), display_name="A", active=True),
        guests=0,
        units=1,
        status="going",
        joined_at=datetime(2026, 12, 6, 19, 0, tzinfo=ICT),
        left_at=None,
    )

    dumped = rsvp.model_dump(mode="json")

    assert dumped["joined_at"] == "2026-12-06T12:00:00+00:00"
    assert datetime.fromisoformat(dumped["joined_at"]).tzinfo == UTC


class TestSharePayment:
    _QR = VietQr(
        payload="000201",
        bank=Bank(bin="970436", code="VCB", short_name="Vietcombank", name="Vietcombank"),
        account_no="0123",
        account_name="NGUYEN VAN A",
    )

    def test_vietqr_method_carries_payload_only(self) -> None:
        p = SharePayment(
            method="vietqr", amount_vnd=50_000, memo="SNC B1 AN", vietqr=self._QR, image_url=None
        )

        assert p.vietqr is not None
        assert p.image_url is None

    @pytest.mark.parametrize(
        ("method", "with_qr", "image_url"),
        [("vietqr", False, None), ("image", True, "/api/users/x/pay-qr"), ("image", False, None)],
    )
    def test_method_and_fields_must_agree(
        self, method: str, with_qr: bool, image_url: str | None
    ) -> None:
        with pytest.raises(ValidationError, match="iff"):
            SharePayment.model_validate(
                {
                    "method": method,
                    "amount_vnd": 1000,
                    "memo": "SNC B1",
                    "vietqr": self._QR if with_qr else None,
                    "image_url": image_url,
                }
            )


# ---------------------------------------------------------------- python mode (FastAPI's path)
def test_request_models_accept_json_strings_in_python_mode() -> None:
    """FastAPI hands RequestModel the parsed dict, not the JSON text: strict datetime/UUID
    fields must still accept their ISO string forms."""
    event = EventCreate.model_validate(
        {"title": "T", "starts_at": "2026-12-06T19:00:00+07:00", "location": "L"}
    )
    bill = BillDraft.model_validate(
        {
            "title": "B",
            "total_vnd": 100_000,
            "event_id": "00000000-0000-0000-0000-000000000001",
            "split": "equal",
            "participants": [{"user_id": "00000000-0000-0000-0000-000000000002"}],
        }
    )
    assert event.starts_at.utcoffset() is not None
    assert str(bill.participants[0].user_id).endswith("0002")
