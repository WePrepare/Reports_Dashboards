"""M02 coverage → ledger. Rows are in the shape of M02's `coverage_ledger` table."""

from __future__ import annotations

import uuid

from ai_core.service import headers as service_headers
from fastapi.testclient import TestClient
from sqlmodel import Session

from backend_M19_Reports_Dashboards import adapters, ledger

from .conftest import DictStore, make_entry

JD = uuid.uuid4()


def turn_with_evidence(db: Session, store: DictStore):
    """A turn whose M13 entry (and so its evidence) is already in the ledger."""
    e = make_entry(store)
    e = e.model_copy(update={"turn_id": e.evidence[0].turn_id})
    adapters.ingest_m13(db, [e.model_dump(mode="json", exclude={"id"})])
    return e.session_id, e.candidate_id, e.evidence[0].turn_id


def row(session, cand, turn, state, score=None, req="R-3", at="2026-12-10T10:00:00+00:00"):
    return {
        "session_id": str(session), "candidate_id": str(cand), "jd_id": str(JD),
        "requirement_id": req, "turn_id": str(turn) if turn else None,
        "state": state, "score": score, "updated_at": at,
    }


def coverage(db, session):
    return {r.claim_key: r for r in ledger.for_session(db, session, "coverage")}


def test_asked_then_scored_supersedes_and_keeps_evidence(db, store) -> None:
    s, c, t = turn_with_evidence(db, store)
    key = adapters.coverage_key(JD, "R-3")
    r = adapters.ingest_m02(db, [row(s, c, t, "asked")])
    assert (r.appended, r.rejected) == (1, [])
    assert coverage(db, s)[key].value_text == "asked"
    r = adapters.ingest_m02(db, [row(s, c, t, "scored", 0.75, at="2026-12-10T10:09:00+00:00")])
    assert r.superseded == 1
    live = coverage(db, s)[key]
    assert live.value_num == 0.75 and live.value_text is None
    assert live.evidence and live.evidence[0]["span"]["quote"]


def test_within_a_batch_the_furthest_state_wins(db, store) -> None:
    s, c, t = turn_with_evidence(db, store)
    rows = [row(s, c, t, "scored", 0.5), row(s, c, t, "asked"), row(s, c, t, "answered")]
    r = adapters.ingest_m02(db, rows)
    assert r.appended == 1
    assert coverage(db, s)[adapters.coverage_key(JD, "R-3")].value_num == 0.5


def test_late_older_state_does_not_move_a_scored_turn_back(db, store) -> None:
    s, c, t = turn_with_evidence(db, store)
    adapters.ingest_m02(db, [row(s, c, t, "scored", 0.5)])
    late = row(s, c, t, "answered", at="2026-12-10T11:00:00+00:00")
    r = adapters.ingest_m02(db, [late])
    assert (r.superseded, r.unchanged) == (0, 1)
    assert coverage(db, s)[adapters.coverage_key(JD, "R-3")].value_num == 0.5


def test_replay_is_a_no_op(db, store) -> None:
    s, c, t = turn_with_evidence(db, store)
    rows = [row(s, c, t, "asked")]
    adapters.ingest_m02(db, rows)
    assert adapters.ingest_m02(db, rows).unchanged == 1


def test_planned_rows_are_ignored_not_rejected(db, store) -> None:
    s, c, t = turn_with_evidence(db, store)
    r = adapters.ingest_m02(db, [row(s, c, None, "planned", req="R-9")])
    assert (r.ignored, r.appended, r.rejected) == (1, 0, [])


def test_turn_without_evidence_is_retryable(db, store) -> None:
    s, c = uuid.uuid4(), uuid.uuid4()
    r = adapters.ingest_m02(db, [row(s, c, uuid.uuid4(), "asked")])
    assert r.appended == 0
    assert r.rejected[0].retryable and "no evidence" in r.rejected[0].reason


def test_supplied_evidence_is_used_when_the_ledger_has_none(db, store) -> None:
    donor = make_entry(store)  # only for a valid evidence ref; never ingested
    ref = donor.evidence[0].model_dump(mode="json")
    s, c, t = donor.session_id, donor.candidate_id, donor.evidence[0].turn_id
    r = adapters.ingest_m02(db, [row(s, c, t, "asked")], evidence_by_turn={str(t): [ref]})
    assert r.appended == 1


def test_bad_rows_are_rejected_with_their_own_index(db, store) -> None:
    s, c, t = turn_with_evidence(db, store)
    rows = [
        row(s, c, t, "asked"),
        row(s, c, t, "bogus", req="R-4"),
        row(s, c, None, "asked", req="R-5"),
        row(s, c, t, "scored", None, req="R-6"),
        {"state": "asked"},
    ]
    r = adapters.ingest_m02(db, rows)
    assert r.appended == 1
    assert sorted(x.index for x in r.rejected) == [1, 2, 3, 4]
    assert not any(x.retryable for x in r.rejected)


def test_same_requirement_id_in_two_postings_stays_separate(db, store) -> None:
    s, c, t = turn_with_evidence(db, store)
    other = {**row(s, c, t, "asked"), "jd_id": str(uuid.uuid4())}
    r = adapters.ingest_m02(db, [row(s, c, t, "asked"), other])
    assert r.appended == 2


def test_route_is_service_only(client: TestClient, db, store) -> None:
    s, c, t = turn_with_evidence(db, store)
    body = {"rows": [row(s, c, t, "asked")]}
    assert client.post("/v1/ledger/ingest/m02", json=body).status_code == 401
    ok = client.post("/v1/ledger/ingest/m02", json=body, headers=service_headers())
    assert ok.status_code == 200 and ok.json()["appended"] == 1
