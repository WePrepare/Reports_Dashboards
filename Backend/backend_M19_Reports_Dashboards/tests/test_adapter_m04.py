"""M04 observations → mastery_delta. Rows are in the shape of M04's
`evidence_for`, plus the `turn_id`, `versions` and `theta_before` it must add."""

from __future__ import annotations

import uuid

from ai_core.service import headers as service_headers
from fastapi.testclient import TestClient

from backend_M19_Reports_Dashboards import adapters, ledger

from .conftest import DictStore, make_entry


def obs(store: DictStore, theta_before=0.0, theta_after=0.5, concept="recursion", **kw) -> dict:
    e = make_entry(store)
    base = {
        "observation_id": str(uuid.uuid4()),
        "candidate_id": str(e.candidate_id),
        "session_id": str(e.session_id),
        "turn_id": str(e.evidence[0].turn_id),
        "concept_id": concept,
        "kind": "direct",
        "observed_at": "2026-12-10T10:00:00+00:00",
        "theta_before": theta_before,
        "theta_after": theta_after,
        "se_after": 0.8,
        "moved_the_estimate": True,
        "retracted": False,
        "evidence": [r.model_dump(mode="json") for r in e.evidence],
        "versions": {"rubric_version": "2.0.0", "code_sha": "abc"},
        "estimator_version": "1.0",
        "ontology_version": "1.2",
    }
    return {**base, **kw}


def live(db, row, kind="mastery_delta"):
    return {r.claim_key: r for r in ledger.for_session(db, uuid.UUID(row["session_id"]), kind)}


def test_writes_the_movement_and_its_uncertainty(db, store) -> None:
    row = obs(store)
    r = adapters.ingest_m04(db, [row])
    assert (r.appended, r.rejected) == (2, [])
    got = live(db, row)
    assert got["recursion"].value_num == 0.5
    assert got["recursion.se"].value_num == 0.8
    stamp = got["recursion"].versions["extractor_versions"]
    assert stamp == {"m04.estimator": "1.0", "m04.ontology": "1.2"}
    assert got["recursion"].evidence


def test_negative_movement_is_kept_as_negative(db, store) -> None:
    row = obs(store, theta_before=1.0, theta_after=0.4)
    adapters.ingest_m04(db, [row])
    assert round(live(db, row)["recursion"].value_num, 6) == -0.6


def test_ignored_not_errors(db, store) -> None:
    rows = [
        obs(store, moved_the_estimate=False),
        obs(store, kind="propagated"),
        obs(store, retracted=True),
    ]
    r = adapters.ingest_m04(db, rows)
    assert (r.ignored, r.appended, r.rejected) == (3, 0, [])


def test_theta_before_and_turn_id_are_required(db, store) -> None:
    no_before = obs(store, theta_before=None)
    no_turn = obs(store, turn_id=None)
    r = adapters.ingest_m04(db, [no_before, no_turn])
    assert r.appended == 0
    assert [x.index for x in r.rejected] == [0, 1]
    assert "theta_before" in r.rejected[0].reason and "turn_id" in r.rejected[1].reason


def test_row_without_evidence_is_rejected_at_its_own_index(db, store) -> None:
    good, bad = obs(store), obs(store, evidence=[])
    r = adapters.ingest_m04(db, [good, bad])
    assert r.appended == 2  # the good row's two entries
    assert [x.index for x in r.rejected] == [1, 1] and "no evidence" in r.rejected[0].reason


def test_replay_is_a_no_op(db, store) -> None:
    row = obs(store)
    adapters.ingest_m04(db, [row])
    assert adapters.ingest_m04(db, [row]).unchanged == 2


def test_rescore_supersedes_and_older_observation_is_ignored(db, store) -> None:
    row = obs(store, theta_after=0.5)
    adapters.ingest_m04(db, [row])
    newer = {**row, "theta_after": 0.9, "observed_at": "2026-12-11T10:00:00+00:00",
             "observation_id": str(uuid.uuid4())}
    r = adapters.ingest_m04(db, [newer])
    assert (r.superseded, r.unchanged) == (1, 1)  # movement changed; same standard error
    assert live(db, row)["recursion"].value_num == 0.9
    older = {**row, "theta_after": 0.1, "observed_at": "2026-12-09T10:00:00+00:00"}
    r = adapters.ingest_m04(db, [older])
    assert (r.superseded, r.unchanged) == (0, 2)
    assert live(db, row)["recursion"].value_num == 0.9


def test_chain_theta_before_from_consecutive_rows(store) -> None:
    a = {"observed_at": "2026-12-01T10:00:00", "theta_after": 0.3}
    b = {"observed_at": "2026-12-02T10:00:00", "theta_after": 0.7}
    c = {"observed_at": "2026-12-03T10:00:00", "theta_after": 0.6, "theta_before": 0.65}
    out = adapters.chain_theta_before([c, a, b], prior_theta=0.0)
    assert [r["theta_before"] for r in out] == [0.0, 0.3, 0.65]  # explicit value kept


def test_route_is_service_only(client: TestClient, store) -> None:
    body = {"rows": [obs(store)]}
    assert client.post("/v1/ledger/ingest/m04", json=body).status_code == 401
    ok = client.post("/v1/ledger/ingest/m04", json=body, headers=service_headers())
    assert ok.status_code == 200 and ok.json()["appended"] == 2
