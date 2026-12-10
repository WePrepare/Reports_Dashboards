"""M12 → ledger. M12 is not built, so these pin the contract this adapter
accepts (spec §5 `FusedAssessment`, M12 FR-12.9 dispositions)."""

from __future__ import annotations

import copy
import uuid

import pytest
from ai_core.service import headers as service_headers
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlmodel import Session

from backend_M19_Reports_Dashboards import adapters, ledger

from .conftest import DictStore, make_entry

EXTRACTORS = {"prosody": "0.3.1", "disfluency": "0.2.0"}


def delivery(store: DictStore, key="delivery.fluency", value=3.4, disposition="scored") -> dict:
    e = make_entry(
        store, kind="delivery_signal", key=key, value=value, artifact_type="audio",
        disposition="scored" if isinstance(value, float) else "suppressed",
    )
    d = e.model_dump(mode="json", exclude={"id"})
    d["disposition"] = disposition
    d["versions"]["extractor_versions"] = EXTRACTORS
    d["computed_at"] = "2026-12-10T10:00:00+00:00"
    return d


def test_ingest_keeps_each_disposition(db: Session, store: DictStore) -> None:
    base = delivery(store)
    rows = [
        {**base, "claim_key": "delivery.fluency", "disposition": "scored"},
        {**base, "claim_key": "delivery.presence", "disposition": "coaching"},
        {**base, "claim_key": "delivery.clarity", "disposition": "diagnostic"},
        {**base, "claim_key": "channel.visual", "value": "camera was backlit",
         "disposition": "suppressed"},
    ]
    r = adapters.ingest_m12(db, rows)
    assert (r.appended, r.rejected) == (4, [])
    sid = uuid.UUID(base["session_id"])
    got = {x.claim_key: x for x in ledger.for_session(db, sid, include_diagnostic=True)}
    assert got["delivery.presence"].disposition == "coaching"
    assert got["channel.visual"].value_text == "camera was backlit"
    assert got["channel.visual"].value_num is None


def test_diagnostic_is_not_served_by_default(db: Session, store: DictStore) -> None:
    base = delivery(store, disposition="diagnostic")
    adapters.ingest_m12(db, [base])
    sid = uuid.UUID(base["session_id"])
    assert ledger.for_session(db, sid) == []
    assert len(ledger.for_session(db, sid, include_diagnostic=True)) == 1


def test_student_never_sees_diagnostic_but_admin_does(
    client: TestClient, db: Session, store: DictStore
) -> None:
    visible = delivery(store, key="delivery.fluency")
    hidden = {**visible, "claim_key": "delivery.clarity", "disposition": "diagnostic"}
    adapters.ingest_m12(db, [visible, hidden])
    sid, cand = visible["session_id"], visible["candidate_id"]
    student = {"X-Role": "student", "X-Candidate-Id": cand}
    keys = [e["claim_key"] for e in client.get(f"/v1/ledger/{sid}", headers=student).json()]
    assert keys == ["delivery.fluency"]
    admin = {"X-Role": "admin", "X-Candidate-Id": "ops"}
    keys = [e["claim_key"] for e in client.get(f"/v1/ledger/{sid}", headers=admin).json()]
    assert sorted(keys) == ["delivery.clarity", "delivery.fluency"]
    hidden_id = ledger.for_session(db, uuid.UUID(sid), include_diagnostic=True)
    hidden_id = next(r.id for r in hidden_id if r.disposition == "diagnostic")
    assert client.get(f"/v1/ledger/entry/{hidden_id}/evidence", headers=student).status_code == 404


def test_suppressed_signal_cannot_carry_a_number(db: Session, store: DictStore) -> None:
    bad = delivery(store, disposition="suppressed", value=3.0)
    r = adapters.ingest_m12(db, [bad])
    assert r.appended == 0 and "suppressed" in r.rejected[0].reason


def test_scored_signal_needs_a_number() -> None:
    with pytest.raises(ValidationError, match="numeric"):
        ledger.LedgerEntryIn.model_validate(
            {**delivery(DictStore(), value="n/a", disposition="scored")}
        )


def test_delivery_without_disposition_is_rejected(db: Session, store: DictStore) -> None:
    bad = delivery(store)
    del bad["disposition"]
    r = adapters.ingest_m12(db, [bad])
    assert r.appended == 0 and "disposition" in r.rejected[0].reason


def test_disposition_on_other_claims_is_rejected(db: Session, store: DictStore) -> None:
    d = make_entry(store).model_dump(mode="json", exclude={"id"})
    d["disposition"] = "scored"
    r = adapters.ingest_m13(db, [d])
    assert r.appended == 0 and "disposition applies to delivery_signal" in r.rejected[0].reason


def test_missing_extractor_versions_is_rejected(db: Session, store: DictStore) -> None:
    bad = delivery(store)
    bad["versions"]["extractor_versions"] = None
    r = adapters.ingest_m12(db, [bad])
    assert r.appended == 0 and "extractor_versions" in r.rejected[0].reason


def test_replay_noop_and_disposition_change_supersedes(db: Session, store: DictStore) -> None:
    row = delivery(store, disposition="coaching")
    adapters.ingest_m12(db, [row])
    assert adapters.ingest_m12(db, [copy.deepcopy(row)]).unchanged == 1
    promoted = {**row, "disposition": "scored", "computed_at": "2026-12-11T10:00:00+00:00"}
    r = adapters.ingest_m12(db, [promoted])
    assert r.superseded == 1
    [live] = ledger.for_session(db, uuid.UUID(row["session_id"]))
    assert live.disposition == "scored"


def test_disposition_is_immutable(db: Session, store: DictStore) -> None:
    from sqlalchemy import update
    from sqlalchemy.exc import DatabaseError

    from backend_M19_Reports_Dashboards.models import LedgerRow

    adapters.ingest_m12(db, [delivery(store, disposition="coaching")])
    with pytest.raises(DatabaseError, match="append-only"):
        db.execute(update(LedgerRow).values(disposition="scored"))
    db.rollback()


def test_fused_assessment_maps_to_entries(db: Session, store: DictStore) -> None:
    base = delivery(store)
    fused = {
        "delivery_subscores": {"fluency": 3.4, "presence": 2.0, "structure": 3.0},
        "dispositions": {"fluency": "scored", "presence": "coaching"},  # structure unlabelled
        "suppressed_channels": ["visual"],
        "suppression_reasons": {"visual": "camera was backlit"},
    }
    entries = adapters.fused_to_entries(
        fused,
        candidate_id=uuid.UUID(base["candidate_id"]),
        session_id=uuid.UUID(base["session_id"]),
        turn_id=None,
        evidence=base["evidence"],
        versions=base["versions"],
    )
    by = {e["claim_key"]: e for e in entries}
    assert by["delivery.structure"]["disposition"] == "diagnostic"  # unlabelled is not scoreable
    assert by["channel.visual"]["value"] == "camera was backlit"
    r = adapters.ingest_m12(db, entries)
    assert (r.appended, r.rejected) == (4, [])


def test_m12_ingest_route(client: TestClient, store: DictStore) -> None:
    body = {"entries": [delivery(store)]}
    assert client.post("/v1/ledger/ingest/m12", json=body).status_code == 401
    ok = client.post("/v1/ledger/ingest/m12", json=body, headers=service_headers())
    assert ok.status_code == 200 and ok.json()["appended"] == 1
