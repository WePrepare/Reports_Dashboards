"""M19 — Reports, Evidence Ledger & Dashboards · standalone application.

    uvicorn backend_M19_Reports_Dashboards.app:app --reload --port 8119

Ports: PORTS.txt in the platform repos (M19 = 8119 backend, 5219 frontend).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ai_core.db import create_all
from fastapi import FastAPI

from . import ledger as _ledger  # noqa: F401 - installs the ORM append-only guard
from . import models as _models  # noqa: F401 - registers tables
from .router import router


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    create_all()
    yield


app = FastAPI(title="M19 — Reports, Evidence Ledger & Dashboards", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"module": "M19", "status": "ok"}
