"""Access control on the router, and evidence degradation (EC-19.3)."""

from __future__ import annotations

import uuid

import httpx
from ai_core.guard import identity_headers
from ai_core.service import headers as service_headers
from ai_core.testing import assert_service_only
from fastapi.testclient import TestClient
from sqlmodel import Session

from backend_M19_Reports_Dashboards import adapters, ledger
from backend_M19_Reports_Dashboards.app import app

from .conftest import DictStore, make_entry


def as_student(candidate: object) -> dict[str, str]:
    return {"X-Role": "student", "X-Candidate-Id": str(candidate)}


def test_owner_reads_their_ledger(client: TestClient, db: Session, entry) -> None:
    row = ledger.append(db, entry)
    r = client.get(f"/v1/ledger/{entry.session_id}", headers=as_student(entry.candidate_id))
    assert r.status_code == 200
    assert [e["id"] for e in r.json()] == [str(row.id)]


def test_stranger_and_anonymous_are_refused(client: TestClient, db: Session, entry) -> None:
    ledger.append(db, entry)
    url = f"/v1/ledger/{entry.session_id}"
    assert client.get(url).status_code == 403
    other = as_student("00000000-0000-0000-0000-000000000001")
    assert client.get(url, headers=other).status_code == 403


def test_placement_officer_gets_no_individual_ledger(
    client: TestClient, db: Session, entry
) -> None:
    ledger.append(db, entry)
    h = {"X-Role": "placement_officer", "X-Candidate-Id": "officer-1"}
    assert client.get(f"/v1/ledger/{entry.session_id}", headers=h).status_code == 403


def test_evidence_route_is_guarded_by_entry_owner(client: TestClient, db: Session, entry) -> None:
    row = ledger.append(db, entry)
    url = f"/v1/ledger/entry/{row.id}/evidence"
    assert client.get(url).status_code == 403
    assert client.get(url, headers=as_student(entry.candidate_id)).status_code == 200


def test_writing_is_service_only(client: TestClient, entry) -> None:
    body = entry.model_dump(mode="json")
    assert client.post("/v1/ledger/entries", json=body).status_code == 401
    admin = {"X-Role": "admin", "X-Candidate-Id": "a"}
    assert client.post("/v1/ledger/entries", json=body, headers=admin).status_code == 401
    ok = client.post("/v1/ledger/entries", json=body, headers=service_headers())
    assert ok.status_code == 201


def test_service_routes_refuse_browsers(client: TestClient) -> None:
    assert_service_only(client, app, expect_at_least=1)


def test_resolved_evidence_has_quote(client: TestClient, db: Session, entry) -> None:
    row = ledger.append(db, entry)
    r = client.get(f"/v1/ledger/entry/{row.id}/evidence", headers=as_student(entry.candidate_id))
    [ev] = r.json()
    assert ev["state"] == "resolved" and ev["quote"] and ev["audio_uri"] is None


def test_audio_playable_while_stored(client: TestClient, db: Session, store: DictStore) -> None:
    e = make_entry(store, artifact_type="audio")
    row = ledger.append(db, e)
    r = client.get(f"/v1/ledger/entry/{row.id}/evidence", headers=as_student(e.candidate_id))
    assert r.json()[0]["audio_uri"].startswith("https://audio/")


def test_expired_audio_degrades_to_text(client: TestClient, db: Session, store: DictStore) -> None:
    """EC-19.3: the quote stays, the play button goes, and the page does not break."""
    e = make_entry(store, artifact_type="audio")
    row = ledger.append(db, e)
    store.gone.add(e.evidence[0].span.artifact_id)
    r = client.get(f"/v1/ledger/entry/{row.id}/evidence", headers=as_student(e.candidate_id))
    [ev] = r.json()
    assert ev["state"] == "text_only"
    assert ev["audio_uri"] is None and ev["note"] == "audio no longer stored"
    assert ev["quote"] == e.evidence[0].span.quote


def test_changed_artifact_is_unavailable_not_quoted(
    client: TestClient, db: Session, store: DictStore
) -> None:
    e = make_entry(store)
    row = ledger.append(db, e)
    store.items[e.evidence[0].span.artifact_id] = "something else entirely"
    r = client.get(f"/v1/ledger/entry/{row.id}/evidence", headers=as_student(e.candidate_id))
    [ev] = r.json()
    assert ev["state"] == "unavailable" and ev["quote"] is None


def test_a_student_can_erase_their_own_entries_and_nobody_elses(
    client: TestClient, db: Session, store: DictStore
) -> None:
    mine, theirs = make_entry(store), make_entry(store)
    ledger.append(db, mine)
    ledger.append(db, theirs)
    url = f"/v1/ledger/candidate/{mine.candidate_id}"
    assert client.delete(url).status_code == 403
    assert client.delete(url, headers=as_student(theirs.candidate_id)).status_code == 403
    officer = {"X-Role": "placement_officer", "X-Candidate-Id": "officer-1"}
    assert client.delete(url, headers=officer).status_code == 403
    assert len(ledger.for_session(db, mine.session_id)) == 1

    r = client.delete(url, headers=as_student(mine.candidate_id))
    assert (r.status_code, r.json()) == (200, {"deleted": 1})
    assert ledger.for_session(db, mine.session_id) == []
    assert len(ledger.for_session(db, theirs.session_id)) == 1
    # Asking again, or asking when there was never anything, is not an error.
    assert client.delete(url, headers=as_student(mine.candidate_id)).json() == {"deleted": 0}
    named = "/v1/ledger/candidate/asha"
    assert client.delete(named, headers=as_student("asha")).json() == {"deleted": 0}


def test_calls_about_a_student_name_them_and_the_service() -> None:
    cid = uuid.uuid4()
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"m19_ledger": []})

    with httpx.Client(transport=httpx.MockTransport(answer)) as http:
        adapters.fetch_m13_entries(uuid.uuid4(), cid, base_url="http://m13", client=http)
        adapters.fetch_m06_report(uuid.uuid4(), cid, base_url="http://m06", client=http)
    for request in sent:
        for name, value in {**identity_headers(cid), **service_headers()}.items():
            assert request.headers[name] == value
    assert len(sent) == 2
