"""M13 → ledger. Payloads are built in the exact shape of M13's
`emit.ledger_entries`: string ids, `value` a float, ISO `computed_at`."""

from __future__ import annotations

import copy
import uuid

import httpx
from ai_core.service import headers as service_headers
from fastapi.testclient import TestClient
from sqlmodel import Session

from backend_M19_Reports_Dashboards import adapters, ledger

from .conftest import DictStore, make_entry


def m13_payload(store: DictStore, keys=("depth", "clarity"), **kw) -> list[dict]:
    base = make_entry(store)
    out = []
    for key in keys:
        e = base.model_copy(update={"claim_key": key, "turn_id": kw.get("turn")})
        d = e.model_dump(mode="json", exclude={"id"})
        d["computed_at"] = "2026-12-10T10:00:00+00:00"
        out.append(d)
    return out


def test_ingest_appends_one_entry_per_dimension(db: Session, store: DictStore) -> None:
    payload = m13_payload(store)
    r = adapters.ingest_m13(db, payload)
    assert (r.appended, r.superseded, r.unchanged, r.rejected) == (2, 0, 0, [])
    sid = uuid.UUID(payload[0]["session_id"])
    assert {x.claim_key for x in ledger.for_session(db, sid)} == {"depth", "clarity"}


def test_replay_is_a_no_op(db: Session, store: DictStore) -> None:
    payload = m13_payload(store)
    adapters.ingest_m13(db, payload)
    again = adapters.ingest_m13(db, copy.deepcopy(payload))
    assert (again.appended, again.unchanged) == (0, 2)
    assert len(ledger.for_session(db, uuid.UUID(payload[0]["session_id"]))) == 2


def test_rescore_supersedes_and_keeps_history(db: Session, store: DictStore) -> None:
    payload = m13_payload(store, keys=("depth",))
    adapters.ingest_m13(db, payload)
    rescored = copy.deepcopy(payload)
    rescored[0]["value"] = 4.0
    rescored[0]["computed_at"] = "2026-12-11T10:00:00+00:00"
    rescored[0]["versions"]["rubric_version"] = "v2.1"
    r = adapters.ingest_m13(db, rescored)
    assert (r.appended, r.superseded) == (0, 1)
    cand = uuid.UUID(payload[0]["candidate_id"])
    assert [h.value_num for h in ledger.history(db, cand, "depth")] == [2.0, 4.0]
    [live] = ledger.for_session(db, uuid.UUID(payload[0]["session_id"]))
    assert live.value_num == 4.0


def test_reevaluation_to_the_same_answer_is_unchanged(db: Session, store: DictStore) -> None:
    payload = m13_payload(store, keys=("depth",))
    adapters.ingest_m13(db, payload)
    later = copy.deepcopy(payload)
    later[0]["computed_at"] = "2026-12-12T10:00:00+00:00"
    r = adapters.ingest_m13(db, later)
    assert (r.superseded, r.unchanged) == (0, 1)


def test_score_without_evidence_is_rejected_with_a_reason(db: Session, store: DictStore) -> None:
    payload = m13_payload(store)
    payload[0]["evidence"] = []
    r = adapters.ingest_m13(db, payload)
    assert r.appended == 1  # the good row is not refused with the bad one
    assert r.rejected[0].index == 0 and "no evidence" in r.rejected[0].reason


def test_non_dimension_claims_are_rejected(db: Session, store: DictStore) -> None:
    payload = m13_payload(store, keys=("depth",))
    payload[0]["claim_kind"] = "integrity_signal"
    r = adapters.ingest_m13(db, payload)
    assert r.appended == 0 and "dimension_score only" in r.rejected[0].reason


def test_ingest_route_is_service_only_and_reports(
    client: TestClient, db: Session, store: DictStore
) -> None:
    body = {"entries": m13_payload(store)}
    assert client.post("/v1/ledger/ingest/m13", json=body).status_code == 401
    ok = client.post("/v1/ledger/ingest/m13", json=body, headers=service_headers())
    assert ok.status_code == 200 and ok.json()["appended"] == 2


def test_backfill_pulls_from_m13_as_the_student(db: Session, store: DictStore) -> None:
    payload = m13_payload(store, keys=("depth",))
    turn, cand = uuid.uuid4(), uuid.UUID(payload[0]["candidate_id"])
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["role"] = request.headers.get("x-role")
        seen["cand"] = request.headers.get("x-candidate-id")
        return httpx.Response(200, json={"m19_ledger": payload})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    r = adapters.backfill_m13_turn(db, turn, cand, base_url="http://m13", client=client)
    assert r.appended == 1
    assert seen["url"] == f"http://m13/v1/evaluations/{turn}/outbound"
    assert (seen["role"], seen["cand"]) == ("student", str(cand))


def test_backfill_route_turns_m13_outage_into_502(client: TestClient, monkeypatch) -> None:
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(adapters, "fetch_m13_entries", boom)
    r = client.post(
        "/v1/ledger/backfill/m13",
        json={"turn_id": str(uuid.uuid4()), "candidate_id": str(uuid.uuid4())},
        headers=service_headers(),
    )
    assert r.status_code == 502
