"""Health checks.

`/health` shows that the process is up. `/health/ready` also needs the database.
They are separate so that a database outage does not get healthy API processes restarted.
"""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.infrastructure.database import check_database, get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unavailable"]


@router.get("")
def health() -> HealthResponse:
    return HealthResponse()


@router.get("/ready", responses={503: {"model": ReadinessResponse}})
def ready(response: Response, db: Annotated[Session, Depends(get_db)]) -> ReadinessResponse:
    try:
        check_database(db)
    except SQLAlchemyError as exc:
        # The driver's message can include host and user names, so log only its type.
        logger.warning("Database readiness check failed: %s", type(exc).__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="unavailable", database="unavailable")
    return ReadinessResponse(status="ok", database="ok")
