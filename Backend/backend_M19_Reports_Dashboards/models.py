"""Tables — spec §6.1.

`evidence_ledger` is append-only. Two things enforce that, because either alone
is a promise rather than a property:

* **The database.** SQLite triggers (installed with the table) refuse every
  UPDATE except the one the design needs — stamping `superseded_by` on a row
  that has none — and refuse every DELETE except under a one-shot erasure
  authorisation (EC-19.10). Raw SQL and bulk statements hit these.
* **The ORM.** A `before_flush` hook refuses the same things earlier, with a
  message a developer can act on, on any dialect.

Postgres triggers are not written yet: this module has only been run on SQLite.
Until they exist, Postgres gets the ORM guard only. That is a stated gap, not
an assumption that it is fine.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DDL, JSON, Column, event
from sqlmodel import Field, SQLModel

# Every column that must never change after insert. `superseded_by` is the one
# column allowed to move, and only from NULL to a value.
IMMUTABLE_COLUMNS = (
    "id",
    "candidate_id",
    "session_id",
    "turn_id",
    "claim_kind",
    "claim_key",
    "value_num",
    "value_text",
    "disposition",
    "meta",
    "evidence",
    "versions",
    "computed_at",
)


class LedgerRow(SQLModel, table=True):
    __tablename__ = "evidence_ledger"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    candidate_id: uuid.UUID = Field(index=True)
    session_id: uuid.UUID = Field(index=True)
    turn_id: uuid.UUID | None = None
    claim_kind: str
    claim_key: str
    value_num: float | None = None
    value_text: str | None = None
    #: delivery_signal only: scored / coaching / diagnostic / suppressed (M12 FR-12.9).
    disposition: str | None = None
    #: Claim-specific facts that are not the value (integrity: severity, resolution, ...).
    meta: dict | None = Field(default=None, sa_column=Column(JSON))
    evidence: list = Field(sa_column=Column(JSON, nullable=False))
    versions: dict = Field(sa_column=Column(JSON, nullable=False))
    computed_at: datetime
    superseded_by: uuid.UUID | None = Field(default=None, foreign_key="evidence_ledger.id")


class LedgerErasure(SQLModel, table=True):
    """A one-shot licence to delete one candidate's ledger rows.

    Present only for the length of `ledger.erase_candidate`'s transaction. A
    DELETE with no matching row here is refused by the trigger.
    """

    __tablename__ = "ledger_erasure"

    candidate_id: uuid.UUID = Field(primary_key=True)


def _same(column: str) -> str:
    return f"NEW.{column} IS OLD.{column}"


_UNCHANGED = " AND ".join(_same(c) for c in IMMUTABLE_COLUMNS)

_NO_UPDATE = DDL(
    f"""
    CREATE TRIGGER IF NOT EXISTS evidence_ledger_no_update
    BEFORE UPDATE ON evidence_ledger
    WHEN NOT ({_UNCHANGED} AND OLD.superseded_by IS NULL AND NEW.superseded_by IS NOT NULL)
    BEGIN
      SELECT RAISE(ABORT, 'evidence_ledger is append-only: re-score by appending a new entry');
    END
    """
)

_NO_DELETE = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS evidence_ledger_no_delete
    BEFORE DELETE ON evidence_ledger
    WHEN NOT EXISTS (SELECT 1 FROM ledger_erasure WHERE candidate_id = OLD.candidate_id)
    BEGIN
      SELECT RAISE(ABORT, 'evidence_ledger is append-only: rows are only erased on request');
    END
    """
)

# Both triggers need both tables, and create_all orders tables by foreign key
# only, so hang them on the metadata's after_create (fires after every table).
event.listen(SQLModel.metadata, "after_create", _NO_UPDATE.execute_if(dialect="sqlite"))
event.listen(SQLModel.metadata, "after_create", _NO_DELETE.execute_if(dialect="sqlite"))
