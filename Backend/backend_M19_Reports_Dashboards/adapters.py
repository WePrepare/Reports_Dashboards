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


def m13_entry_id(entry: LedgerEntryIn) -> uuid.UUID:
    versions = json.dumps(entry.versions.model_dump(mode="json"), sort_keys=True)
    anchor = "|".join(
        [
            str(entry.session_id),
            str(entry.turn_id or ""),
            entry.claim_kind,
            entry.claim_key,
            repr(entry.value),
            versions,
            entry.computed_at.isoformat() if entry.computed_at else "",
        ]
    )
    return uuid.uuid5(M13_NAMESPACE, anchor)


def _why(raw: dict, exc: ValidationError) -> str:
    if not raw.get("evidence"):
        return (
            "no evidence: the score carries no spans (a dimension with evidence_required "
            "false), and the ledger does not store a number it cannot trace"
        )
    first = exc.errors()[0]
    return f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}"


def ingest_m13(db: Session, raw_entries: list[dict]) -> IngestResult:
    """Store M13's `ledger_entries(...)` output. Idempotent; per-entry failures."""
    result = IngestResult()
    for index, raw in enumerate(raw_entries):
        try:
            entry = LedgerEntryIn.model_validate(raw)
        except ValidationError as exc:
            result.rejected.append(Rejection(index, _why(raw, exc)))
            continue
        if entry.claim_kind != "dimension_score":
            result.rejected.append(
                Rejection(index, f"M13 writes dimension_score only, not {entry.claim_kind}")
            )
            continue

        entry = entry.model_copy(update={"id": m13_entry_id(entry)})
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
            elif (
                current.value_num == entry.value
                and current.versions == entry.versions.model_dump(mode="json")
            ):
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
