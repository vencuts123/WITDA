import logging
import sqlite3

from fastapi import APIRouter, Request, Response

from app.config import NAME, VERSION
from app.database import check

router = APIRouter(prefix="/api", tags=["System"])


@router.get("/health", responses={503: {"description": "Database unavailable"}})
def health(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        check(request.app.state.database)
        healthy = True
    except (sqlite3.Error, OSError, ValueError):
        logging.getLogger("uvicorn.error").exception("Central database check failed")
        response.status_code = 503
        healthy = False
    return {
        "service": NAME,
        "version": VERSION,
        "status": "healthy" if healthy else "degraded",
        "components": {"api": "healthy", "database": "healthy" if healthy else "unavailable"},
    }
