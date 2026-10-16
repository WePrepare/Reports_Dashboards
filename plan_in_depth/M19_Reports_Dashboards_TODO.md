# M19 — TODO · Reports, Evidence Ledger & Dashboards

> **Completion: 0%** — 0 of 21 functional requirements met. **No repository.** The spec is written and, for several modules, reviewed; nothing is built. The requirement count is the spec's own, so this is a measure of scope ahead rather than of progress behind.
>
> _Method: `(met + ½ × partial) ÷ total`, counted from the spec, 2026-08-28. One measure applied the same way to all nineteen modules so they compare; it counts requirements, not screens or gates._

Task list for taking **M19 — Reports, Evidence Ledger & Dashboards** to 100% of [M19_Reports_Dashboards.md](M19_Reports_Dashboards.md).

> **This is the branch that holds the plan.** The `todo` branch carries the
> spec and this list and nothing else, so the module's own history stays
> about its code. Sync it here when something lands.

> **Read this first when starting a session on M19.** It is the running state of
> the module: what is done, what is next, and what is deliberately deferred.
> Update it as things land — a stale list is worse than no list, because the
> next session trusts it.

- **Repo:** `Reports_Dashboards`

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
| Status | **Not started.** No code exists — no backend, no frontend, no tests. |
| Spec | Written, and the source of every row below. |
| Scope | 21 functional requirements (12 of them P0), 12 acceptance metrics (5 release-blocking), 15 edge cases. |

Everything below is ⬜ because nothing is built. That is the honest state and
it is worth writing down rather than leaving three sections saying
_To fill in._ — the point of this list is that the next session can start from
it instead of re-reading a six-hundred-line spec.

---

## 2. Functional requirements

Spec §4, verbatim. This is the authoritative list.

| FR | | Priority |
|---|---|---|
| FR-19.1 | ⬜ Append-only Evidence Ledger; all surfaces render from it | P0 |
| FR-19.2 | ⬜ Every displayed number traces to ledger rows with evidence | P0 |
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
| AC-19.5 **[GATE]** | ⬜ Ledger is append-only | schema + test enforced |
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
| EC-19.3 | ⬜ Audio expired (>180 days) | Quote shown as text; play button absent with "audio no longer stored" |
| EC-19.4 | ⬜ Rubric changed since the session | Re-scored where possible; both shown; marker on the trend |
| EC-19.5 | ⬜ Cohort of 12 | All comparative stats suppressed with the reason shown |
| EC-19.6 | ⬜ Student has 1 session | No deltas; "come back after one more and I'll show you the change" |
| EC-19.7 | ⬜ Perfect session | "The line that won you the most"; next action is a stretch |
| EC-19.8 | ⬜ Integrity flag present | Its own section, after everything; scores untouched |
| EC-19.9 | ⬜ Officer opens a student without a reason | Blocked; the reason field is required, not optional |
| EC-19.10 | ⬜ Student requests deletion | Reports deleted, ledger entries deleted, cohort aggregates already computed are not recomputed — **and we say so** |
| EC-19.11 | ⬜ Export requested for 118 students | Async job, logged, delivered as a signed link |
| EC-19.12 | ⬜ Two officers view the same student | Both logged; both visible to the student |
| EC-19.13 | ⬜ PDF generation fails | Web report still available; retry offered |
| EC-19.14 | ⬜ One line selection finds only trivial quotes | Section omitted rather than showing "Um." |
| EC-19.15 | ⬜ Delivery available but content scoring failed | Delivery shown alone with an explicit note; **no composite** |

---

## 5. Data model

Spec §5 declares 8 types. None exist.

| Type | | |
|---|---|---|
| `LedgerEntry` | ⬜ | Not written |
| `VersionStamp` | ⬜ | Not written |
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

