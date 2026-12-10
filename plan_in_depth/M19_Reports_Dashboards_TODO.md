# M19 — TODO · Reports, Evidence Ledger & Dashboards

> **Completion: 5%** — 0 of 21 functional requirements met, 2 partial (FR-19.1, FR-19.2). The Evidence Ledger foundation is built and tested (`main`, commit `8bb9830`); no producer writes to it yet and no report or dashboard reads from it.
>
> _Method: `(met + ½ × partial) ÷ total`, counted from the spec, 2026-08-28; recounted 2026-12-10. One measure applied the same way to all nineteen modules so they compare; it counts requirements, not screens or gates._

Task list for taking **M19 — Reports, Evidence Ledger & Dashboards** to 100% of [M19_Reports_Dashboards.md](M19_Reports_Dashboards.md).

> **This is the branch that holds the plan.** The `todo` branch carries the
> spec and this list and nothing else, so the module's own history stays
> about its code. Sync it here when something lands.

> **Read this first when starting a session on M19.** It is the running state of
> the module: what is done, what is next, and what is deliberately deferred.
> Update it as things land — a stale list is worse than no list, because the
> next session trusts it.

- **Repo:** `Reports_Dashboards` — code on `main` (`Backend/backend_M19_Reports_Dashboards/`)

Legend: ✅ done · 🟡 partly done · ⬜ not started

---

## 0. Ideas and scouting

Things worth building that did not come from the spec — usually from reading
somebody else's implementation. **New ideas go at the top of this section.**

The rule we keep arriving at: borrow a **technique**, not a **component**. The
platform's contracts — character offsets, per-fact provenance, permanent
evidence — are more demanding than general-purpose tools assume, so integration
usually costs more than reimplementing the one idea we actually wanted.

_Nothing scouted for this module yet._

---

## 1. Where the module stands

| | |
|---|---|
| Status | **Foundation slice built.** Backend only: ledger, evidence resolution, guarded router, 22 tests. No frontend, no producers, no reports, no dashboards. |
| Spec | Written, and the source of every row below. |
| Scope | 21 functional requirements (12 of them P0), 12 acceptance metrics (5 release-blocking), 15 edge cases. |

**Built (2026-12-10, spec build-order days 1 and 3, partly):**

- `evidence_ledger` table, append-only by SQLite triggers **and** an ORM guard.
- `ledger.append / supersede / for_session / history / erase_candidate`.
- Evidence resolution on `ai_core.evidence.resolve`, with the audio-expiry degradation.
- `/v1` router behind `candidate_guard`; `POST /v1/ledger/entries` is service-only.
- **M13 write adapter** (`adapters.py`): `POST /v1/ledger/ingest/m13` takes M13's `emit.ledger_entries` output; `POST /v1/ledger/backfill/m13` pulls a turn from M13's `/outbound`. Replay-safe (content-derived ids), re-scores supersede, a bad entry is rejected with a reason without refusing the batch. Checked against M13's real `ledger_entries` output.
- **M12 write adapter** (`adapters.ingest_m12`, `POST /v1/ledger/ingest/m12`, plus `fused_to_entries` for M12's `FusedAssessment`). **M12 is not built, so this pins the contract rather than consuming real output.** Every `delivery_signal` carries M12's disposition (scored / coaching / diagnostic / suppressed) as a new immutable ledger column; scored needs a number, suppressed carries its reason and no number, a signal with no extractor versions is refused, and `diagnostic` is never served to a student (admin only).
- **M02 write adapter** (`adapters.ingest_m02`, `POST /v1/ledger/ingest/m02`): takes M02's `coverage_ledger` rows and writes one `coverage` entry per (requirement, turn) at the furthest state reached. Evidence is the turn's transcript spans, taken from M13's entries already in the ledger (or supplied). A turn whose evidence has not landed is a **retryable** rejection. A late older state never moves a scored turn back. `claim_key` is `<jd_id>/<requirement_id>`, because M02's requirement ids are unique only within one parse.
- **M04 write adapter** (`adapters.ingest_m04`, `POST /v1/ledger/ingest/m04`, plus `chain_theta_before`): each observation that moved the estimate becomes two `mastery_delta` entries — the movement (`theta_after - theta_before`, key = concept) and its standard error (key = `<concept>.se`), so the composer can refuse to report a move smaller than the noise. Propagated, retracted and non-moving observations are ignored. M04's estimator and ontology versions are stamped into `extractor_versions`.
- **M06 write adapter** (`adapters.ingest_m06`, `POST /v1/ledger/ingest/m06`, and a pull: `POST /v1/ledger/backfill/m06` reads M06's `GET /v1/interviews/{id}/report`): a `break_point` entry per question where the ladder found the break (key = concept, value = rung) and a `<concept>.ceiling` entry where it found a ceiling. Evidence is the student's answer at that rung (M06's turn id is the artifact id). Words the recogniser was unsure of are never quoted: the span is cut to the longest clean stretch, or the entry is rejected. Only `ended` sessions; retries, skips and moved-on questions are ignored. Checked against M06's real `QuestionReport`/`Exchange` models.
- **M18 write adapter** (`adapters.ingest_m18`, `POST /v1/ledger/ingest/m18`): `integrity_signal` entries — one per signal (key `<kind>/<signal_id>`, value = M18's confidence, severity / resolution / quality-gated / action / **appeal status** in a new immutable `meta` column) plus one `band` entry (band, mode, re-probe counts, `disclosed_to_student_at`, attestation). A resolution or appeal change supersedes and keeps history. Integrity evidence is a described window with no checksum, so it resolves as `text_only`, never as verified. **Integrity entries are excluded from every ledger read unless `claim_kind=integrity_signal` is named** (FR-19.19). Checked against M18's real `SessionIntegrity` model.
- `module.json` (port 8119, every dependency optional) and the pyproject pin to Platform_Core v0.43.2.

**Known gaps in what exists:**

- Postgres: no triggers, so there the ORM guard is the only enforcement. Only run on SQLite.
- Tested against the local Platform_Core checkout, not the pinned tag.
- No Alembic migration; tables come from `create_all`.
- `get_store()` returns a store where every artifact is absent, so evidence resolves to "unavailable" until M04's episodic tier is wired in.
- `get_audio_signer()` returns none, so audio never plays outside tests.
- **M13 does not push yet.** M13 has no outbox channel to M19 (its `delivery.py` says so), so entries arrive only by backfill until M13 adds one.
- **M13 scores on `evidence_required: false` dimensions are not stored** — no spans, no entry (FR-19.2). They are reported back as rejections; decide whether those dimensions should ever be displayed.
- The ledger stores M13's `raw_score`, as M13 emits it, not the calibrated value.
- **M12's real output is unknown.** The mapping in `fused_to_entries` follows spec §5; `FusedAssessment` names no session, candidate or artifact, so the caller must supply them. Re-check against M12 when it exists.
- `disposition` is a new column and there is no migration: a `dev.db` made before it needs deleting.
- **M02 cannot be pulled yet.** Its `GET /coverage/...` report has counts and scores per requirement but no turn ids, so a requirement cannot be tied to evidence. M02 needs to expose its per-turn rows (or push them); until then this adapter only takes pushed rows.
- **"Promised but never asked" is not in the ledger** (no turn, no evidence). The composer must read it from M02's plan and compare.
- Coverage entries wait on M13: no M13 entry for a turn means no evidence, so coverage for a session with no scoring yet is retryable, not stored (EC-19.2 needs a transcript-only evidence source).
- **M04 cannot be pulled yet.** `evidence_for` returns `theta_after` but no `theta_before`, `turn_id` or `versions`, and `/trajectory` has no observation ids or evidence. M04 needs to expose them (or push). `chain_theta_before` can rebuild `theta_before`, but only from a complete chain.
- **`VersionStamp.comparable_to` ignores the estimator and ontology.** M04's versions sit in `extractor_versions`, so a delta from a changed estimator would still compare as comparable. The fix is in Platform_Core, not here.
- **A retraction after ingest is not propagated** (the ledger is append-only); it has to arrive as the student's erasure.
- **Observations with no `turn_id`** (a drill with no turn) are rejected, not stored.
- M04's episodic tier (`m04_artifacts`) is the natural `ArtifactStore` for evidence resolution; `get_store()` is not wired to it yet.
- **Decision: `aborted` M06 sessions are refused.** M06 uses that status both for a student leaving early and for a failure on its side ("doesn't count"), and the report does not say which. Whether an early exit's break points should count (EC-19.1) is open; M06 would need to say which it was.
- **M06's report has no candidate id**; the caller supplies it, so the push route trusts the service caller.
- **Disclosure-first is recorded, not enforced.** M18 §6.9 says the student is told before staff can see a flag. `disclosed_to_student_at` is stored on the `band` entry; whatever gives staff an individual integrity view (FR-19.18) must refuse when it is null. Nothing does yet.
- **The `band` of a clean session cites a generated description**, since "no signals" has no evidence to point at. It states how many signals the band was computed from.
- M18's `as_of` (when the snapshot was taken) is optional in the payload; without it, ordering between snapshots falls back to arrival order.
- `not_assessed` is accepted as a band (M18's failure table names it) although M18's `Band` type does not list it yet.
- Ledger reads are student-only: an officer's reason-gated view needs the access log (FR-19.18).

**Next:** adapters for M10 and M14 (`oa_score`, `gd_metric`), then the report composer. (M13, M12, M2, M4, M6 and M18 are done.)

---

## 2. Functional requirements

Spec §4, verbatim. This is the authoritative list.

| FR | | Priority |
|---|---|---|
| FR-19.1 | 🟡 Append-only Evidence Ledger — built; no surface renders from it yet | P0 |
| FR-19.2 | 🟡 Entries cannot be written without evidence, and evidence resolves — nothing displays a number yet | P0 |
| FR-19.3 | ⬜ Report composed async post-session; cached and versioned | P0 |
| FR-19.4 | ⬜ Sections degrade independently; a report always exists | P0 |
| FR-19.5 | ⬜ "The one line that cost you most" with audio playback | P0 |
| FR-19.6 | ⬜ Per-answer breakdown with evidence and full-credit checklists | P0 |
| FR-19.7 | ⬜ Delivery/presence in a visually separate section | P0 |
| FR-19.8 | ⬜ Coverage vs JD report | P0 |
| FR-19.9 | ⬜ vs-last-time deltas, version-scoped | P1 |
| FR-19.10 | ⬜ Interview autopsy: the 3 turning-point moments | P1 |
| FR-19.11 | ⬜ Break-point map per concept | P1 |
| FR-19.12 | ⬜ PDF export + a plain-language "family explainer" one-pager | P1 |
| FR-19.13 | ⬜ Student longitudinal dashboard | P1 |
| FR-19.14 | ⬜ Placement-cell cohort dashboard with action buttons | P1 |
| FR-19.15 | ⬜ Weak-area heatmap framed as curriculum feedback | P1 |
| FR-19.16 | ⬜ At-risk list sorted by actionability, framed as support | P1 |
| FR-19.17 | ⬜ k-anonymity ≥ 20 for any comparative statistic | P0 |
| FR-19.18 | ⬜ RBAC + logged reason for individual views + student-visible access log | P0 |
| FR-19.19 | ⬜ Integrity information in a separate section, never near scores | P0 |
| FR-19.20 | ⬜ Before/after pilot analytics with a pre-pilot baseline | P1 |
| FR-19.21 | ⬜ Report ready ≤ 60 s after session end | P0 |

---

## 3. Acceptance gates

Spec §13. A **[GATE]** is release-blocking; the rest are tracked.

| AC | | Target |
|---|---|---|
| AC-19.1 **[GATE]** | ⬜ Displayed numbers traceable to ledger + evidence | 100% |
| AC-19.2 **[GATE]** | ⬜ Every session produces a report | 100% |
| AC-19.3 **[GATE]** | ⬜ k-anonymity on comparative stats | ≥ 20, enforced in the view |
| AC-19.4 **[GATE]** | ⬜ Individual views without a logged reason | 0 |
| AC-19.5 **[GATE]** | 🟡 Ledger is append-only | schema + test enforced — SQLite triggers + ORM guard, `tests/test_ledger.py`; Postgres triggers missing |
| AC-19.6 | ⬜ Report ready after session end | ≤ 60 s p95 |
| AC-19.7 | ⬜ Students who open their report | ≥ 85% |
| AC-19.8 | ⬜ Students who click the next action | ≥ 40% |
| AC-19.9 | ⬜ Students who play the one-line audio | ≥ 55% (the signature feature's KPI) |
| AC-19.10 | ⬜ Placement officer weekly active use | ≥ 1 session/week during drive season |
| AC-19.11 | ⬜ Insight buttons clicked per officer session | ≥ 1 |
| AC-19.12 | ⬜ Pilot: readiness vs outcome correlation | ρ ≥ 0.4 |

---

## 4. Edge cases

Spec §12. Listed in full, because several are one afternoon each and are the
difference between a demo and a product.

| EC | | Expected behaviour |
|---|---|---|
| EC-19.1 | ⬜ Session aborted at turn 3 | Short report, framed as a warm-up, no score recorded |
| EC-19.2 | ⬜ All evaluations pending at compose time | Report with transcript + coverage; auto-updates and notifies when scoring lands |
| EC-19.3 | 🟡 Audio expired (>180 days) | Quote shown as text; play button absent with "audio no longer stored" — API returns this, no screen yet |
| EC-19.4 | ⬜ Rubric changed since the session | Re-scored where possible; both shown; marker on the trend |
| EC-19.5 | ⬜ Cohort of 12 | All comparative stats suppressed with the reason shown |
| EC-19.6 | ⬜ Student has 1 session | No deltas; "come back after one more and I'll show you the change" |
| EC-19.7 | ⬜ Perfect session | "The line that won you the most"; next action is a stretch |
| EC-19.8 | ⬜ Integrity flag present | Its own section, after everything; scores untouched |
| EC-19.9 | ⬜ Officer opens a student without a reason | Blocked; the reason field is required, not optional |
| EC-19.10 | 🟡 Student requests deletion | Reports deleted, ledger entries deleted, cohort aggregates already computed are not recomputed — **and we say so** — `erase_candidate` deletes ledger rows; reports and the notice do not exist yet |
| EC-19.11 | ⬜ Export requested for 118 students | Async job, logged, delivered as a signed link |
| EC-19.12 | ⬜ Two officers view the same student | Both logged; both visible to the student |
| EC-19.13 | ⬜ PDF generation fails | Web report still available; retry offered |
| EC-19.14 | ⬜ One line selection finds only trivial quotes | Section omitted rather than showing "Um." |
| EC-19.15 | ⬜ Delivery available but content scoring failed | Delivery shown alone with an explicit note; **no composite** |

---

## 5. Data model

Spec §5 declares 8 types. 2 exist.

| Type | | |
|---|---|---|
| `LedgerEntry` | ✅ | `LedgerEntryIn` (contract) and `LedgerRow` (table) |
| `VersionStamp` | ✅ | Reused from `ai_core.versions` |
| `ReportSection` | ⬜ | Not written |
| `SessionReport` | ⬜ | Not written |
| `OneLineMoment` | ⬜ | Not written |
| `CohortStat` | ⬜ | Not written |
| `ActionableInsight` | ⬜ | Not written |
| `AccessLogEntry` | ⬜ | Not written |

---

## 6. Deferred — inter-module

Not gaps in this module. Each needs a module that is not built or not wired
yet, and each is listed so it is not mistaken for an oversight.

The spec names **M10, M12, M13, M14, M16, M18**. Until those are wired, anything
depending on them is blocked rather than unstarted, and the distinction
matters: one is work waiting to be done and the other is work that cannot
begin.

---

## 7. First moves

When work begins, the order that has worked on M01 and M02:

1. **The manifest and the ports.** `module.json` with `depends_on` declaring
   every upstream as OPTIONAL, each with an `on_missing` sentence a student
   can act on. Rule 2: a missing dependency narrows scope, never quality, and
   never silently.
2. **Identity before endpoints.** Router-level `enforce_access` on
   `ai_core.identity`, so no route can be written without it. A per-route
   check is the one somebody omits on the sixteenth endpoint, and the
   sixteenth endpoint is the one that leaks.
3. **The P0 that carries the module's name**, not the easiest one.
4. **Contract gates from the first commit** — every route has a client, every
   hook has a screen, every response field is declared on the frontend. M01
   shipped ten routes nobody could reach before these existed.
5. **A golden corpus before the third extraction fix**, not after. On M02 it
   found four real bugs within an hour of existing.

