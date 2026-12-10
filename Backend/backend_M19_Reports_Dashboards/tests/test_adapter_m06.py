"""M06 break points. Reports are shaped like M06's `SessionReport`."""

from __future__ import annotations

import uuid

import httpx
from ai_core.evidence import ArtifactState
from ai_core.service import headers as service_headers
from fastapi.testclient import TestClient

from backend_M19_Reports_Dashboards import adapters, evidence, ledger

CAND = uuid.uuid4()
ANSWER = "Then... um. I think it overwrites the old value in the bucket?"


def report(*, status="ended", questions=None, session=None) -> dict:
    sid = str(session or uuid.uuid4())
    turn0, turn1 = str(uuid.uuid4()), str(uuid.uuid4())
    q = {
        "question": "How does a hash map work?",
        "concept_id": "hash_tables",
        "break_depth": 1,
        "ceiling": None,
        "skipped": None,
        "moved_on": False,
        "exchanges": [
            {"role": "interviewer", "text": "How does a hash map work?", "depth": 0},
            {"role": "candidate", "text": "Keys hash to buckets.", "depth": 0, "turn_id": turn0},
            {"role": "interviewer", "text": "What on a collision?", "depth": 1},
            {"role": "candidate", "text": ANSWER, "depth": 0, "turn_id": turn1, "unsure": []},
        ],
    }
    return {"session_id": sid, "status": status, "ended_at": "2026-12-11T09:00:00+00:00",
            "questions": questions if questions is not None else [q]}


def entries(db, rep, kind="break_point"):
    return {r.claim_key: r for r in ledger.for_session(db, uuid.UUID(rep["session_id"]), kind)}


def test_break_point_cites_the_answer_at_that_rung(db) -> None:
    rep = report()
    r = adapters.ingest_m06(db, rep, candidate_id=CAND)
    assert (r.appended, r.rejected) == (1, [])
    row = entries(db, rep)["hash_tables"]
    assert row.value_num == 1.0
    ref = row.evidence[0]
    assert ref["span"]["quote"] == ANSWER
    assert ref["turn_id"] == ref["span"]["artifact_id"] == str(row.turn_id)


def test_evidence_resolves_against_the_turn_text(db, store) -> None:
    from ai_core.evidence import EvidenceRef

    rep = report()
    adapters.ingest_m06(db, rep, candidate_id=CAND)
    row = entries(db, rep)["hash_tables"]
    store.items[row.turn_id] = ANSWER  # M04's episodic tier: artifact id IS the turn id
    [ev] = evidence.resolve_entry(row, store)
    assert ev.state == "resolved" and ev.quote == ANSWER
    store.gone.add(row.turn_id)
    assert store.status(row.turn_id) is ArtifactState.tombstoned
    ref = EvidenceRef.model_validate(row.evidence[0])
    assert evidence.resolve_ref(ref, store).state == "text_only"


def test_ceiling_is_a_sibling_entry(db) -> None:
    rep = report()
    q = rep["questions"][0]
    q["break_depth"], q["ceiling"] = None, 0
    adapters.ingest_m06(db, rep, candidate_id=CAND)
    assert list(entries(db, rep)) == ["hash_tables.ceiling"]


def test_only_ended_sessions_are_stored(db) -> None:
    live = adapters.ingest_m06(db, report(status="live"), candidate_id=CAND)
    assert live.appended == 0 and live.rejected[0].retryable
    aborted = adapters.ingest_m06(db, report(status="aborted"), candidate_id=CAND)
    assert aborted.appended == 0 and not aborted.rejected[0].retryable


def test_no_concept_skipped_and_moved_on_are_ignored(db) -> None:
    rep = report()
    base = rep["questions"][0]
    rep["questions"] = [
        {**base, "concept_id": None},
        {**base, "skipped": "left"},
        {**base, "moved_on": True},
    ]
    r = adapters.ingest_m06(db, rep, candidate_id=CAND)
    assert (r.ignored, r.appended, r.rejected) == (3, 0, [])


def test_retry_answers_are_never_cited(db) -> None:
    rep = report()
    ex = rep["questions"][0]["exchanges"]
    ex.append({"role": "interviewer", "text": "again", "depth": 1, "retry": True})
    ex.append({"role": "candidate", "text": "A different retry answer here ok",
               "turn_id": str(uuid.uuid4()), "retry": True})
    adapters.ingest_m06(db, rep, candidate_id=CAND)
    assert entries(db, rep)["hash_tables"].evidence[0]["span"]["quote"] == ANSWER


def test_unsure_words_are_never_quoted(db) -> None:
    rep = report()
    ans = rep["questions"][0]["exchanges"][3]
    start = ANSWER.index("overwrites")
    ans["unsure"] = [[start, start + len("overwrites")]]  # the recogniser guessed this word
    adapters.ingest_m06(db, rep, candidate_id=CAND)
    quote = entries(db, rep)["hash_tables"].evidence[0]["span"]["quote"]
    assert "overwrites" not in quote and len(quote) >= adapters.MIN_QUOTE


def test_answer_with_no_clean_stretch_is_rejected(db) -> None:
    rep = report()
    ans = rep["questions"][0]["exchanges"][3]
    ans["unsure"] = [[0, len(ANSWER)]]
    r = adapters.ingest_m06(db, rep, candidate_id=CAND)
    assert r.appended == 0 and "clear stretch" in r.rejected[0].reason


def test_missing_answer_at_the_rung_is_rejected(db) -> None:
    rep = report()
    rep["questions"][0]["break_depth"] = 4
    r = adapters.ingest_m06(db, rep, candidate_id=CAND)
    assert r.appended == 0 and "no answer found" in r.rejected[0].reason


def test_replay_is_a_no_op(db) -> None:
    rep = report()
    adapters.ingest_m06(db, rep, candidate_id=CAND)
    assert adapters.ingest_m06(db, rep, candidate_id=CAND).unchanged == 1


def test_route_and_backfill(client: TestClient, db) -> None:
    rep = report()
    body = {"report": rep, "candidate_id": str(CAND)}
    assert client.post("/v1/ledger/ingest/m06", json=body).status_code == 401
    ok = client.post("/v1/ledger/ingest/m06", json=body, headers=service_headers())
    assert ok.json()["appended"] == 1

    other = report()
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["role"] = str(request.url), request.headers.get("x-role")
        return httpx.Response(200, json=other)

    mock = httpx.Client(transport=httpx.MockTransport(handler))
    r = adapters.backfill_m06_session(
        db, uuid.UUID(other["session_id"]), CAND, base_url="http://m06", client=mock
    )
    assert r.appended == 1 and seen["role"] == "student"
    assert seen["url"] == f"http://m06/v1/interviews/{other['session_id']}/report"
