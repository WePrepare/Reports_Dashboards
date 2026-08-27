# M19 — Reports, Evidence Ledger & Dashboards

> **Master plan reference:** §45 · **Phase:** 2–4 · **Owner:** E3 · **Depends on:** everything · **Feeds:** the student, the placement cell, and the pilot evidence base
> **The surface where the whole platform either earns trust or loses it in ten seconds.**

---

## 1. In one paragraph

Every module produces evidence; this one turns it into something a person acts on. Three audiences with genuinely different needs: the **student**, who has 90 seconds and one question ("what do I do now?"); the **placement cell**, who needs cohort readiness and a list of students to help this week; and **us**, who need the pilot to produce a defensible before/after story. Underneath all three is the **Evidence Ledger** — one append-only store of `(claim, score, evidence, versions)` that every surface renders from, so there is exactly one truth about why any number is what it is, and any of them can be audited backwards to the second of audio that produced it.

---

## 2. Reverse-thinking: the user

### 2.1 The student's ten seconds

The report opens, and within ten seconds they must know: **did I do okay, what's the one thing, and what do I click.** Everything else is for the student who scrolls.

```
┌──────────────────────────────────────────────────────────────────┐
│  Zoho SDE mock · 12 Aug · 47 min                                 │
│                                                                  │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  Solid technically. You lost it on one question — and it   │  │
│  │  was a recursion question, again.                          │  │
│  │                                                            │  │
│  │  THE ONE LINE THAT COST YOU MOST                           │  │
│  │  "Then... um. I think it overwrites?"           11:20  ▶   │  │
│  │  (hash collisions — you've broken here twice before)       │  │
│  │                                                            │  │
│  │  [ Fix this — 40 min ]                                     │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  Technical  ●●●○  ok      Communication  ●●●●  good              │
│  Coverage   9 of 10 must-haves probed                            │
│  vs last time  ↑ project explanations   → DSA   ↓ start lag      │
│                                                                  │
│  ▾ The full breakdown                                            │
│  ▾ Your answers, one by one                                      │
│  ▾ How you came across                                           │
│  ▾ What the interview covered vs the JD                          │
└──────────────────────────────────────────────────────────────────┘
```

**"The one line that cost you most" is the signature element of the whole product.** It is a single quoted sentence, with audio, that a student will remember and repeat to a friend. Everything the platform does — evidence spans, probe ladders, break points — exists so this line can be correct.

### 2.2 What the student must never see

| Never | Because |
|---|---|
| A bare number with no evidence | Rule 3; it's the thing that destroys trust |
| A score for something we didn't measure | Rule 2; "not measured" is a state |
| Nine things to fix | Produces zero behaviour change |
| Their rank among peers, unprompted | Demoralising and it isn't the point |
| A percentile from a cohort of 12 | Meaningless precision |
| Integrity flags mixed in with scores | Two different conversations |

### 2.3 The placement officer's Monday morning

Their actual job is: know who's at risk, know what the batch is weak at, know which students to pull into a session this week. Not to browse dashboards.

```
┌─────────────────────────────────────────────────────────────────────┐
│  CSE-A · 2026 batch · 118 students          Zoho drive in 9 days    │
│                                                                     │
│  READY FOR ZOHO'S BAR                                               │
│  ████████████░░░░░░░░  41 of 118 (35%)                              │
│  ▓▓▓▓▓ 26 more are within one intervention                          │
│                                                                     │
│  ⚡ THIS WEEK                                                        │
│  · 26 students are one topic away — all 26 are weak on recursion    │
│    [ Schedule a recursion session ]  [ See the list ]               │
│  · 14 students haven't opened the platform in 3 weeks               │
│    [ See the list ]                                                 │
│  · 31 students have never done an aptitude section, and Zoho's      │
│    round 1 is one    [ Assign one ]                                 │
│                                                                     │
│  WHAT THE BATCH IS WEAK AT              ← curriculum feedback        │
│  recursion        ████████████████  68% below bar                   │
│  DBMS indexing    ███████████       52%                             │
│  system design    ██████████        47%  (not taught until sem 7)   │
│  OS scheduling    █████             24%                             │
│                                                                     │
│  [ Full cohort view ]  [ Individual students ]  [ Export ]          │
└─────────────────────────────────────────────────────────────────────┘
```

**"26 students are one topic away — all 26 are weak on recursion"** is the sentence that gets the platform renewed. It converts our data into an action they can take on Tuesday, and it makes the department look good.

**The weak-area heatmap is curriculum feedback**, and that's how it should be framed to faculty — not as "your students are bad" but as "here's what didn't land this semester". That framing is the difference between a defensive HOD and an enthusiastic one.

### 2.4 The at-risk list — framing matters enormously

```
  Students who may need a hand
  ⓘ This list is for support, not ranking. Students can see that
    you can see this.

  Sorted by: how much one conversation would help ▾

  Anjali M.    ▁▂▁▁▂  declining · 6 sessions · last: 8 days ago
               Strong technically, but her scores drop sharply
               under time pressure. Worth 10 minutes.

  Rahul K.     ─────  no activity · 0 sessions · registered 6 weeks ago
```

Sorted by **actionability**, not by score. Named as support. And — critically — **students are told that their placement officer can see this.** A surveillance surprise is a trust catastrophe; disclosed monitoring by a placement cell whose job is to help is normal and fine.

---

## 3. Reverse-thinking: the developer

### 3.1 The seven traps

**Trap 1 — Reports that render from module outputs instead of the ledger.** Two surfaces then disagree about the same score, and you can't tell which is right. *Counter: everything renders from `evidence_ledger`; no report queries a module directly (§6.1).*

**Trap 2 — Dashboards that are beautiful and unactionable.** Twelve charts, no verbs. The officer looks once and never returns. *Counter: every dashboard block ends in a button that does something (§6.5).*

**Trap 3 — Individual student data visible without consent or logging.** A career-affecting label, browsable. *Counter: role-based access, logged reason for individual views, and the student can see the access log (§6.6).*

**Trap 4 — Percentiles and comparisons from tiny cohorts.** *Counter: k-anonymity ≥ 20 for any comparative statistic; below that, suppress and say why.*

**Trap 5 — Report generation on the request path.** A 40-second report render times out. *Counter: composed asynchronously post-session, cached, versioned; the request path serves a document (§6.2).*

**Trap 6 — Losing the report when a module failed.** *Counter: every section degrades independently; a report with three sections and an honest note beats no report (§6.3).*

**Trap 7 — Building the before/after pilot analysis in month 11.** You need the baseline *before* the pilot starts, and by month 11 it's too late. *Counter: baseline capture is a Phase-3 task (§6.7).*

### 3.2 The non-obvious hard parts

1. **Evidence must survive retention deletion.** Audio expires at 180 days; the score persists. A report rendered afterwards must degrade gracefully to the transcript quote, and then to "evidence no longer available", without breaking.
2. **The "one line" selection is a real algorithm.** Picking the most costly moment requires weighing score impact, requirement weight, and repeat-offence history. Get it wrong and the signature feature is embarrassing.
3. **Cohort aggregation must be fast and safe.** 118 students × 15 sessions × 25 turns is a lot of rows. Materialised views, refreshed nightly, with k-anonymity applied *in the view*, not in the frontend.
4. **PDF export is genuinely fiddly** and students want it (to send to a mentor, to keep). Budget real time for it; server-side rendering of the same components.
5. **Three audiences, one data model.** Resist building three pipelines. One ledger, three projections with different access rules.

---

## 4. Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-19.1 | Append-only Evidence Ledger; all surfaces render from it | P0 |
| FR-19.2 | Every displayed number traces to ledger rows with evidence | P0 |
| FR-19.3 | Report composed async post-session; cached and versioned | P0 |
| FR-19.4 | Sections degrade independently; a report always exists | P0 |
| FR-19.5 | "The one line that cost you most" with audio playback | P0 |
| FR-19.6 | Per-answer breakdown with evidence and full-credit checklists | P0 |
| FR-19.7 | Delivery/presence in a visually separate section | P0 |
| FR-19.8 | Coverage vs JD report | P0 |
| FR-19.9 | vs-last-time deltas, version-scoped | P1 |
| FR-19.10 | Interview autopsy: the 3 turning-point moments | P1 |
| FR-19.11 | Break-point map per concept | P1 |
| FR-19.12 | PDF export + a plain-language "family explainer" one-pager | P1 |
| FR-19.13 | Student longitudinal dashboard | P1 |
| FR-19.14 | Placement-cell cohort dashboard with action buttons | P1 |
| FR-19.15 | Weak-area heatmap framed as curriculum feedback | P1 |
| FR-19.16 | At-risk list sorted by actionability, framed as support | P1 |
| FR-19.17 | k-anonymity ≥ 20 for any comparative statistic | P0 |
| FR-19.18 | RBAC + logged reason for individual views + student-visible access log | P0 |
| FR-19.19 | Integrity information in a separate section, never near scores | P0 |
| FR-19.20 | Before/after pilot analytics with a pre-pilot baseline | P1 |
| FR-19.21 | Report ready ≤ 60 s after session end | P0 |

---

## 5. Data contracts

```python
class LedgerEntry(BaseModel):
    """Append-only. The single source of truth for every number in the product."""
    id: UUID
    candidate_id: UUID
    session_id: UUID
    turn_id: UUID | None
    claim_kind: Literal["dimension_score","delivery_signal","coverage","mastery_delta",
                        "break_point","integrity_signal","oa_score","gd_metric"]
    claim_key: str                     # "depth", "filler_density", "R-3"
    value: float | str | None
    evidence: list[EvidenceRef]
    versions: VersionStamp             # rubric, prompt, model, calibration, bank
    computed_at: datetime
    superseded_by: UUID | None         # re-scores append; nothing is overwritten

class VersionStamp(BaseModel):
    rubric_version: str | None
    prompt_version: str | None
    model_id: str | None
    calibration_version: str | None
    item_bank_version: str | None
    extractor_versions: dict[str,str] | None
    code_sha: str

class ReportSection(BaseModel):
    kind: Literal["headline","one_line","dimensions","per_answer","delivery",
                  "coverage","deltas","autopsy","breakpoints","integrity","next"]
    status: Literal["ready","degraded","unavailable"]
    unavailable_reason: str | None     # shown to the user, honestly
    content: dict

class SessionReport(BaseModel):
    id: UUID
    session_id: UUID
    candidate_id: UUID
    sections: list[ReportSection]
    headline: str
    one_line: OneLineMoment | None
    next_action: Action | None         # from M16
    composed_at: datetime
    report_version: str
    completeness: float                # fraction of sections ready

class OneLineMoment(BaseModel):
    turn_id: UUID
    quote: str
    t_ms: int
    audio_uri: str | None
    cost_score: float                  # why THIS line
    concept_id: str | None
    repeat_offence_count: int          # "you've broken here twice before"
    explanation: str

class CohortStat(BaseModel):
    scope: str                         # "CSE-A / 2026"
    n: int
    k_anonymous: bool                  # n >= 20
    metric: str
    value: float | None                # None when suppressed
    suppression_reason: str | None

class ActionableInsight(BaseModel):
    """Every cohort dashboard block MUST produce one of these."""
    text: str                          # "26 students are one topic away"
    student_ids: list[UUID]
    action_label: str                  # "Schedule a recursion session"
    action_link: str
    impact_estimate: str

class AccessLogEntry(BaseModel):
    viewer_id: str
    viewer_role: str
    candidate_id: UUID
    resource: str
    reason: str                        # REQUIRED for individual views
    at: datetime
    # visible to the student (FR-19.18)
```

---

## 6. The pipeline in minute detail

### 6.1 The Evidence Ledger

Every module writes here and nothing else reads elsewhere:
```
M13 → dimension_score entries with evidence spans
M12 → delivery_signal entries with timestamps
M2  → coverage entries per requirement
M4  → mastery_delta entries
M6  → break_point entries
M18 → integrity_signal entries (separate claim_kind, separate rendering)
M10 → oa_score entries
M14 → gd_metric entries
```

**Append-only.** A re-score inserts a new entry with `supersedes` pointing back; the old one stays. This is what makes "we re-scored under rubric v2.1" possible to display honestly, and what makes the whole thing auditable in a viva.

```sql
CREATE TABLE evidence_ledger (
  id UUID PRIMARY KEY,
  candidate_id UUID NOT NULL,
  session_id UUID NOT NULL,
  turn_id UUID,
  claim_kind TEXT NOT NULL,
  claim_key TEXT NOT NULL,
  value_num REAL, value_text TEXT,
  evidence JSONB NOT NULL,
  versions JSONB NOT NULL,
  computed_at TIMESTAMPTZ NOT NULL,
  superseded_by UUID REFERENCES evidence_ledger(id)
);
CREATE INDEX ON evidence_ledger (session_id, claim_kind)
  WHERE superseded_by IS NULL;
CREATE INDEX ON evidence_ledger (candidate_id, claim_key, computed_at DESC)
  WHERE superseded_by IS NULL;
```

### 6.2 Report composition (async)

```
session ends
  → wait for evaluation jobs (M13), with a 90 s cap
  → compose sections in parallel, each independently failable
  → select the one line (§6.4)
  → get next_action from M16
  → render headline (mid tier, from computed content only)
  → persist SessionReport, notify
```
**Never block on a section.** Each has a 20-second budget; a section that misses it renders `unavailable` with an honest reason and can be filled in later by a retry job.

### 6.3 Degradation matrix

| Failed input | Section behaviour | Student sees |
|---|---|---|
| Evaluation incomplete | `dimensions` degraded | "Still scoring 3 answers — I'll update this" (and it does) |
| No audio (text mode) | `delivery` unavailable | "Delivery feedback needs audio" |
| No camera | presence subsection absent | Nothing (not an error state) |
| M16 down | `next` degraded | Generic next step, clearly generic |
| M12 down | `delivery` unavailable | Honest reason |
| Everything except transcript | Minimal report: transcript + coverage | "Something went wrong with scoring — here's your transcript, and this session won't count" |

### 6.4 Selecting "the one line"

```python
def select_one_line(session) -> OneLineMoment | None:
    candidates = []
    for turn in session.turns:
        for dim, score in turn.scores.items():
            if score >= 3: continue
            cost = ( (4 - score)                       # how much was lost
                   * rubric.weight[dim]
                   * requirement_weight(turn)          # did the JD care?
                   * (1 + 0.5 * repeat_offence(turn.concept))   # again?
                   * (1.3 if turn.is_break_point else 1.0) )
            span = worst_evidence_span(turn, dim)      # the actual quote
            candidates.append((cost, span, turn, dim))

    if not candidates: return None
    best = max(candidates)
    # Guard: the quote must be a real sentence a human would recognise
    if len(best.span.quote) < 15 or is_filler_only(best.span.quote):
        best = next_best_with_valid_quote(candidates)
    return OneLineMoment(...)
```

**The guard matters.** "Um." is technically the worst moment and is a useless thing to show someone. The quote must be a recognisable utterance.

**When the session went well**, the section flips: *"The line that won you the most"* — the strongest moment, quoted. Same machinery, opposite selection, and it matters for the students who are doing fine and would otherwise get a report that manufactures a problem.

### 6.5 Cohort aggregation

```sql
-- Materialised, refreshed nightly + on demand, k-anonymity IN THE VIEW
CREATE MATERIALIZED VIEW cohort_concept_mastery AS
SELECT cohort_id, concept_id,
       count(*) AS n,
       avg(theta) FILTER (WHERE n_observations >= 2) AS mean_theta,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY theta) AS median_theta,
       count(*) FILTER (WHERE theta < bar) AS below_bar
FROM concept_mastery m JOIN enrollments e USING (candidate_id)
GROUP BY cohort_id, concept_id
HAVING count(*) >= 20;              -- k-anonymity enforced here, not in the UI
```

**Actionable insight generation** — each dashboard block runs a rule that must produce an `ActionableInsight` or the block doesn't render:
```
"one intervention away"  : students within 0.4 logits of the bar on ≥1 target
                           company, clustered by shared weak concept
"dormant"                : no session in 21 days, registered > 30 days
"coverage gap"           : students who have never attempted a round type
                           that their target company uses
"declining"              : significant negative changepoint in the last 21 days
```

### 6.6 Access control & the student-visible log

```
student            : own data only, everything
faculty mentor     : assigned students — aggregates freely; individual detail
                     requires a logged reason
placement officer  : cohort aggregates freely; individual detail requires a
                     logged reason; integrity band + appeal status visible
admin              : configuration only, no individual academic detail by default
recruiter          : nothing in Year 1
```

**Every individual view is logged with a reason and is visible to the student:**
```
  Who's looked at your data
  · Placement Cell (S. Nair) · 8 Aug · "preparing for Zoho drive briefing"
  · Prof. Menon (mentor)     · 2 Aug · "mentoring session prep"
```
This costs a day to build and it is what makes institutional access feel like support rather than surveillance. It also protects the cell — transparency is their friend.

### 6.7 Pilot analytics (baseline first)

```
BEFORE the pilot (Phase 3, non-negotiable timing):
  · prior batch placement rate, mean package, offers per student — from the cell
  · pilot cohort's baseline: first-session scores, aptitude baseline
  · a matched comparison group where ethically possible (opt-outs, another section)

DURING:
  · engagement, sessions per student, readiness trajectory

AFTER:
  · placement rate, package, stage-reached distribution
  · readiness score vs outcome: ρ, AUC for shortlist/no-shortlist
  · dose-response: does more practice correlate with better outcomes,
    controlling for prior CGPA? (the obvious confound, and it must be stated)
```

**State the causal limits plainly in the write-up.** Students who use a prep platform more are already more motivated. We can report correlation, dose-response, and a matched comparison; we cannot claim causation from a single-cohort pilot, and claiming it would be the fastest way to lose a reviewer.

---

## 7. API surface

```
GET  /v1/reports/{session_id}
GET  /v1/reports/{session_id}/pdf
GET  /v1/reports/{session_id}/family-explainer
POST /v1/reports/{session_id}/recompose         after a re-score
GET  /v1/ledger/{session_id}?claim_kind=
GET  /v1/ledger/entry/{id}/evidence             resolves spans + signed audio URLs
GET  /v1/candidates/{id}/dashboard
GET  /v1/candidates/{id}/access-log
GET  /v1/cohorts/{id}/readiness?target=
GET  /v1/cohorts/{id}/weak-areas
GET  /v1/cohorts/{id}/insights                  ActionableInsight[]
GET  /v1/cohorts/{id}/at-risk
POST /v1/cohorts/{id}/assign                    bulk-assign a session/drill
GET  /v1/cohorts/{id}/export                    CSV, logged
GET  /v1/pilot/analytics                        before/after
```

---

## 8. UI specification

**Student:** `ReportHeadline` · `OneLineCard` (with waveform + play) · `DimensionScores` · `AnswerAccordion` (per answer: quote, score, evidence, full-credit checklist) · `DeliverySection` (visually separate) · `CoverageMatrix` · `DeltaStrip` · `AutopsyTimeline` · `BreakPointMap` · `NextActionCard` · `AccessLog` · `ExportMenu`

**Placement cell:** `CohortHeader` · `ReadinessGauge` · `InsightCard` (**every one has a button**) · `WeakAreaHeatmap` · `AtRiskList` · `StudentDetail` (reason-gated) · `DriveReadinessTable` · `BeforeAfterChart` · `ExportPanel`

**States:**

| State | Treatment |
|---|---|
| Report composing | Progressive: sections appear as they're ready, not one big spinner |
| Section unavailable | Inline honest note with the reason; never an error icon |
| Cohort below k=20 | "Not enough students in this group to show a comparison safely" |
| No sessions in cohort | Onboarding prompt, not an empty chart |
| Re-scored history | A marker on the trend + a one-line note |

**Copy rules:**
- Headline is one honest sentence, specific to this session. Never "Great job!"
- Every number is tappable → evidence.
- Delivery and integrity live in their own sections with their own headers.
- The family explainer uses no jargon at all: *"Ansh practised a job interview. He answered most questions well. The one thing to work on is explaining how things work step by step."*

**Accessibility:** every chart has a table; the report is fully linear-readable; audio has transcripts; PDF export is tagged and screen-reader-navigable.

**Mobile:** the report is designed mobile-first — students read it on a phone, on a bus, immediately after the session. The one-line card and the next action must fit the first screen.

---

## 9. Edge cases

| ID | Case | Behaviour |
|---|---|---|
| EC-19.1 | Session aborted at turn 3 | Short report, framed as a warm-up, no score recorded |
| EC-19.2 | All evaluations pending at compose time | Report with transcript + coverage; auto-updates and notifies when scoring lands |
| EC-19.3 | Audio expired (>180 days) | Quote shown as text; play button absent with "audio no longer stored" |
| EC-19.4 | Rubric changed since the session | Re-scored where possible; both shown; marker on the trend |
| EC-19.5 | Cohort of 12 | All comparative stats suppressed with the reason shown |
| EC-19.6 | Student has 1 session | No deltas; "come back after one more and I'll show you the change" |
| EC-19.7 | Perfect session | "The line that won you the most"; next action is a stretch |
| EC-19.8 | Integrity flag present | Its own section, after everything; scores untouched |
| EC-19.9 | Officer opens a student without a reason | Blocked; the reason field is required, not optional |
| EC-19.10 | Student requests deletion | Reports deleted, ledger entries deleted, cohort aggregates already computed are not recomputed — **and we say so** |
| EC-19.11 | Export requested for 118 students | Async job, logged, delivered as a signed link |
| EC-19.12 | Two officers view the same student | Both logged; both visible to the student |
| EC-19.13 | PDF generation fails | Web report still available; retry offered |
| EC-19.14 | One line selection finds only trivial quotes | Section omitted rather than showing "Um." |
| EC-19.15 | Delivery available but content scoring failed | Delivery shown alone with an explicit note; **no composite** |

---

## 10. Failure modes & fallbacks

| Failure | Fallback | User sees |
|---|---|---|
| Ledger read slow | Cached report document | Nothing |
| Headline generation fails | Templated headline from computed scores | Slightly flatter wording |
| One-line selection fails | Section omitted | Report without it |
| Materialised view stale | Live query with a 5 s budget, else last-known with an age badge | "Data from 6 hours ago" |
| PDF renderer down | Web + print stylesheet | "Use your browser's print to PDF for now" |
| Everything fails | Raw transcript download | "Something's broken — here's your transcript while we fix it" |

---

## 11. Performance & cost budget

| Operation | p95 | Cost |
|---|---|---|
| Report compose (async) | 45 s | ₹0.35 (headline + explainer only) |
| Report render (cached) | 400 ms | — |
| Evidence resolve + signed URL | 120 ms | — |
| Cohort dashboard (materialised) | 800 ms | — |
| Cohort dashboard (live fallback) | 4 s | — |
| PDF export | 4 s | — |
| Nightly aggregation (118 students) | 90 s | — |

---

## 12. Test plan

**Unit** — one-line selection on 20 synthetic sessions (incl. the trivial-quote guard and the positive flip) · k-anonymity suppression · degradation matrix per section · access-log requirement (a view without a reason must fail) · ledger append-only property (an update attempt must fail).

**Integration** — 20 real sessions → reports; assert every displayed number resolves to a ledger entry with evidence, and every evidence span resolves in its artifact.

**Traceability audit [GATE]** — sample 100 displayed numbers across reports and dashboards; trace each to its ledger entry, its evidence, and its version stamp. **Target: 100%.** Run before the pilot and before any external demo.

**Access control** — attempt every cross-role access; assert denial and logging. Attempt an individual view without a reason; assert rejection.

**Cohort correctness** — hand-compute the readiness percentage and weak-area rankings for a 25-student test cohort; assert the dashboard matches exactly.

**Manual QA** (15 min): finish a session → watch the report appear progressively → tap five numbers and verify each shows real evidence with working audio → export the PDF → open the cell dashboard → click an insight button and confirm it does something → view a student and confirm the reason prompt and the log entry → check the log appears in the student's own view.

---

## 13. Metrics & acceptance gates

| ID | Metric | Target |
|---|---|---|
| AC-19.1 **[GATE]** | Displayed numbers traceable to ledger + evidence | 100% |
| AC-19.2 **[GATE]** | Every session produces a report | 100% |
| AC-19.3 **[GATE]** | k-anonymity on comparative stats | ≥ 20, enforced in the view |
| AC-19.4 **[GATE]** | Individual views without a logged reason | 0 |
| AC-19.5 **[GATE]** | Ledger is append-only | schema + test enforced |
| AC-19.6 | Report ready after session end | ≤ 60 s p95 |
| AC-19.7 | Students who open their report | ≥ 85% |
| AC-19.8 | Students who click the next action | ≥ 40% |
| AC-19.9 | Students who play the one-line audio | ≥ 55% (the signature feature's KPI) |
| AC-19.10 | Placement officer weekly active use | ≥ 1 session/week during drive season |
| AC-19.11 | Insight buttons clicked per officer session | ≥ 1 |
| AC-19.12 | Pilot: readiness vs outcome correlation | ρ ≥ 0.4 |

---

## 14. Build order

| Day | Task |
|---|---|
| 1 | Evidence Ledger schema, append-only enforcement, write adapters from M13 |
| 2 | Ledger writes from M12, M2, M4, M6, M18 |
| 3 | Evidence resolution + signed audio URLs + expiry handling |
| 4 | Report composer (async) + section independence + degradation matrix |
| 5 | Dimension + per-answer sections with evidence accordions |
| 6 | **One-line selection** + guard + positive flip |
| 7 | Delivery section (separate), coverage matrix, deltas |
| 8 | Headline generation + next-action integration |
| 9 | Autopsy timeline + break-point map |
| 10 | PDF export + family explainer |
| 11 | Student longitudinal dashboard |
| 12 | Cohort materialised views + k-anonymity + weak-area heatmap |
| 13 | Actionable insights + at-risk list + assign actions |
| 14 | RBAC, access log (both sides), traceability audit, export |
| *(Phase 3)* | **Pilot baseline capture — before the pilot starts** |
| *(Phase 4)* | Before/after analytics, outcome correlation |

---

## 15. Open decisions

1. **Do students see their cohort rank?** Recommendation: **percentile band only (top quartile / middle / needs work), opt-in, and only above k=20.** A precise rank is demoralising for the bottom half and is not actionable for anyone.
2. **What exactly does the placement cell see about an individual?** Proposal: readiness, weak areas, engagement, integrity band + appeal status. **Not**: transcripts, audio, communication coaching, or Counselor diagnoses. Confirm with the cell in Month 8 and write it into the MoU.
3. **Should the at-risk list exist at all?** It is the most useful and most sensitive feature here. Proposal: **yes, framed as support, disclosed to students, sorted by actionability**, and reviewed with the cell before launch. If they can't commit to using it supportively, don't ship it.
4. **PDF or shareable link for mentors?** A link with an expiry is better (revocable, trackable) but students want a file. Proposal: ship both; default to the link.
5. **Pilot baseline** — who provides the prior batch's placement data, in what format, and when? This is the single most important dependency for the year-end story. **Get it in writing in Month 1**, not Month 10.
