"""AC-19.5 [GATE]: the ledger is append-only — enforced by schema, proved by test."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.exc import DatabaseError
from sqlmodel import Session

from backend_M19_Reports_Dashboards import ledger
from backend_M19_Reports_Dashboards.models import LedgerRow

from .conftest import DictStore, make_entry

pytestmark = pytest.mark.gate


def test_append_then_read(db: Session, entry: ledger.LedgerEntryIn) -> None:
    row = ledger.append(db, entry)
    assert [r.id for r in ledger.for_session(db, entry.session_id)] == [row.id]
    assert row.value_num == 2.0 and row.value_text is None


def test_text_value_is_stored_as_text(db: Session, store: DictStore) -> None:
    row = ledger.append(db, make_entry(store, value="partial", kind="coverage", key="R-3"))
    assert row.value_text == "partial" and row.value_num is None


def test_entry_without_evidence_is_refused(entry: ledger.LedgerEntryIn) -> None:
    with pytest.raises(ValueError):
        ledger.LedgerEntryIn(**{**entry.model_dump(), "evidence": []})


def test_evidence_from_another_session_is_refused(entry: ledger.LedgerEntryIn) -> None:
    with pytest.raises(ValueError, match="evidence cites session"):
        ledger.LedgerEntryIn(**{**entry.model_dump(), "session_id": uuid.uuid4()})


def test_orm_update_is_refused(db: Session, entry: ledger.LedgerEntryIn) -> None:
    row = ledger.append(db, entry)
    row.value_num = 4.0
    db.add(row)
    with pytest.raises(ledger.LedgerError, match="value_num"):
        db.commit()
    db.rollback()


def test_orm_delete_is_refused(db: Session, entry: ledger.LedgerEntryIn) -> None:
    row = ledger.append(db, entry)
    db.delete(row)
    with pytest.raises(ledger.LedgerError, match="append-only"):
        db.commit()
    db.rollback()


def test_bulk_update_is_refused_by_the_database(db: Session, entry: ledger.LedgerEntryIn) -> None:
    ledger.append(db, entry)
    with pytest.raises(DatabaseError, match="append-only"):
        db.execute(update(LedgerRow).values(value_num=4.0))
    db.rollback()


def test_raw_sql_update_and_delete_are_refused(db: Session, entry: ledger.LedgerEntryIn) -> None:
    ledger.append(db, entry)
    for stmt in ("UPDATE evidence_ledger SET claim_key='x'", "DELETE FROM evidence_ledger"):
        with pytest.raises(DatabaseError, match="append-only"):
            db.execute(text(stmt))
        db.rollback()


def test_supersede_keeps_the_old_row_and_serves_the_new(
    db: Session, entry: ledger.LedgerEntryIn
) -> None:
    old = ledger.append(db, entry)
    new = ledger.supersede(db, old.id, entry.model_copy(update={"value": 3.0}))
    assert [r.id for r in ledger.for_session(db, entry.session_id)] == [new.id]
    both = ledger.history(db, entry.candidate_id, entry.claim_key)
    assert {r.id for r in both} == {old.id, new.id}
    db.refresh(old)
    assert old.superseded_by == new.id and old.value_num == 2.0


def test_supersede_cannot_fork_or_cross_claims(db: Session, entry: ledger.LedgerEntryIn) -> None:
    old = ledger.append(db, entry)
    ledger.supersede(db, old.id, entry)
    with pytest.raises(ledger.LedgerError, match="already superseded"):
        ledger.supersede(db, old.id, entry)
    other = ledger.append(db, entry.model_copy(update={"claim_key": "clarity"}))
    with pytest.raises(ledger.LedgerError, match="must keep"):
        ledger.supersede(db, other.id, entry)


def test_superseded_by_cannot_be_repointed(db: Session, entry: ledger.LedgerEntryIn) -> None:
    old = ledger.append(db, entry)
    ledger.supersede(db, old.id, entry)
    with pytest.raises(DatabaseError, match="append-only"):
        db.execute(update(LedgerRow).where(LedgerRow.id == old.id).values(superseded_by=None))
    db.rollback()


def test_erase_candidate_removes_only_that_candidate(db: Session, store: DictStore) -> None:
    mine = make_entry(store)
    theirs = make_entry(store)
    old = ledger.append(db, mine)
    ledger.supersede(db, old.id, mine)
    ledger.append(db, theirs)
    assert ledger.erase_candidate(db, mine.candidate_id) == 2
    assert ledger.for_session(db, mine.session_id) == []
    assert len(ledger.for_session(db, theirs.session_id)) == 1
    # The licence does not linger: a later bare delete is refused again.
    with pytest.raises(DatabaseError, match="append-only"):
        db.execute(delete(LedgerRow))
    db.rollback()
