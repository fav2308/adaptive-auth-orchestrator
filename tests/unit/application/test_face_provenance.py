"""Face enrollment provenance: was the enrolled face checked against the bureau (ADR-0031)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from orchestrator.adapters.factor_simulators import BiometricsSimulator
from orchestrator.domain.factor_results import FaceEnrollment, bureau_checked_iso
from tests.unit.application.test_provider_calls import (
    POLICY_V4,
    _lake,
    _profile_change,
    _runtime,
)

CHECKED_AT = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)


def test_only_an_enrolled_face_can_be_bureau_checked() -> None:
    assert FaceEnrollment(enrolled=True, bureau_checked_at=CHECKED_AT).bureau_checked
    assert not FaceEnrollment(enrolled=True).bureau_checked
    with pytest.raises(ValidationError, match="only an enrolled face"):
        FaceEnrollment(enrolled=False, bureau_checked_at=CHECKED_AT)
    with pytest.raises(ValidationError):
        FaceEnrollment(enrolled=True, bureau_checked_at=datetime(2026, 12, 17))  # naive
    assert bureau_checked_iso(None) is None
    assert bureau_checked_iso(FaceEnrollment(enrolled=True)) is None
    assert bureau_checked_iso(FaceEnrollment(enrolled=True, bureau_checked_at=CHECKED_AT)) == (
        "2026-12-17T09:00:00+00:00"
    )


async def test_the_simulator_reports_the_provenance() -> None:
    sim = BiometricsSimulator(
        not_enrolled=frozenset({"subj-none"}), bureau_checked={"subj-new": CHECKED_AT}
    )
    assert await sim.enrollment("subj-new") == FaceEnrollment(
        enrolled=True, bureau_checked_at=CHECKED_AT
    )
    assert await sim.enrollment("subj-old") == FaceEnrollment(enrolled=True)  # D-i
    assert await sim.enrollment("subj-none") == FaceEnrollment(enrolled=False)


async def test_provenance_in_the_audit_the_lake_and_inspect(tmp_path: Path) -> None:
    runtime = _runtime(POLICY_V4)
    await runtime.decisions.decide(_profile_change("subj-demo-bureau-checked"))
    await runtime.decisions.decide(_profile_change("subj-synthetic-0001"))
    await runtime.decisions.decide(_profile_change("subj-demo-no-face"))

    views = {v.event_id: v for v in await runtime.inspection.recent_decisions()}
    entries = [e for e in await runtime.inspection.audit.read() if e.type == "decision"]
    sections = [e.payload["face_enrollment"] for e in entries]
    assert [(s["enrolled"], s["bureau_checked_at"]) for s in sections] == [
        (True, "2026-12-17T09:00:00+00:00"),
        (True, None),
        (False, None),
    ]
    checked = views[str(entries[0].event_id)]
    assert checked.face_enrolled is True
    assert checked.face_bureau_checked_at == "2026-12-17T09:00:00+00:00"
    assert views[str(entries[2].event_id)].face_enrolled is False

    lake = await _lake(runtime, tmp_path)
    rows = lake.execute(
        "SELECT subject_id, face_enrolled, face_bureau_checked_at FROM decisions "
        "ORDER BY audit_sequence"
    ).fetchall()
    assert rows == [
        ("subj-demo-bureau-checked", True, CHECKED_AT),
        ("subj-synthetic-0001", True, None),
        ("subj-demo-no-face", False, None),
    ]


async def test_no_lookup_no_provenance(tmp_path: Path) -> None:
    runtime = _runtime()  # policy-v1: no face enrollment rule
    await runtime.decisions.decide(_profile_change("subj-demo-bureau-checked"))
    [view] = await runtime.inspection.recent_decisions()
    assert view.face_enrolled is None and view.face_bureau_checked_at is None
    lake = await _lake(runtime, tmp_path)
    assert lake.execute("SELECT face_enrolled FROM decisions").fetchall() == [(None,)]
