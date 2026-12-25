"""M18 integrity → ledger. Shaped like M18's `SessionIntegrity` and `Appeal`."""

from __future__ import annotations

import uuid

from ai_core.service import headers as service_headers
from fastapi.testclient import TestClient

from backend_M19_Reports_Dashboards import adapters, evidence, ledger

CAND = uuid.uuid4()
GAP = "a 22-second gap where the window wasn't focused"


def signal(kind="focus_loss", **kw) -> dict:
    return {
        "id": str(uuid.uuid4()), "kind": kind, "at_ms": 61_000, "duration_ms": 22_000,
        "severity": "low", "confidence": 0.7, "quality_gated": False,
        "action_taken": "noted", "resolution": "open", "turn_id": None,
        "evidence": [{"kind": "event_log", "t_start_ms": 61_000, "t_end_ms": 83_000,
                      "description": GAP, "artifact_uri": None}],
        **kw,
    }


def session(signals=None, band="minor_anomalies", disclosed="2026-12-11T09:05:00+00:00") -> dict:
    return {
        "session_id": str(uuid.uuid4()), "mode": "proctored", "band": band,
        "signals": signals if signals is not None else [signal()],
        "reprobes_issued": 2, "reprobes_passed": 1,
        "disclosed_to_student_at": disclosed,
        "attestation": {"can_assert": ["single speaker"], "cannot_assert": ["second device"]},
    }


def got(db, integ, kind="integrity_signal"):
    sid = uuid.UUID(integ["session_id"])
    return {r.claim_key: r for r in ledger.for_session(db, sid, kind)}


def test_signals_and_band_are_stored_with_their_facts(db) -> None:
    integ = session()
    r = adapters.ingest_m18(db, integ, candidate_id=CAND)
    assert (r.appended, r.rejected) == (2, [])
    rows = got(db, integ)
    sig = integ["signals"][0]
    row = rows[f"focus_loss/{sig['id']}"]
    assert row.value_num == 0.7 and row.meta["severity"] == "low"
    assert row.meta["resolution"] == "open" and row.meta["quality_gated"] is False
    band = rows["band"]
    assert band.value_text == "minor_anomalies"
    assert band.meta["mode"] == "proctored" and band.meta["disclosed_to_student_at"]
    assert band.meta["attestation"]["cannot_assert"] == ["second device"]


def test_integrity_is_never_returned_by_an_unfiltered_read(db, entry) -> None:
    integ = session()
    adapters.ingest_m18(db, integ, candidate_id=CAND)
    sid = uuid.UUID(integ["session_id"])
    assert ledger.for_session(db, sid) == []
    assert len(ledger.for_session(db, sid, "integrity_signal")) == 2
    assert len(ledger.for_session(db, sid, include_integrity=True)) == 2


def test_integrity_and_scores_in_one_session_stay_apart(db, store) -> None:
    from .conftest import make_entry

    integ = session()
    sid = uuid.UUID(integ["session_id"])
    score = make_entry(store, session=sid)
    adapters.ingest_m13(db, [score.model_dump(mode="json", exclude={"id"})])
    adapters.ingest_m18(db, integ, candidate_id=score.candidate_id)
    assert {r.claim_kind for r in ledger.for_session(db, sid)} == {"dimension_score"}


def test_appeal_status_travels_with_the_flag(db) -> None:
    integ = session()
    sid = integ["signals"][0]["id"]
    appeals = [{"signal_id": sid, "status": "pending", "submitted_at": "2026-12-11T10:00:00"}]
    adapters.ingest_m18(db, integ, candidate_id=CAND, appeals=appeals)
    row = got(db, integ)[f"focus_loss/{sid}"]
    assert row.meta["appeal_status"] == "pending"


def test_resolution_change_supersedes_and_keeps_history(db) -> None:
    integ = session()
    sig = integ["signals"][0]
    adapters.ingest_m18(db, integ, candidate_id=CAND)
    sig["resolution"] = "dismissed"
    integ["band"] = "clean"
    appeals = [{"signal_id": sig["id"], "status": "dismissed"}]
    r = adapters.ingest_m18(db, integ, candidate_id=CAND, appeals=appeals)
    assert (r.superseded, r.appended) == (2, 0)
    rows = got(db, integ)
    assert rows[f"focus_loss/{sig['id']}"].meta["resolution"] == "dismissed"
    assert rows["band"].value_text == "clean"
    hist = ledger.history(db, CAND, f"focus_loss/{sig['id']}")
    assert [h.meta["resolution"] for h in hist] == ["open", "dismissed"]


def test_replay_is_a_no_op(db) -> None:
    integ = session()
    adapters.ingest_m18(db, integ, candidate_id=CAND)
    assert adapters.ingest_m18(db, integ, candidate_id=CAND).unchanged == 2


def test_two_pastes_in_one_session_do_not_overwrite_each_other(db) -> None:
    integ = session([signal("external_paste"), signal("external_paste")])
    r = adapters.ingest_m18(db, integ, candidate_id=CAND)
    assert r.appended == 3  # two signals and the band


def test_quality_gated_signal_is_kept_and_flagged(db) -> None:
    integ = session([signal("face_absent", quality_gated=True)], band="clean")
    adapters.ingest_m18(db, integ, candidate_id=CAND)
    [row] = [r for k, r in got(db, integ).items() if k.startswith("face_absent")]
    assert row.meta["quality_gated"] is True


def test_clean_session_still_stores_a_band_with_provenance(db) -> None:
    integ = session([], band="clean")
    r = adapters.ingest_m18(db, integ, candidate_id=CAND)
    assert r.appended == 1
    [ev] = got(db, integ)["band"].evidence
    assert "0 signal" in ev["description"]


def test_signal_without_evidence_is_rejected_but_the_rest_stand(db) -> None:
    bad = signal()
    bad["evidence"] = []
    integ = session([bad, signal("latency_anomaly")])
    r = adapters.ingest_m18(db, integ, candidate_id=CAND)
    assert r.appended == 2 and r.rejected[0].index == 0 and "no evidence" in r.rejected[0].reason


def test_unknown_band_is_rejected(db) -> None:
    r = adapters.ingest_m18(db, session(band="guilty"), candidate_id=CAND)
    assert r.appended == 0 and "unknown band" in r.rejected[0].reason


def test_integrity_evidence_resolves_as_text_only_never_verified(db) -> None:
    integ = session()
    adapters.ingest_m18(db, integ, candidate_id=CAND)
    row = next(r for k, r in got(db, integ).items() if k.startswith("focus_loss"))
    [ev] = evidence.resolve_entry(row, store=None)  # type: ignore[arg-type]
    assert ev.state == "text_only" and ev.quote == GAP and ev.t_ms == 61_000


def test_meta_and_integrity_evidence_are_refused_on_other_claims(store) -> None:
    import pytest
    from pydantic import ValidationError

    from .conftest import make_entry

    d = make_entry(store).model_dump(mode="json", exclude={"id"})
    with pytest.raises(ValidationError, match="meta applies"):
        ledger.LedgerEntryIn.model_validate({**d, "meta": {"x": 1}})
    d["evidence"] = signal()["evidence"]
    with pytest.raises(ValidationError, match="integrity evidence"):
        ledger.LedgerEntryIn.model_validate(d)


def test_route_is_service_only_and_student_reads_only_by_naming_the_kind(
    client: TestClient, db
) -> None:
    integ = session()
    body = {"integrity": integ, "candidate_id": str(CAND)}
    assert client.post("/v1/ledger/ingest/m18", json=body).status_code == 401
    ok = client.post("/v1/ledger/ingest/m18", json=body, headers=service_headers())
    assert ok.json()["appended"] == 2
    me = {"X-Role": "student", "X-Candidate-Id": str(CAND)}
    sid = integ["session_id"]
    assert client.get(f"/v1/ledger/{sid}", headers=me).status_code == 404
    named = client.get(f"/v1/ledger/{sid}?claim_kind=integrity_signal", headers=me)
    assert named.status_code == 200 and len(named.json()) == 2


def test_an_appeal_shows_only_on_the_flag_it_contests(db) -> None:
    integ = session([signal(), signal()])
    contested, other = (s["id"] for s in integ["signals"])
    appeals = [{"signal_id": contested, "status": "pending"}]
    adapters.ingest_m18(db, integ, candidate_id=CAND, appeals=appeals)
    rows = got(db, integ)
    assert rows[f"focus_loss/{contested}"].meta["appeal_status"] == "pending"
    assert rows[f"focus_loss/{other}"].meta["appeal_status"] is None
