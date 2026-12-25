"""HTTP surface — spec §7, the ledger half only.

Only routes this module can honestly serve today. Access is decided once, on
the router: every route below — and every route added later — passes through
`enforce_access`, so a sixteenth endpoint cannot forget it. A session id is
resolved to the candidate it belongs to, so changing a UUID in the URL is not
an attack.
"""

from __future__ import annotations

import uuid
from typing import Any

from ai_core.db import get_session
from ai_core.guard import candidate_guard
from ai_core.identity import Principal, Role
from ai_core.service import require_service
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlmodel import Session, select

from . import adapters, ledger
from . import evidence as evidence_mod
from .models import LedgerRow


def enforce_access(request: Request, db: Session = Depends(get_session)) -> Principal | None:
    def by_session(session_id: str) -> str | None:
        try:
            sid = uuid.UUID(session_id)
        except ValueError:
            return None
        row = db.exec(select(LedgerRow).where(LedgerRow.session_id == sid)).first()
        return str(row.candidate_id) if row else None

    def by_entry(entry_id: str) -> str | None:
        try:
            row = db.get(LedgerRow, uuid.UUID(entry_id))
        except ValueError:
            return None
        return str(row.candidate_id) if row else None

    return candidate_guard({"session_id": by_session, "entry_id": by_entry})(request)


router = APIRouter(prefix="/v1", dependencies=[Depends(enforce_access)])


def get_store() -> Any:
    """The artifact store. Overridden when M04's episodic tier is wired in."""
    return evidence_mod.NullStore()


def get_audio_signer() -> evidence_mod.AudioSigner | None:
    return None


def _is_admin(principal: Principal | None) -> bool:
    return principal is not None and principal.role is Role.admin


class LedgerEntryOut(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    turn_id: uuid.UUID | None
    claim_kind: str
    claim_key: str
    value: float | str | None
    disposition: str | None
    meta: dict | None
    versions: dict
    computed_at: str
    superseded_by: uuid.UUID | None


def _out(row: LedgerRow) -> LedgerEntryOut:
    return LedgerEntryOut(
        id=row.id,
        session_id=row.session_id,
        turn_id=row.turn_id,
        claim_kind=row.claim_kind,
        claim_key=row.claim_key,
        value=row.value_num if row.value_num is not None else row.value_text,
        disposition=row.disposition,
        meta=row.meta,
        versions=row.versions,
        computed_at=row.computed_at.isoformat(),
        superseded_by=row.superseded_by,
    )


@router.post("/ledger/entries", status_code=201, dependencies=[Depends(require_service)])
def write_entry(entry: ledger.LedgerEntryIn, db: Session = Depends(get_session)) -> dict[str, str]:
    """Module-to-module only. A browser cannot write evidence about a student."""
    try:
        row = ledger.append(db, entry)
    except ledger.LedgerError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"id": str(row.id)}


class M13Batch(BaseModel):
    entries: list[dict]


class M02Batch(BaseModel):
    rows: list[dict]
    versions: dict | None = None
    evidence_by_turn: dict[str, list[dict]] | None = None


class BackfillRequest(BaseModel):
    turn_id: uuid.UUID
    candidate_id: uuid.UUID


class M06Report(BaseModel):
    report: dict
    candidate_id: uuid.UUID
    versions: dict | None = None


class M18Integrity(BaseModel):
    integrity: dict
    candidate_id: uuid.UUID
    appeals: list[dict] | None = None
    versions: dict | None = None


class M06Backfill(BaseModel):
    session_id: uuid.UUID
    candidate_id: uuid.UUID


@router.post("/ledger/ingest/m13", dependencies=[Depends(require_service)])
def ingest_m13(batch: M13Batch, db: Session = Depends(get_session)) -> dict:
    """M13's `ledger_entries` output. Replay-safe; a bad entry does not refuse the rest."""
    return adapters.ingest_m13(db, batch.entries).as_dict()


@router.post("/ledger/ingest/m12", dependencies=[Depends(require_service)])
def ingest_m12(batch: M13Batch, db: Session = Depends(get_session)) -> dict:
    """M12's delivery signals, each with its disposition. Replay-safe, per-entry results."""
    return adapters.ingest_m12(db, batch.entries).as_dict()


@router.post("/ledger/ingest/m18", dependencies=[Depends(require_service)])
def ingest_m18(body: M18Integrity, db: Session = Depends(get_session)) -> dict:
    """An M18 SessionIntegrity (and its appeals) as integrity_signal entries."""
    return adapters.ingest_m18(
        db,
        body.integrity,
        candidate_id=body.candidate_id,
        appeals=body.appeals,
        versions=body.versions,
    ).as_dict()


@router.post("/ledger/ingest/m06", dependencies=[Depends(require_service)])
def ingest_m06(body: M06Report, db: Session = Depends(get_session)) -> dict:
    """An M06 session report: its break points and ceilings, once the session has ended."""
    return adapters.ingest_m06(
        db, body.report, candidate_id=body.candidate_id, versions=body.versions
    ).as_dict()


@router.post("/ledger/backfill/m06", dependencies=[Depends(require_service)])
def backfill_m06(req: M06Backfill, db: Session = Depends(get_session)) -> dict:
    """Pull a finished session's report from M06 and store its break points."""
    try:
        return adapters.backfill_m06_session(db, req.session_id, req.candidate_id).as_dict()
    except Exception as exc:  # noqa: BLE001 - M06 down is a 502, not our 500
        raise HTTPException(status_code=502, detail=f"M06 unavailable: {exc}") from exc


@router.post("/ledger/ingest/m04", dependencies=[Depends(require_service)])
def ingest_m04(batch: M02Batch, db: Session = Depends(get_session)) -> dict:
    """M04 observations as mastery_delta entries (movement + its standard error)."""
    return adapters.ingest_m04(db, batch.rows).as_dict()


@router.post("/ledger/ingest/m02", dependencies=[Depends(require_service)])
def ingest_m02(batch: M02Batch, db: Session = Depends(get_session)) -> dict:
    """M02's coverage_ledger rows. Retryable rejections mean "its evidence is not here yet"."""
    return adapters.ingest_m02(
        db, batch.rows, versions=batch.versions, evidence_by_turn=batch.evidence_by_turn
    ).as_dict()


@router.post("/ledger/backfill/m13", dependencies=[Depends(require_service)])
def backfill_m13(req: BackfillRequest, db: Session = Depends(get_session)) -> dict:
    """Pull one turn from M13 (the catch-up path for evaluations made before M19 ran)."""
    try:
        return adapters.backfill_m13_turn(db, req.turn_id, req.candidate_id).as_dict()
    except Exception as exc:  # noqa: BLE001 - M13 down is a 502, not our 500
        raise HTTPException(status_code=502, detail=f"M13 unavailable: {exc}") from exc


@router.delete("/ledger/candidate/{candidate_id}", tags=["rights"])
def erase_student(
    candidate_id: str,
    db: Session = Depends(get_session),
    principal: Principal | None = Depends(enforce_access),
) -> dict[str, int]:
    """The platform's erase convention: every ledger entry about one student goes.

    The student or an admin asks for it. Nothing stored is not an error.
    """
    if principal is None:
        raise HTTPException(status_code=403, detail="Sign in to delete your data.")
    try:
        cid = uuid.UUID(candidate_id)
    except ValueError:
        return {"deleted": 0}  # every id in the ledger is a UUID, so there is nothing here
    return {"deleted": ledger.erase_candidate(db, cid)}


@router.get("/ledger/{session_id}", response_model=list[LedgerEntryOut])
def read_session(
    session_id: uuid.UUID,
    claim_kind: str | None = Query(default=None),
    db: Session = Depends(get_session),
    principal: Principal | None = Depends(enforce_access),
) -> list[LedgerEntryOut]:
    rows = ledger.for_session(
        db, session_id, claim_kind, include_diagnostic=_is_admin(principal)
    )
    if not rows:
        raise HTTPException(status_code=404, detail="No ledger entries for this session.")
    return [_out(r) for r in rows]


@router.get(
    "/ledger/entry/{entry_id}/evidence",
    response_model=list[evidence_mod.ResolvedEvidence],
)
def read_evidence(
    entry_id: uuid.UUID,
    db: Session = Depends(get_session),
    store: Any = Depends(get_store),
    signer: evidence_mod.AudioSigner | None = Depends(get_audio_signer),
    principal: Principal | None = Depends(enforce_access),
) -> list[evidence_mod.ResolvedEvidence]:
    row = db.get(LedgerRow, entry_id)
    if row is None or (row.disposition == "diagnostic" and not _is_admin(principal)):
        raise HTTPException(status_code=404, detail="No such ledger entry.")
    return evidence_mod.resolve_entry(row, store, signer)
