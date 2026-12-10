"""Resolving a ledger entry's evidence for display — spec §3.2 (1), §7, EC-19.3.

Audio expires at 180 days; the score and the quote persist. So a displayed
citation degrades in order — playable audio, then the quote as text, then
"evidence no longer available" — and never breaks the page.

Resolution itself is `ai_core.evidence.resolve`; this adds only what is M19's:
the audio rule and the shape the evidence drawer renders.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Literal

from ai_core.evidence import (
    ArtifactState,
    ArtifactStore,
    EvidenceRef,
    EvidenceState,
    resolve,
)
from pydantic import BaseModel

from .models import LedgerRow

#: Signs a short-lived URL for an audio artifact; None when it cannot.
AudioSigner = Callable[[uuid.UUID], str | None]

AUDIO_GONE = "audio no longer stored"
EVIDENCE_GONE = "evidence no longer available"


class ResolvedEvidence(BaseModel):
    state: Literal["resolved", "text_only", "unavailable"]
    #: The quote to show. Only ever text we hold; never reconstructed.
    quote: str | None = None
    t_ms: int | None = None
    #: Present only when audio can really be played.
    audio_uri: str | None = None
    #: Shown in place of a missing play button / missing quote.
    note: str | None = None
    #: For a developer log, not the student.
    detail: str


def resolve_ref(
    ref: EvidenceRef, store: ArtifactStore, sign_audio: AudioSigner | None = None
) -> ResolvedEvidence:
    resolution = resolve(ref, store)
    span = ref.span
    is_audio = span is not None and span.artifact_type == "audio"

    if resolution.state is EvidenceState.resolved:
        uri = None
        note = None
        if is_audio and span is not None:
            uri = sign_audio(span.artifact_id) if sign_audio else None
            if uri is None:
                note = "audio unavailable right now"
        return ResolvedEvidence(
            state="resolved",
            quote=span.quote if span else None,
            t_ms=span.t_ms if span else None,
            audio_uri=uri,
            note=note,
            detail=resolution.detail,
        )

    if resolution.state is EvidenceState.tombstoned:
        # Retention removed the artifact after the score was written. The quote
        # stored on the ref is what the student actually said, so it stays.
        if span is not None and span.quote:
            return ResolvedEvidence(
                state="text_only",
                quote=span.quote,
                t_ms=span.t_ms,
                note=AUDIO_GONE if is_audio else resolution.display_note,
                detail=resolution.detail,
            )
        return ResolvedEvidence(state="unavailable", note=EVIDENCE_GONE, detail=resolution.detail)

    # Unresolvable (checksum mismatch, wrong span, missing). Do NOT fall back to
    # the stored quote: a citation we could not verify is a false one.
    return ResolvedEvidence(state="unavailable", note=EVIDENCE_GONE, detail=resolution.detail)


def resolve_integrity(raw: dict) -> ResolvedEvidence:
    """M18 evidence is a description of a window, with nothing to check it against.

    Said as such: `text_only`, never `resolved`, so nothing downstream can mistake
    it for a verified quote.
    """
    return ResolvedEvidence(
        state="text_only",
        quote=raw["description"],
        t_ms=raw["t_start_ms"],
        note="Recorded by integrity monitoring; not independently checkable here.",
        detail=f"integrity evidence ({raw['kind']}), no checksum",
    )


def resolve_entry(
    row: LedgerRow, store: ArtifactStore, sign_audio: AudioSigner | None = None
) -> list[ResolvedEvidence]:
    if row.claim_kind == "integrity_signal":
        return [resolve_integrity(raw) for raw in row.evidence]
    return [
        resolve_ref(EvidenceRef.model_validate(raw), store, sign_audio) for raw in row.evidence
    ]


class NullStore:
    """The store when none is wired: every artifact is absent, honestly."""

    def status(self, artifact_id: uuid.UUID) -> ArtifactState:  # noqa: ARG002
        return ArtifactState.absent

    def load(self, artifact_id: uuid.UUID) -> None:  # noqa: ARG002
        return None
