# M19 — Reports, Evidence Ledger & Dashboards

The spec and running TODO live on the `todo` branch (`plan_in_depth/`). This
branch is code only.

## Built so far — the foundation slice (spec build-order days 1–3, partly)

- `evidence_ledger`: append-only, enforced by SQLite triggers **and** an ORM guard (AC-19.5).
- `ledger.append / supersede / erase_candidate` — re-scores append; erasure is the one licensed delete (EC-19.10).
- Evidence resolution with audio-expiry degradation (EC-19.3).
- Router-level `candidate_guard` on `/v1`; ledger writes are service-only.

**Not built:** write adapters from M13/M12/M2/M4/M6/M18, report composer, one-line selection,
dashboards, k-anonymity views, access log, PDF. Postgres triggers are not written (SQLite only).

## Run

    cd Backend
    python -m venv .venv
    .venv\Scripts\python -m pip install -e ..\..\Platform_Core\python pytest httpx ruff
    .venv\Scripts\python -m pytest
    .venv\Scripts\python -m uvicorn backend_M19_Reports_Dashboards.app:app --port 8119
