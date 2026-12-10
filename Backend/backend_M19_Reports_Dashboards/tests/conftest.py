"""Shared fixtures. No test opens a socket; the DB is an in-memory SQLite."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from ai_core.db import get_session
from ai_core.evidence import ArtifactState, EvidenceRef, EvidenceSpan, sha256_hex
from ai_core.versions import VersionStamp
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend_M19_Reports_Dashboards import models as _models  # noqa: F401
from backend_M19_Reports_Dashboards.app import app
from backend_M19_Reports_Dashboards.ledger import LedgerEntryIn
from backend_M19_Reports_Dashboards.router import get_audio_signer, get_store

TRANSCRIPT = "Then... um. I think it overwrites?"


class DictStore:
    def __init__(self) -> None:
        self.items: dict[uuid.UUID, str] = {}
        self.gone: set[uuid.UUID] = set()

    def status(self, artifact_id: uuid.UUID) -> ArtifactState:
        if artifact_id in self.gone:
            return ArtifactState.tombstoned
        return ArtifactState.present if artifact_id in self.items else ArtifactState.absent

    def load(self, artifact_id: uuid.UUID) -> str | None:
        return self.items.get(artifact_id)


@pytest.fixture
def db() -> Iterator[Session]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def store() -> DictStore:
    return DictStore()


@pytest.fixture
def client(db: Session, store: DictStore) -> Iterator[TestClient]:
    app.dependency_overrides[get_session] = lambda: db
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_audio_signer] = lambda: (lambda aid: f"https://audio/{aid}?sig=x")
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def make_entry(
    store: DictStore,
    *,
    candidate: uuid.UUID | None = None,
    session: uuid.UUID | None = None,
    value: float | str | None = 2.0,
    artifact_type: str = "transcript",
    key: str = "depth",
    kind: str = "dimension_score",
    disposition: str | None = None,
) -> LedgerEntryIn:
    candidate = candidate or uuid.uuid4()
    session = session or uuid.uuid4()
    artifact = uuid.uuid4()
    store.items[artifact] = TRANSCRIPT
    ref = EvidenceRef(
        kind="span",
        session_id=session,
        turn_id=uuid.uuid4(),
        span=EvidenceSpan(
            artifact_type=artifact_type,  # type: ignore[arg-type]
            artifact_id=artifact,
            start=0,
            end=len(TRANSCRIPT),
            quote=TRANSCRIPT,
            t_ms=680_000,
        ),
        checksum=sha256_hex(TRANSCRIPT),
    )
    return LedgerEntryIn(
        candidate_id=candidate,
        session_id=session,
        claim_kind=kind,  # type: ignore[arg-type]
        claim_key=key,
        value=value,
        disposition=disposition,  # type: ignore[arg-type]
        evidence=[ref],
        versions=VersionStamp(rubric_version="v2.0", code_sha="abc123"),
    )


@pytest.fixture
def entry(store: DictStore) -> LedgerEntryIn:
    return make_entry(store)
