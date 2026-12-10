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

import httpx
from ai_core.guard import identity_headers
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from . import ledger
from .ledger import LedgerEntryIn

#: Namespace for ids derived from M13 deliveries. Never change it: a changed
#: namespace turns every replay into a second answer.
M13_NAMESPACE = uuid.UUID("6f1c1d3e-0000-4000-8000-000000000019")

#: Same rule as M13_NAMESPACE: never change it.
M12_NAMESPACE = uuid.UUID("6f1c1d3e-0000-4000-8000-000000000012")

M13_DEFAULT_URL = "http://127.0.0.1:8113"


@dataclass
class Rejection:
    index: int
    reason: str


@dataclass
class IngestResult:
    appended: int = 0
    superseded: int = 0
    unchanged: int = 0
    rejected: list[Rejection] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "appended": self.appended,
            "superseded": self.superseded,
            "unchanged": self.unchanged,
            "rejected": [{"index": r.index, "reason": r.reason} for r in self.rejected],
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
        and current.versions == entry.versions.model_dump(mode="json")
    )


def _ingest(
    db: Session,
    raw_entries: list[dict],
    *,
    kind: str,
    namespace: uuid.UUID,
    check: Callable[[LedgerEntryIn], str | None] = lambda _e: None,
) -> IngestResult:
    result = IngestResult()
    for index, raw in enumerate(raw_entries):
        try:
            entry = LedgerEntryIn.model_validate(raw)
        except ValidationError as exc:
            result.rejected.append(Rejection(index, _why(raw, exc)))
            continue
        if entry.claim_kind != kind:
            result.rejected.append(
                Rejection(index, f"this channel writes {kind} only, not {entry.claim_kind}")
            )
            continue
        problem = check(entry)
        if problem:
            result.rejected.append(Rejection(index, problem))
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
            elif _unchanged(current, entry):
                result.unchanged += 1  # re-evaluated to the same answer
            else:
                ledger.supersede(db, current.id, entry)
                result.superseded += 1
        except IntegrityError:
            db.rollback()  # a concurrent delivery of the same entry won
            result.unchanged += 1
        except ledger.LedgerError as exc:
            db.rollback()
            result.rejected.append(Rejection(index, str(exc)))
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
        response = client.get(url, headers=identity_headers(candidate_id))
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
