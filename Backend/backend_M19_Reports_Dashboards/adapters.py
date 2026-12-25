"""Write adapters — what each producing module's output becomes in the ledger.

M13 first. M13 already derives the exact entries it owes M19
(`emit.ledger_entries`, one `dimension_score` per dimension) and has no channel
to send them: its `delivery.py` says so, and says M19 "gets a channel and a
backfill" when it ships. This is the receiving half of both.

Three rules, each learned from a sibling module:

* **Replays are no-ops.** The entry id is derived from the content, so a
  re-delivered batch changes nothing. A genuine re-score (different value or
  versions) supersedes; it never overwrites.
* **A bad row does not refuse its batch.** M13 v0.43.0 fixed exactly that on
  its own sends. Each entry is stored or rejected with a reason, and the
  reasons come back to the sender.
* **No evidence, no entry.** M13 allows a rubric dimension with
  `evidence_required: false`; its score has no spans, and the ledger refuses
  a number it cannot trace (FR-19.2). That is reported as a rejection, not
  hidden.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
from ai_core.evidence import sha256_hex
from ai_core.guard import identity_headers
from ai_core.service import headers as service_headers
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from . import ledger
from .ledger import LedgerEntryIn

#: Namespace for ids derived from M13 deliveries. Never change it: a changed
#: namespace turns every replay into a second answer.
M13_NAMESPACE = uuid.UUID("6f1c1d3e-0000-4000-8000-000000000019")

#: Same rule as M13_NAMESPACE: never change it.
M12_NAMESPACE = uuid.UUID("6f1c1d3e-0000-4000-8000-000000000012")

M02_NAMESPACE = uuid.UUID("6f1c1d3e-0000-4000-8000-000000000002")

M04_NAMESPACE = uuid.UUID("6f1c1d3e-0000-4000-8000-000000000004")

M06_NAMESPACE = uuid.UUID("6f1c1d3e-0000-4000-8000-000000000006")

M06_DEFAULT_URL = "http://127.0.0.1:8106"

M18_NAMESPACE = uuid.UUID("6f1c1d3e-0000-4000-8000-000000000018")

M13_DEFAULT_URL = "http://127.0.0.1:8113"


@dataclass
class Rejection:
    index: int
    reason: str
    #: True when the same input may succeed later (its evidence has not landed
    #: yet). A sender that retries a permanent rejection forever is a bug too.
    retryable: bool = False


@dataclass
class IngestResult:
    appended: int = 0
    superseded: int = 0
    unchanged: int = 0
    #: Input that is deliberately not ledger material (M02's `planned` rows).
    ignored: int = 0
    rejected: list[Rejection] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "appended": self.appended,
            "superseded": self.superseded,
            "unchanged": self.unchanged,
            "ignored": self.ignored,
            "rejected": [
                {"index": r.index, "reason": r.reason, "retryable": r.retryable}
                for r in self.rejected
            ],
        }


def _entry_id(namespace: uuid.UUID, entry: LedgerEntryIn) -> uuid.UUID:
    versions = json.dumps(entry.versions.model_dump(mode="json"), sort_keys=True)
    parts = [
        str(entry.session_id),
        str(entry.turn_id or ""),
        entry.claim_kind,
        entry.claim_key,
        repr(entry.value),
        versions,
        entry.computed_at.isoformat() if entry.computed_at else "",
    ]
    if entry.disposition:  # only when set, so M13's ids are unchanged by M12's arrival
        parts.append(entry.disposition)
    if entry.meta:
        parts.append(json.dumps(entry.meta, sort_keys=True))
    return uuid.uuid5(namespace, "|".join(parts))


def m13_entry_id(entry: LedgerEntryIn) -> uuid.UUID:
    return _entry_id(M13_NAMESPACE, entry)


def m12_entry_id(entry: LedgerEntryIn) -> uuid.UUID:
    return _entry_id(M12_NAMESPACE, entry)


def _why(raw: dict, exc: ValidationError) -> str:
    if not raw.get("evidence"):
        return (
            "no evidence: the entry carries no spans or artifact, and the ledger does not "
            "store a number it cannot trace"
        )
    first = exc.errors()[0]
    return f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}"


def _unchanged(current: ledger.LedgerRow, entry: LedgerEntryIn) -> bool:
    value_same = (
        current.value_text == entry.value
        if isinstance(entry.value, str)
        else current.value_num == entry.value and current.value_text is None
    )
    return (
        value_same
        and current.disposition == entry.disposition
        and (current.meta or None) == (entry.meta or None)
        and current.versions == entry.versions.model_dump(mode="json")
    )


def _ingest(
    db: Session,
    raw_entries: list[dict],
    *,
    kind: str,
    namespace: uuid.UUID,
    check: Callable[[LedgerEntryIn], str | None] = lambda _e: None,
    stale: Callable[[ledger.LedgerRow, LedgerEntryIn], bool] = lambda _c, _e: False,
    result: IngestResult | None = None,
    index_of: Callable[[int], int] = lambda i: i,
) -> IngestResult:
    result = result if result is not None else IngestResult()
    for index, raw in enumerate(raw_entries):
        try:
            entry = LedgerEntryIn.model_validate(raw)
        except ValidationError as exc:
            result.rejected.append(Rejection(index_of(index), _why(raw, exc)))
            continue
        if entry.claim_kind != kind:
            result.rejected.append(
                Rejection(
                    index_of(index), f"this channel writes {kind} only, not {entry.claim_kind}"
                )
            )
            continue
        problem = check(entry)
        if problem:
            result.rejected.append(Rejection(index_of(index), problem))
            continue

        entry = entry.model_copy(update={"id": _entry_id(namespace, entry)})
        if db.get(ledger.LedgerRow, entry.id) is not None:
            result.unchanged += 1
            continue

        current = ledger.current_for_claim(
            db, entry.session_id, entry.turn_id, entry.claim_kind, entry.claim_key
        )
        try:
            if current is None:
                ledger.append(db, entry)
                result.appended += 1
            elif _unchanged(current, entry) or stale(current, entry):
                result.unchanged += 1  # same answer, or a late duplicate of an older state
            else:
                ledger.supersede(db, current.id, entry)
                result.superseded += 1
        except IntegrityError:
            db.rollback()  # a concurrent delivery of the same entry won
            result.unchanged += 1
        except ledger.LedgerError as exc:
            db.rollback()
            result.rejected.append(Rejection(index_of(index), str(exc)))
    return result


def ingest_m13(db: Session, raw_entries: list[dict]) -> IngestResult:
    """Store M13's `ledger_entries(...)` output. Idempotent; per-entry failures."""
    return _ingest(db, raw_entries, kind="dimension_score", namespace=M13_NAMESPACE)


def _m12_check(entry: LedgerEntryIn) -> str | None:
    # A delivery number is only comparable within an extractor version window
    # (M12 EC-12.13), so an entry that cannot say which extractors made it is
    # an entry that cannot be trended honestly.
    if not entry.versions.extractor_versions:
        return "versions.extractor_versions is required for a delivery_signal"
    return None


def ingest_m12(db: Session, raw_entries: list[dict]) -> IngestResult:
    """Store M12's delivery signals, each with the disposition M12's validity gate gave it.

    The disposition is the point. `scored` may reach a number a student is
    shown; `coaching` is an observation, never points; `diagnostic` is internal
    and the ledger will not serve it to a student; `suppressed` carries the
    reason it could not be measured, and no number. None of that is decided
    here — M12 decides, the ledger refuses to lose it.
    """
    return _ingest(
        db, raw_entries, kind="delivery_signal", namespace=M12_NAMESPACE, check=_m12_check
    )


def fused_to_entries(
    fused: dict,
    *,
    candidate_id: uuid.UUID,
    session_id: uuid.UUID,
    turn_id: uuid.UUID | None,
    evidence: list[dict],
    versions: dict,
    computed_at: str | None = None,
) -> list[dict]:
    """M12's `FusedAssessment` (spec §5) as ledger entries.

    `FusedAssessment` names no session, candidate or artifact, so the caller
    supplies them — and the `evidence` (a ref to the audio/video artifact the
    assessment was computed from). One entry per sub-score, carrying its
    disposition (a sub-score with none is treated as `diagnostic`: unlabelled
    is not scoreable), and one `suppressed` entry per suppressed channel
    carrying M12's reason.
    """
    base = {
        "candidate_id": str(candidate_id),
        "session_id": str(session_id),
        "turn_id": str(turn_id) if turn_id else None,
        "claim_kind": "delivery_signal",
        "evidence": evidence,
        "versions": versions,
        "computed_at": computed_at,
    }
    dispositions = fused.get("dispositions") or {}
    entries = [
        {
            **base,
            "claim_key": f"delivery.{key}",
            "value": float(value),
            "disposition": dispositions.get(key, "diagnostic"),
        }
        for key, value in (fused.get("delivery_subscores") or fused.get("subscores") or {}).items()
    ]
    reasons = fused.get("suppression_reasons") or {}
    entries += [
        {
            **base,
            "claim_key": f"channel.{channel}",
            "value": reasons.get(channel) or "not measured",
            "disposition": "suppressed",
        }
        for channel in fused.get("suppressed_channels") or []
    ]
    return entries


# -- M02: coverage ----------------------------------------------------------

#: How far through a turn's life each M02 state is — M02's own order, copied so
#: a late `answered` cannot move a scored turn backwards here either.
_PROGRESS = {"asked": 1, "answered": 2, "skipped": 3, "scored": 4}


def coverage_key(jd_id: uuid.UUID | str, requirement_id: str) -> str:
    """`<jd_id>/<requirement_id>`. M02's requirement ids are unique only within
    one parse, so a bare "R-3" would merge two different postings' R-3 the day a
    student prepares for two drives."""
    return f"{jd_id}/{requirement_id}"


def _progress_of(row: ledger.LedgerRow) -> int:
    if row.value_num is not None:
        return _PROGRESS["scored"]
    return _PROGRESS.get(row.value_text or "", 0)


def _coverage_stale(current: ledger.LedgerRow, entry: LedgerEntryIn) -> bool:
    incoming = _PROGRESS["scored"] if isinstance(entry.value, float) else _PROGRESS.get(
        str(entry.value), 0
    )
    return _progress_of(current) > incoming


def _turn_evidence(db: Session, session_id: uuid.UUID, turn_id: uuid.UUID) -> list[dict]:
    """The evidence already in the ledger for this turn (M13's spans), deduplicated."""
    rows = db.exec(
        select(ledger.LedgerRow).where(
            ledger.LedgerRow.session_id == session_id,
            ledger.LedgerRow.turn_id == turn_id,
            ledger.LedgerRow.claim_kind == "dimension_score",
            ledger.LedgerRow.superseded_by == None,  # noqa: E711 - SQL IS NULL
        )
    ).all()
    seen: set[tuple] = set()
    out: list[dict] = []
    for row in rows:
        for ref in row.evidence:
            span = ref.get("span") or {}
            artifact = span.get("artifact_id") or ref.get("artifact_id")
            key = (artifact, span.get("start"), span.get("end"))
            if key not in seen:
                seen.add(key)
                out.append(ref)
    return out


def ingest_m02(
    db: Session,
    rows: list[dict],
    *,
    versions: dict | None = None,
    evidence_by_turn: dict[str, list[dict]] | None = None,
) -> IngestResult:
    """Store M02's per-turn coverage events as `coverage` entries.

    `rows` are M02 `coverage_ledger` rows (session_id, candidate_id, jd_id,
    requirement_id, turn_id, state, score, updated_at). One entry per
    (requirement, turn), at the furthest state that turn reached; moving on
    asked → answered → scored supersedes, and an older state arriving late is a
    no-op.

    Evidence is the turn's transcript spans: supplied in `evidence_by_turn`, or
    else taken from M13's entries already in this ledger. A turn with neither
    is **retryable**, not refused for good — M13's entries may simply not have
    arrived. `planned` rows are ignored: a requirement nobody asked about has
    no turn and no evidence, and "promised but never asked" is read from M02's
    plan at compose time, not stored as a claim the ledger cannot back.

    The value is the state as text, or the 0..1 score once scored. A number
    here always means scored; M02 itself never writes 0.0 for "no score".
    """
    result = IngestResult()
    stamp = versions or {}
    supplied = evidence_by_turn or {}
    best: dict[tuple[str, str, str], tuple[int, dict]] = {}
    for index, raw in enumerate(rows):
        try:
            state = raw["state"]
            key = (str(raw["jd_id"]), str(raw["requirement_id"]), str(raw.get("turn_id") or ""))
            session_id, candidate_id = raw["session_id"], raw["candidate_id"]
        except KeyError as exc:
            result.rejected.append(Rejection(index, f"missing field {exc}"))
            continue
        if state == "planned":
            result.ignored += 1
            continue
        if state not in _PROGRESS:
            result.rejected.append(Rejection(index, f"unknown coverage state {state!r}"))
            continue
        if not key[2]:
            result.rejected.append(Rejection(index, f"a {state} row needs a turn_id"))
            continue
        seen = best.get(key)
        if seen is None or _PROGRESS[state] >= _PROGRESS[seen[1]["state"]]:
            best[key] = (index, {**raw, "session_id": session_id, "candidate_id": candidate_id})

    entries: list[dict] = []
    origin: list[int] = []
    for (jd_id, requirement_id, turn_id), (index, raw) in best.items():
        try:
            session_uuid, turn_uuid = uuid.UUID(str(raw["session_id"])), uuid.UUID(turn_id)
        except ValueError as exc:
            result.rejected.append(Rejection(index, f"bad id: {exc}"))
            continue
        evidence = supplied.get(turn_id) or _turn_evidence(db, session_uuid, turn_uuid)
        if not evidence:
            result.rejected.append(
                Rejection(
                    index,
                    "no evidence for this turn yet: M13's entries for it have not reached "
                    "the ledger, and none was supplied",
                    retryable=True,
                )
            )
            continue
        scored = raw["state"] == "scored"
        if scored and raw.get("score") is None:
            result.rejected.append(Rejection(index, "a scored row needs a score"))
            continue
        entries.append(
            {
                "candidate_id": str(raw["candidate_id"]),
                "session_id": str(raw["session_id"]),
                "turn_id": turn_id,
                "claim_kind": "coverage",
                "claim_key": coverage_key(jd_id, requirement_id),
                "value": float(raw["score"]) if scored else raw["state"],
                "evidence": evidence,
                "versions": stamp,
                "computed_at": str(raw["updated_at"]) if raw.get("updated_at") else None,
            }
        )
        origin.append(index)

    return _ingest(
        db,
        entries,
        kind="coverage",
        namespace=M02_NAMESPACE,
        stale=_coverage_stale,
        result=result,
        index_of=lambda i: origin[i],
    )


# -- M04: mastery movement ---------------------------------------------------


def chain_theta_before(rows: list[dict], prior_theta: float) -> list[dict]:
    """Fill `theta_before` from consecutive `theta_after`s.

    M04's `evidence_for` returns `theta_after` per observation and no
    `theta_before`. This derives it, and is only right on the COMPLETE
    chronological list for one (candidate, concept) — every observation,
    propagated ones included, since each stores the theta it left behind.
    `prior_theta` is what the first one started from (M04's `Mastery` default).
    A list with a gap would produce a confident wrong delta, so it is the
    caller's job to pass the whole chain; rows already carrying `theta_before`
    keep it.
    """
    out: list[dict] = []
    previous = prior_theta
    for row in sorted(rows, key=lambda r: str(r["observed_at"])):
        out.append({**row, "theta_before": row.get("theta_before", previous)})
        previous = row["theta_after"]
    return out


def _as_utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _older_than_current(current: ledger.LedgerRow, entry: LedgerEntryIn) -> bool:
    return entry.computed_at is not None and _as_utc(entry.computed_at) < _as_utc(
        current.computed_at
    )


def _m04_versions(row: dict) -> dict:
    stamp = dict(row.get("versions") or {})
    extractors = dict(stamp.get("extractor_versions") or {})
    for label, field_name in (
        ("m04.estimator", "estimator_version"),
        ("m04.ontology", "ontology_version"),
    ):
        if row.get(field_name):
            extractors[label] = str(row[field_name])
    stamp["extractor_versions"] = extractors or None
    return stamp


def ingest_m04(db: Session, rows: list[dict]) -> IngestResult:
    """Store M04 observations as `mastery_delta` entries.

    Per observation that moved the estimate, two entries: the movement
    (`claim_key` = concept id, value = `theta_after - theta_before`) and its
    uncertainty (`<concept>.se`, value = `se_after`). A delta with no standard
    error is a trap: "↑ recursion" from a move smaller than the noise is the
    unearned claim the report must not make, and the composer can only avoid it
    if the ledger kept the noise.

    Skipped as `ignored`, not errors: observations that did not move the
    estimate (M04 EC-4.17), propagated ones (inherited, never displayable,
    FR-4.24) and retracted ones. Needs `turn_id`: without it two observations
    of one concept in one session would supersede each other and lose the first.

    Not handled: M04 retracting an observation AFTER it was ingested. The ledger
    is append-only; that has to arrive as the student's erasure, not here.
    """
    result = IngestResult()
    entries: list[dict] = []
    origin: list[int] = []
    for index, row in enumerate(rows):
        try:
            row["observation_id"]  # noqa: B018 - presence check: no id, no provenance
            concept = row["concept_id"]
            theta_after, se_after = float(row["theta_after"]), float(row["se_after"])
            row["candidate_id"], row["session_id"]  # noqa: B018 - presence check
        except (KeyError, TypeError, ValueError) as exc:
            result.rejected.append(Rejection(index, f"missing or bad field: {exc}"))
            continue
        if (
            row.get("retracted")
            or row.get("kind") == "propagated"
            or not row.get("moved_the_estimate", True)
        ):
            result.ignored += 1
            continue
        if row.get("theta_before") is None:
            result.rejected.append(
                Rejection(index, "theta_before is required (see chain_theta_before)")
            )
            continue
        if not row.get("turn_id"):
            result.rejected.append(
                Rejection(index, "turn_id is required: without it observations of one concept "
                "in one session would overwrite each other")
            )
            continue
        base = {
            "candidate_id": str(row["candidate_id"]),
            "session_id": str(row["session_id"]),
            "turn_id": str(row["turn_id"]),
            "claim_kind": "mastery_delta",
            "evidence": row.get("evidence") or [],
            "versions": _m04_versions(row),
            "computed_at": str(row["observed_at"]) if row.get("observed_at") else None,
        }
        entries.append({**base, "claim_key": concept,
                        "value": theta_after - float(row["theta_before"])})
        entries.append({**base, "claim_key": f"{concept}.se", "value": se_after})
        origin += [index, index]

    return _ingest(
        db,
        entries,
        kind="mastery_delta",
        namespace=M04_NAMESPACE,
        stale=_older_than_current,
        result=result,
        index_of=lambda i: origin[i],
    )


# -- M06: break points -------------------------------------------------------

#: The shortest span worth quoting. Same floor as the one-line guard (spec §6.4).
MIN_QUOTE = 15


def _sure_span(text: str, unsure: list) -> tuple[int, int] | None:
    """The longest stretch of `text` the recogniser was NOT unsure of.

    M06 keeps `unsure` ranges because words a recogniser guessed at must not be
    quoted back as what the student said (it put "Uho of one" in a student's
    mouth once). A ledger span that quoted the whole answer would undo that, so
    the evidence is cut to the longest clean stretch, or refused if none is
    long enough.
    """
    cuts = sorted((int(a), int(b)) for a, b in unsure if int(b) > int(a))
    runs: list[tuple[int, int]] = []
    at = 0
    for start, end in cuts:
        if start > at:
            runs.append((at, start))
        at = max(at, end)
    if at < len(text):
        runs.append((at, len(text)))
    best: tuple[int, int] | None = None
    for start, end in runs:
        piece = text[start:end]
        lead = len(piece) - len(piece.lstrip())
        start, end = start + lead, end - (len(piece) - len(piece.rstrip()))
        if end - start >= MIN_QUOTE and (best is None or end - start > best[1] - best[0]):
            best = (start, end)
    return best


def _answer_at_depth(exchanges: list[dict], depth: int) -> dict | None:
    """The student's first (non-retry) answer to the interviewer's rung at `depth`."""
    asked: int | None = None
    for ex in exchanges:
        if ex.get("retry"):
            continue
        if ex.get("role") == "interviewer":
            asked = int(ex.get("depth") or 0)
        elif ex.get("role") == "candidate" and asked == depth and ex.get("turn_id"):
            return ex
    return None


def ingest_m06(
    db: Session,
    report: dict,
    *,
    candidate_id: uuid.UUID,
    versions: dict | None = None,
) -> IngestResult:
    """Store the break points and ceilings in an M06 `SessionReport`.

    One `break_point` entry per question where the ladder found where the
    reasoning stopped holding (key = the concept, value = the rung) and one
    `<concept>.ceiling` where two strong answers at depth 4+ established it.
    Evidence is the student's answer at that rung — M06's turn id is the
    artifact id, as M13 cites it — cut to the clean stretch (`_sure_span`).

    Only a session that has `ended`. Break points mid-session are provisional,
    and an `aborted` one is refused: M06 uses that status both for a student
    leaving early and for the session failing on our side ("doesn't count"),
    and the report does not say which. A question with no concept cannot be
    placed on the per-concept map and is ignored, like skipped and moved-on
    ones (nothing was answered) and retries (never the scored attempt).
    """
    result = IngestResult()
    status = str(report.get("status"))
    if status != "ended":
        result.rejected.append(
            Rejection(
                0,
                f"session status is {status!r}: break points are stored once a session has ended",
                retryable=status in ("live", "paused", "planned"),
            )
        )
        return result
    session_id = str(report["session_id"])
    entries: list[dict] = []
    origin: list[int] = []
    for index, q in enumerate(report.get("questions") or []):
        concept = q.get("concept_id")
        wanted = [("break_depth", concept), ("ceiling", f"{concept}.ceiling" if concept else None)]
        found = [(f, k) for f, k in wanted if q.get(f) is not None]
        if not found:
            continue
        if not concept or q.get("skipped") or q.get("moved_on"):
            result.ignored += 1
            continue
        for depth_field, key in found:
            answer = _answer_at_depth(q.get("exchanges") or [], int(q[depth_field]))
            if answer is None:
                result.rejected.append(
                    Rejection(index, f"no answer found at rung {q[depth_field]} to cite")
                )
                continue
            text = answer["text"]
            span = _sure_span(text, answer.get("unsure") or [])
            if span is None:
                result.rejected.append(
                    Rejection(index, "the answer has no clear stretch long enough to quote")
                )
                continue
            turn = str(answer["turn_id"])
            entries.append(
                {
                    "candidate_id": str(candidate_id),
                    "session_id": session_id,
                    "turn_id": turn,
                    "claim_kind": "break_point",
                    "claim_key": key,
                    "value": float(q[depth_field]),
                    "evidence": [
                        {
                            "kind": "span",
                            "session_id": session_id,
                            "turn_id": turn,
                            "span": {
                                "artifact_type": "transcript",
                                "artifact_id": turn,
                                "start": span[0],
                                "end": span[1],
                                "quote": text[span[0] : span[1]],
                            },
                            "checksum": sha256_hex(text),
                        }
                    ],
                    "versions": versions or {},
                    "computed_at": str(report["ended_at"]) if report.get("ended_at") else None,
                }
            )
            origin.append(index)

    return _ingest(
        db,
        entries,
        kind="break_point",
        namespace=M06_NAMESPACE,
        result=result,
        index_of=lambda i: origin[i],
    )


def m06_base_url() -> str:
    return os.getenv("M06_BASE_URL", M06_DEFAULT_URL)


def fetch_m06_report(
    session_id: uuid.UUID,
    candidate_id: uuid.UUID,
    *,
    base_url: str | None = None,
    client: httpx.Client | None = None,
) -> dict:
    """Pull a session's report from M06, as the student (its routes are guarded)."""
    url = f"{(base_url or m06_base_url()).rstrip('/')}/v1/interviews/{session_id}/report"
    owns = client is None
    client = client or httpx.Client(timeout=10.0)
    try:
        response = client.get(url, headers=_call_headers(candidate_id))
        response.raise_for_status()
        return response.json()
    finally:
        if owns:
            client.close()


def backfill_m06_session(
    db: Session,
    session_id: uuid.UUID,
    candidate_id: uuid.UUID,
    *,
    base_url: str | None = None,
    client: httpx.Client | None = None,
    versions: dict | None = None,
) -> IngestResult:
    report = fetch_m06_report(session_id, candidate_id, base_url=base_url, client=client)
    return ingest_m06(db, report, candidate_id=candidate_id, versions=versions)


# -- M18: integrity ----------------------------------------------------------

BANDS = frozenset(
    {"clean", "minor_anomalies", "review_recommended", "strong_anomalies", "not_assessed"}
)
_EVIDENCE_FIELDS = ("kind", "t_start_ms", "t_end_ms", "description", "artifact_uri")


def _call_headers(candidate_id: uuid.UUID) -> dict[str, str]:
    """Whom the call is about, and that a platform service is making it.

    With signed identities on, a module believes the first only beside the
    second; either alone is refused.
    """
    return {**identity_headers(candidate_id), **service_headers()}


def _latest_appeal_status(signal_id: str, appeals: list[dict]) -> str | None:
    """The newest appeal covering this signal, so a flag always travels with it.

    M18 files one appeal per flag and names it `signal_id`.

    M18 §8: a reviewer must not be able to see a flag without also seeing
    whether the student contested it. The ledger keeps them in one entry so no
    reader can have one without the other.
    """
    covering = [a for a in appeals if str(a.get("signal_id")) == signal_id]
    if not covering:
        return None
    covering.sort(key=lambda a: str(a.get("submitted_at") or ""))
    return str(covering[-1].get("status"))


def ingest_m18(
    db: Session,
    integrity: dict,
    *,
    candidate_id: uuid.UUID,
    appeals: list[dict] | None = None,
    versions: dict | None = None,
) -> IngestResult:
    """Store M18's `SessionIntegrity` as `integrity_signal` entries.

    One entry per signal (key `<kind>/<signal_id>`, value = M18's confidence,
    everything else in `meta`) plus one `band` entry carrying the graded band,
    mode, re-probe counts, when the student was told, and the attestation. A
    re-delivery after an appeal or a re-probe changes `resolution` or the appeal
    status, which supersedes the earlier entry and keeps it.

    Kept apart from scores by construction: these are never returned by an
    unfiltered ledger read (FR-19.19), and nothing here becomes a number a score
    could be built from.

    **`disclosed_to_student_at` is recorded, not enforced, here.** M18 §6.9:
    disclosure to the student comes first, always. Whatever later shows these to
    staff must refuse when it is null; there is no staff read of an individual
    ledger yet, so there is nothing to refuse today (see the TODO).

    Quality-gated signals are kept, flagged in `meta`, because M18 does not count
    them toward the band and hiding them would hide that they were suppressed.
    """
    result = IngestResult()
    try:
        session_id = str(integrity["session_id"])
        band = str(integrity["band"])
        mode = str(integrity["mode"])
    except KeyError as exc:
        result.rejected.append(Rejection(0, f"missing field {exc}"))
        return result
    if band not in BANDS:
        result.rejected.append(Rejection(0, f"unknown band {band!r}"))
        return result

    signals = integrity.get("signals") or []
    all_appeals = appeals or []
    base = {
        "candidate_id": str(candidate_id),
        "session_id": session_id,
        "claim_kind": "integrity_signal",
        "versions": versions or {},
        "computed_at": str(integrity["as_of"]) if integrity.get("as_of") else None,
    }
    entries: list[dict] = []
    origin: list[int] = []
    horizon = 0
    for index, sig in enumerate(signals):
        evidence = [{k: e.get(k) for k in _EVIDENCE_FIELDS} for e in sig.get("evidence") or []]
        horizon = max(horizon, int(sig.get("at_ms") or 0) + int(sig.get("duration_ms") or 0))
        try:
            signal_id = str(sig["id"])
            kind = str(sig["kind"])
            confidence = float(sig["confidence"])
        except (KeyError, TypeError, ValueError) as exc:
            result.rejected.append(Rejection(index, f"missing or bad field: {exc}"))
            continue
        entries.append(
            {
                **base,
                "turn_id": str(sig["turn_id"]) if sig.get("turn_id") else None,
                "claim_key": f"{kind}/{signal_id}",
                "value": confidence,
                "evidence": evidence,
                "meta": {
                    "signal_id": signal_id,
                    "kind": kind,
                    "severity": sig.get("severity"),
                    "at_ms": sig.get("at_ms"),
                    "duration_ms": sig.get("duration_ms"),
                    "quality_gated": bool(sig.get("quality_gated")),
                    "action_taken": sig.get("action_taken"),
                    "resolution": sig.get("resolution"),
                    "appeal_status": _latest_appeal_status(signal_id, all_appeals),
                },
            }
        )
        origin.append(index)

    counted = sum(
        1
        for sig in signals
        if not sig.get("quality_gated")
        and sig.get("resolution") not in ("dismissed", "cleared_by_reprobe")
    )
    entries.append(
        {
            **base,
            "turn_id": None,
            "claim_key": "band",
            "value": band,
            "evidence": [
                {
                    "kind": "event_log",
                    "t_start_ms": 0,
                    "t_end_ms": horizon,
                    "description": (
                        f"Band computed by integrity monitoring from {len(signals)} "
                        f"signal(s), {counted} counted."
                    ),
                    "artifact_uri": None,
                }
            ],
            "meta": {
                "mode": mode,
                "reprobes_issued": integrity.get("reprobes_issued"),
                "reprobes_passed": integrity.get("reprobes_passed"),
                "disclosed_to_student_at": (
                    str(integrity["disclosed_to_student_at"])
                    if integrity.get("disclosed_to_student_at")
                    else None
                ),
                "attestation": integrity.get("attestation"),
            },
        }
    )
    origin.append(len(signals))

    return _ingest(
        db,
        entries,
        kind="integrity_signal",
        namespace=M18_NAMESPACE,
        stale=_older_than_current,
        result=result,
        index_of=lambda i: origin[i],
    )


def m13_base_url() -> str:
    return os.getenv("M13_BASE_URL", M13_DEFAULT_URL)


def fetch_m13_entries(
    turn_id: uuid.UUID,
    candidate_id: uuid.UUID,
    *,
    base_url: str | None = None,
    client: httpx.Client | None = None,
) -> list[dict]:
    """Pull one turn's entries from M13, as the student (M13 guards by turn)."""
    url = f"{(base_url or m13_base_url()).rstrip('/')}/v1/evaluations/{turn_id}/outbound"
    owns = client is None
    client = client or httpx.Client(timeout=5.0)
    try:
        response = client.get(url, headers=_call_headers(candidate_id))
        response.raise_for_status()
        return response.json().get("m19_ledger") or []
    finally:
        if owns:
            client.close()


def backfill_m13_turn(
    db: Session,
    turn_id: uuid.UUID,
    candidate_id: uuid.UUID,
    *,
    base_url: str | None = None,
    client: httpx.Client | None = None,
) -> IngestResult:
    return ingest_m13(
        db, fetch_m13_entries(turn_id, candidate_id, base_url=base_url, client=client)
    )
