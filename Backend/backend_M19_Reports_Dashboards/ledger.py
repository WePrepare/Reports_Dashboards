"""The Evidence Ledger — spec §6.1, FR-19.1, FR-19.2.

Everything a report or dashboard shows is a row here. Nothing reads another
module directly (trap 1), so there is exactly one answer to "why is this number
what it is".

Writes are `append` and `supersede`. There is no `update` and no `delete`
except `erase_candidate`, the one path a student's deletion request takes
(EC-19.10), which says what it did and what it could not undo.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from ai_core.evidence import EvidenceRef
from ai_core.versions import VersionStamp
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, event, or_
from sqlalchemy.orm import Session as OrmSession
from sqlmodel import Session, select

from .models import IMMUTABLE_COLUMNS, LedgerErasure, LedgerRow

ClaimKind = Literal[
    "dimension_score",
    "delivery_signal",
    "coverage",
    "mastery_delta",
    "break_point",
    "integrity_signal",
    "oa_score",
    "gd_metric",
]


Disposition = Literal["scored", "coaching", "diagnostic", "suppressed"]


class IntegrityEvidence(BaseModel):
    """M18's evidence: a described window of an event log, clip or edit.

    Not an `EvidenceRef`: M18 evidence has no artifact id or checksum to verify
    against, only a student-readable description and a time window. It is stored
    as given and shown as a description — never as verified evidence.
    """

    kind: Literal[
        "event_log", "transcript_span", "audio_clip", "frame_hash", "keystroke_window", "code_diff"
    ]
    t_start_ms: int = Field(ge=0)
    t_end_ms: int = Field(ge=0)
    description: str = Field(min_length=1)
    artifact_uri: str | None = None

    @model_validator(mode="after")
    def _ordered(self) -> IntegrityEvidence:
        if self.t_end_ms < self.t_start_ms:
            raise ValueError("evidence window ends before it starts")
        return self


class LedgerError(ValueError):
    """A write the ledger refuses. The message says why, for the producer."""


class LedgerEntryIn(BaseModel):
    """What a producing module sends. Validated before anything is stored.

    `evidence` is required and non-empty: a number with no evidence is exactly
    what Rule 3 forbids, so it cannot be written, which is cheaper than finding
    it on a screen.
    """

    #: Set by adapters whose source can replay a delivery: a content-derived id
    #: makes the replay a no-op instead of a second answer.
    id: uuid.UUID | None = None
    candidate_id: uuid.UUID
    session_id: uuid.UUID
    turn_id: uuid.UUID | None = None
    claim_kind: ClaimKind
    claim_key: str = Field(min_length=1)
    value: float | str | None = None
    #: M12's validity gate, carried through so it stays enforceable here. Required
    #: for delivery_signal and forbidden elsewhere.
    disposition: Disposition | None = None
    evidence: list[EvidenceRef | IntegrityEvidence] = Field(min_length=1)
    #: Claim-specific facts (integrity_signal only for now).
    meta: dict | None = None
    versions: VersionStamp
    computed_at: datetime | None = None

    @model_validator(mode="after")
    def _disposition_matches_the_claim(self) -> LedgerEntryIn:
        if self.claim_kind == "delivery_signal":
            if self.disposition is None:
                raise ValueError("a delivery_signal needs a disposition")
            numeric = isinstance(self.value, int | float) and not isinstance(self.value, bool)
            if self.disposition == "scored" and not numeric:
                raise ValueError("a scored signal needs a numeric value")
            if self.disposition == "suppressed" and not (
                isinstance(self.value, str) and self.value.strip()
            ):
                raise ValueError("a suppressed signal carries its reason, as text, and no number")
        elif self.disposition is not None:
            raise ValueError(f"disposition applies to delivery_signal, not {self.claim_kind}")
        return self

    @model_validator(mode="after")
    def _evidence_matches_the_claim(self) -> LedgerEntryIn:
        integrity = self.claim_kind == "integrity_signal"
        for ref in self.evidence:
            if integrity != isinstance(ref, IntegrityEvidence):
                raise ValueError(
                    "only integrity_signal carries integrity evidence, and it carries nothing else"
                )
        if self.meta is not None and not integrity:
            raise ValueError(f"meta applies to integrity_signal, not {self.claim_kind}")
        return self

    @model_validator(mode="after")
    def _refs_belong_to_the_session(self) -> LedgerEntryIn:
        for ref in self.evidence:
            if isinstance(ref, IntegrityEvidence):
                continue
            if ref.session_id != self.session_id:
                raise ValueError(
                    f"evidence cites session {ref.session_id}, entry is for {self.session_id}"
                )
        return self


def _row(entry: LedgerEntryIn) -> LedgerRow:
    value = entry.value
    if isinstance(value, bool):  # bool is an int; a flag is not a score
        raise LedgerError("a bool is not a ledger value; use 0/1 or a string")
    return LedgerRow(
        **({"id": entry.id} if entry.id else {}),
        candidate_id=entry.candidate_id,
        session_id=entry.session_id,
        turn_id=entry.turn_id,
        claim_kind=entry.claim_kind,
        claim_key=entry.claim_key,
        value_num=float(value) if isinstance(value, int | float) else None,
        value_text=value if isinstance(value, str) else None,
        disposition=entry.disposition,
        meta=entry.meta,
        evidence=[ref.model_dump(mode="json") for ref in entry.evidence],
        versions=entry.versions.model_dump(mode="json"),
        computed_at=entry.computed_at or datetime.now(UTC),
    )


def append(db: Session, entry: LedgerEntryIn) -> LedgerRow:
    row = _row(entry)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def supersede(db: Session, old_id: uuid.UUID, entry: LedgerEntryIn) -> LedgerRow:
    """Re-score: append the new entry and point the old one at it.

    The old row stays — "we re-scored under rubric v2.1" is only displayable if
    the v2.0 number still exists. Refuses to fork: superseding a row that is
    already superseded would leave two live answers to one question.
    """
    old = db.get(LedgerRow, old_id)
    if old is None:
        raise LedgerError(f"no ledger entry {old_id}")
    if old.superseded_by is not None:
        raise LedgerError(f"entry {old_id} is already superseded by {old.superseded_by}")
    same = (
        old.candidate_id == entry.candidate_id
        and old.session_id == entry.session_id
        and old.claim_kind == entry.claim_kind
        and old.claim_key == entry.claim_key
    )
    if not same:
        raise LedgerError("a re-score must keep candidate, session, claim_kind and claim_key")
    new = _row(entry)
    db.add(new)
    db.flush()
    old.superseded_by = new.id
    db.add(old)
    db.commit()
    db.refresh(new)
    return new


def for_session(
    db: Session,
    session_id: uuid.UUID,
    claim_kind: str | None = None,
    *,
    include_diagnostic: bool = False,
    include_integrity: bool = False,
) -> list[LedgerRow]:
    """Current (not superseded) entries for a session, oldest first.

    `diagnostic` signals are internal (M12 §6.8) and are left out unless asked
    for, so a surface that forgets to filter still cannot show one.

    `integrity_signal` entries are left out too unless that kind is asked for by
    name: integrity information never sits beside scores (FR-19.19), so an
    unfiltered read must not put it there.
    """
    stmt = select(LedgerRow).where(
        LedgerRow.session_id == session_id,
        LedgerRow.superseded_by == None,  # noqa: E711 - SQL IS NULL
    )
    if claim_kind != "integrity_signal" and not include_integrity:
        stmt = stmt.where(LedgerRow.claim_kind != "integrity_signal")
    if not include_diagnostic:
        stmt = stmt.where(
            or_(LedgerRow.disposition == None, LedgerRow.disposition != "diagnostic")  # noqa: E711
        )
    if claim_kind:
        stmt = stmt.where(LedgerRow.claim_kind == claim_kind)
    return list(db.exec(stmt.order_by(LedgerRow.computed_at)).all())


def current_for_claim(
    db: Session,
    session_id: uuid.UUID,
    turn_id: uuid.UUID | None,
    claim_kind: str,
    claim_key: str,
) -> LedgerRow | None:
    """The live (not superseded) entry for one claim on one turn, if any."""
    stmt = select(LedgerRow).where(
        LedgerRow.session_id == session_id,
        LedgerRow.claim_kind == claim_kind,
        LedgerRow.claim_key == claim_key,
        LedgerRow.superseded_by == None,  # noqa: E711 - SQL IS NULL
    )
    stmt = stmt.where(
        LedgerRow.turn_id == turn_id if turn_id else LedgerRow.turn_id == None  # noqa: E711
    )
    return db.exec(stmt).first()


def history(db: Session, candidate_id: uuid.UUID, claim_key: str) -> list[LedgerRow]:
    """Every entry for a claim across sessions, superseded ones included."""
    stmt = (
        select(LedgerRow)
        .where(LedgerRow.candidate_id == candidate_id, LedgerRow.claim_key == claim_key)
        .order_by(LedgerRow.computed_at)
    )
    return list(db.exec(stmt).all())


def erase_candidate(db: Session, candidate_id: uuid.UUID) -> int:
    """Delete one student's ledger rows on request (EC-19.10). Returns the count.

    Cohort aggregates already computed from these rows are NOT recomputed, and
    this function cannot change that — the caller must tell the student so.
    The licence row exists only inside this transaction.
    """
    db.add(LedgerErasure(candidate_id=candidate_id))
    db.flush()
    # Core DELETE: the ORM guard below refuses session.delete(row) on purpose.
    # Superseded rows reference their successors, so clear the pointers by
    # deleting everything for this candidate in one statement.
    result = db.execute(delete(LedgerRow).where(LedgerRow.candidate_id == candidate_id))
    db.execute(delete(LedgerErasure).where(LedgerErasure.candidate_id == candidate_id))
    db.commit()
    return result.rowcount or 0


# -- ORM guard ----------------------------------------------------------------


@event.listens_for(OrmSession, "before_flush")
def _refuse_mutation(session: OrmSession, _ctx: object, _instances: object) -> None:
    for obj in session.deleted:
        if isinstance(obj, LedgerRow):
            raise LedgerError("evidence_ledger is append-only: deletes go through erase_candidate")
    for obj in session.dirty:
        if not isinstance(obj, LedgerRow) or not session.is_modified(obj):
            continue
        state = obj._sa_instance_state  # noqa: SLF001
        for column in IMMUTABLE_COLUMNS:
            if state.attrs[column].history.has_changes():
                raise LedgerError(f"evidence_ledger is append-only: {column} cannot change")
        hist = state.attrs["superseded_by"].history
        if hist.has_changes() and (hist.deleted and hist.deleted[0] is not None):
            raise LedgerError("evidence_ledger is append-only: superseded_by is set once")
