"""M19 — Reports, Evidence Ledger & Dashboards · standalone application.

    uvicorn backend_M19_Reports_Dashboards.app:app --reload --port 8119

Ports: PORTS.txt in the platform repos (M19 = 8119 backend, 5219 frontend).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ai_core.db import create_all
from ai_core.signed_identity import install_from_env
from fastapi import FastAPI

from . import ledger as _ledger  # noqa: F401 - installs the ORM append-only guard
from . import models as _models  # noqa: F401 - registers tables
from .router import router


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # With IDENTITY_SECRET set (the shell's), only the shell's signed X-Identity names
    # a caller; X-Role and X-Candidate-Id no longer do (FINDINGS B2). A deployment sets
    # AI_REQUIRE_SIGNED_IDENTITY=1 so a missing secret stops the boot, here, loudly.
    install_from_env()
    create_all()
    yield


app = FastAPI(title="M19 — Reports, Evidence Ledger & Dashboards", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"module": "M19", "status": "ok"}
