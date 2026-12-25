# M19 · Reports, Evidence Ledger and Dashboards

| | |
|---|---|
| Port | API 8119 |
| Spec and TODO | `plan_in_depth/` on the `todo` branch. This branch is code only |

## Built

The foundation slice (build-order days 1 to 3, partly):

- `evidence_ledger`: append-only, enforced by SQLite triggers and an ORM guard (AC-19.5).
- `ledger.append`, `supersede` and `erase_candidate`. Re-scores append. Erasure is the one licensed delete (EC-19.10).
- Evidence resolution that degrades when audio expires (EC-19.3).
- A router-level `candidate_guard` on `/v1`. Ledger writes are service-only.
- Write adapters from M13, M12, M02, M04, M06 and M18, safe to replay. No module sends to them yet.
- `DELETE /v1/ledger/candidate/{id}`: a student or an admin removes everything about that student.

## Not built

The report composer, one-line selection, dashboards, k-anonymity views, the access log, PDF, and the Postgres triggers (SQLite only).

## Run

```bat
cd Backend
python -m uvicorn backend_M19_Reports_Dashboards.app:app --port 8119
python -m pytest
```
