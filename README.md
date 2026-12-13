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

## Not built

Write adapters from M13, M12, M2, M4, M6 and M18, the report composer, one-line selection, dashboards, k-anonymity views, the access log, PDF, and the Postgres triggers (SQLite only).

## Run

```bat
cd Backend
python -m uvicorn backend_M19_Reports_Dashboards.app:app --port 8119
python -m pytest
```
